import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import direct as core


def sample(name="Demo"):
    return dict(name=name,url="https://provider.example",key="example",headers={},model="alpha",
                settings={"model_context_window":128000},transport={"stream_idle_timeout_ms":1500},
                models=[{"model":"alpha","contextWindow":192000},{"model":"beta"}])


class Profiles(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        local=patch.multiple(core,STORE=root/"profiles.sqlite",ROOT=root/"profiles",DB=root/"cc.db")
        local.start()
        self.addCleanup(local.stop)

    def test_competing_names_and_archive(self):
        with ThreadPoolExecutor(2) as pool:
            jobs=[pool.submit(core.save_profile,sample(name)) for name in ("Demo","DEMO")]
        self.assertEqual(sum(isinstance(j.exception(),core.Problem) for j in jobs),1)
        card,=core.read_cards()
        self.assertEqual(core.profile(card.id)[0]["version"],1)
        with patch.object(core,"running",return_value={}):
            core.archive(card)
            self.assertFalse(core.read_cards())
            with self.assertRaises(core.Problem):
                core.read_cards(card.id)
            archived,=core.read_cards(archived=True)
            self.assertEqual(archived,card)
            core.archive(archived,True)
            self.assertEqual(core.read_cards()[0].root,card.root)

    def test_validation_and_isolation(self):
        for bad in [dict(settings={"model_auto_compact_token_limit":128000,"model_context_window":128000}),
                    dict(transport={"stream_idle_timeout_ms":0}),dict(models=[{"model":"alpha","allowedEfforts":["bad"]}]),
                    dict(models=[{"model":"alpha","contextWindow":"a"}]),dict(models=None)]:
            with self.assertRaises(core.Problem):
                core.save_profile(dict(sample(),**bad))
        core.save_profile(sample())
        with closing(core.connect()) as db,db:
            invalid=core.win32crypt.CryptProtectData(b'{"name": 2}',"Co-exdoC",None,None,None,1)
            db.execute("INSERT INTO profiles VALUES('bad',?,1)",(invalid,))
        cards=core.read_cards()
        self.assertEqual(cards[0].count,2)
        self.assertTrue(cards[1].error)

    def test_import_preview(self):
        existing=core.save_profile(sample())
        def record(timeout):
            return json.dumps(dict(config=f'''model_provider="direct"
model="alpha"
[model_providers.direct]
base_url="https://provider.example"
wire_api="responses"
stream_idle_timeout_ms={timeout}
''',auth={"OPENAI_API_KEY":"demo"},modelCatalog={"models":[{"model":"alpha","extra":7}]}))
        with closing(sqlite3.connect(core.DB)) as db,db:
            db.execute("CREATE TABLE providers(id,name,settings_config,meta,app_type,category,sort_index)")
            db.executemany("INSERT INTO providers VALUES (?,?,?,NULL,'codex',NULL,?)",[
                (existing,"Demo",record(1500),0),("2","demo",record(1500),1),
                ("3","invalid",record(-1),2),("4","New",record(1500),3)])
        items=core.preview_import()
        self.assertEqual(len(items),4)
        self.assertEqual(sum(bool(i.reason) for i in items),3)
        self.assertEqual(len(core.read_cards()),1)
        self.assertEqual(core.import_cc(items),1)
        data,_=core.profile("4")
        self.assertEqual(data["models"][0]["extra"],7)
        self.assertEqual(data["transport"]["stream_idle_timeout_ms"],1500)
        with patch.object(core,"templates",return_value={}):
            self.assertEqual(core.catalog(None,data["models"])["models"][0]["slug"],"alpha")

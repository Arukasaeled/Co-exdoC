import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

import direct as core
from operations import LaunchPlan, enabled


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

    def test_keys_keep_the_original_home_and_launch_independently(self):
        ident=core.save_profile(sample())
        first,=core.read_cards()
        data,rev=core.profile(ident)
        data["keys"]=[dict(id="b"*32,name="审阅",key="test-secondary-secret")]
        core.save_profile(data,ident,rev)
        card,=core.read_cards()
        main,review=card.targets()
        self.assertEqual(first.root,main.root)
        self.assertFalse(main.needs_restart(1))
        self.assertNotEqual(main.root,review.root)
        self.assertNotIn("test-secondary-secret",repr(review))
        self.assertNotIn(b"test-secondary-secret",core.STORE.read_bytes())
        plan=LaunchPlan()
        plan.start([main,review])
        self.assertEqual(len(plan.waiting),2)
        self.assertTrue(enabled(review,None,{main.run_id},set(),{},False,False)[0])
        process=SimpleNamespace(pid=42,create_time=lambda:123.)
        with patch.object(core,"templates",return_value={}),patch.object(core,"running",return_value={}), \
                patch.object(core.subprocess,"Popen",return_value=process) as spawn, \
                patch.object(core.psutil,"Process",return_value=process),patch.object(core,"has_backend",return_value=True):
            for target,expected in ((main,"example"),(review,"test-secondary-secret")):
                entry=core.read_cards(ident,key_id=target.key_id)
                core.launch(entry,core.ROOT/"example.exe")
                args=spawn.call_args.args[0]
                env=spawn.call_args.kwargs["env"]
                self.assertEqual(env["CODEX_DIRECT_KEY"],expected)
                self.assertEqual(env["CODEX_HOME"],env["CODEX_SQLITE_HOME"])
                self.assertEqual(Path(env["CODEX_HOME"]),target.root/"codex-home")
                self.assertEqual(Path(env["CODEX_ELECTRON_USER_DATA_PATH"]),target.root/"electron")
                self.assertIn("--user-data-dir="+str(target.root),args)
                self.assertNotIn("test-secondary-secret",str(args))
                self.assertNotIn("test-secondary-secret",(target.root/"codex-home"/"config.toml").read_text("utf8"))
            with core.launch_lock(main.root),core.launch_lock(review.root):
                core.running.return_value={main.root:42,review.root:42}
                live,revisions=core.observe([card])
                self.assertEqual(set(live),{main.root,review.root})
                self.assertEqual([state.revision for state in live.values()],[2,2])
                self.assertEqual(revisions,{ident:2})

    def test_key_edits_removal_and_address_boundaries(self):
        key=dict(id="a"*32,name="Review",key="fake-alternate")
        ident=core.save_profile(dict(sample(),keys=[key]))
        data,rev=core.profile(ident)
        self.assertEqual(data["version"],2)
        review=core.read_cards(ident,key_id=key["id"])[0]
        for invalid in (dict(key,id="bad"),dict(key,key=data["key"]),dict(key,name="主 Key"),
                        dict(key,name=key["key"]),dict(key,key="invalid key")):
            with self.assertRaises(core.Problem):
                core.save_profile(dict(data,keys=[invalid]),ident,rev)
        with self.assertRaises(core.Problem):
            core.save_profile(dict(data,url="https://another.example",key="new"),ident,rev)
        core.save_profile(dict(data,keys=[dict(key,name="Other",key="rotated")]),ident,rev)
        main,updated=core.read_cards()[0].targets()
        self.assertFalse(main.needs_restart(rev))
        self.assertTrue(updated.needs_restart(rev))
        self.assertEqual(review.root,updated.root)
        data,rev=core.profile(ident)
        with patch.object(core,"running",return_value={review.root:48}) as live:
            with self.assertRaises(core.Problem):
                core.archive(main)
            with self.assertRaises(core.Problem):
                core.save_profile(dict(data,keys=[]),ident,rev)
            live.return_value={}
            core.save_profile(dict(data,keys=[]),ident,rev)
        with self.assertRaises(core.Problem):
            core.read_cards(ident,key_id=key["id"])
        self.assertEqual(core.read_cards(ident)[0].root,main.root)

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

from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import tempfile,tomllib
import direct as core


class Publish(TestCase):
    def test_pair_and_merge(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            card=core.Card("a","Demo","demo")
            def generate(name):
                return core.config(card,{},{"base_url":"https://example.invalid/v1"},"fake",folder,name)[0]
            path=folder/"config.toml"
            path.write_text('[model_providers.other]\nname="a"\n[shell_environment_policy]\ninherit="core"\nexclude=["TEST"]\n')
            core.publish(folder,"first.json",generate("first.json"),{"models":[]})
            original=path.read_bytes()
            settings=tomllib.loads(original.decode())
            self.assertEqual(settings["model_providers"]["other"]["name"],"a")
            self.assertEqual(settings["shell_environment_policy"]["exclude"],["TEST","CODEX_DIRECT_*"])
            self.assertEqual(settings["shell_environment_policy"]["inherit"],"core")
            replace=Path.replace
            def fail(src,dst):
                if dst==path:
                    raise PermissionError
                return replace(src,dst)
            with patch.object(Path,"replace",fail),self.assertRaises(PermissionError):
                core.publish(folder,"second.json",generate("second.json"),{"models":[1]})
            self.assertEqual(original,path.read_bytes())
            self.assertTrue((folder/"first.json").exists())
            self.assertFalse((folder/"second.json").exists())
            core.publish(folder,"third.json",generate("third.json"),{"models":[1]})
            with patch.object(core,"ROOT",folder),core.launch_lock(folder/"profile"):
                with self.assertRaises(core.Problem),core.launch_lock(folder/"profile"):
                    self.fail("duplicate launch")

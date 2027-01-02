import os
import time
from concurrent.futures import Future
from unittest.mock import patch
from app_fixture import AppTest
import direct

class Runtime(AppTest):
    def test_restart_and_pid_reuse(self):
        c=direct.Card("test","Demo","alpha",revision=1)
        proc=direct.psutil.Process(os.getpid())
        direct.remember_launch(c,proc)
        c.model="beta"
        c.revision=2
        direct.running.return_value={c.root:proc.pid}
        with patch.object(direct,'has_backend',return_value=True):
            live,_=direct.observe([c])
            self.assertEqual((live[c.root].revision,live[c.root].model),(1,'alpha'))
            with direct.closing(direct.connect()) as db,db:
                db.execute("UPDATE launches SET started=0")
            live,_=direct.observe([c])
            self.assertIsNone(live[c.root].revision)

    def test_stale_reply(self):
        # The initial card load submits a scan of its own. Let it finish
        # scheduling before taking control of the next two replies.
        deadline=time.monotonic()+2
        while not self.g['workspace'].ready and time.monotonic()<deadline:
            self.spin(15)
        self.assertTrue(self.g['workspace'].ready)
        old,new=Future(),Future()
        with patch.object(self.g['monitor_pool'],'submit',side_effect=[old,new]):
            self.g['scan'](True)
            self.g['scan'](True)
            new.set_result(({direct.ROOT:direct.Runtime(84,2,True)},{}))
            self.spin(50)
            self.assertEqual(self.g['active'],{direct.ROOT:84})
            old.set_result(({direct.ROOT:direct.Runtime(42,1,True)},{}))
            self.spin(90)
            self.assertEqual(self.g['active'],{direct.ROOT:84})

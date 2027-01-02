import gc
import runpy,tkinter as tk
from unittest.mock import Mock,patch
from concurrent.futures import Future
from pathlib import Path
import tempfile
from unittest import TestCase
import direct
from prism import deck


class AppTest(TestCase):
    def setUp(self):
        # Reclaim the previous Tk interpreter on this thread before starting workers.
        gc.collect()
        deck.switch_image.cache_clear()
        deck.ui.svg.cache_clear()
        deck.ui.metrics.cache_clear()
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for obj,key,value in [(deck,"PREFERENCE",Path(self.temp.name)/'theme'),(direct,"STORE",Path(self.temp.name)/'profiles.sqlite'),
                              (direct,"ROOT",Path(self.temp.name)/'profiles'),(direct,"running",Mock(return_value={}))]:
            p=patch.object(obj,key,value)
            p.start()
            self.addCleanup(p.stop)
        self.g=runpy.run_path("launcher.pyw")["main"].__globals__
        self.source=Future()
        self.g['model_source']=lambda *args:self.source
        with patch.object(tk.Tk,"mainloop",lambda w:None):
            self.g['main']()
        self.w=self.g['win']
        self.errors=[]
        self.w.report_callback_exception=lambda _,err,tb:self.errors.append(err)
        self.addCleanup(self.finish)
        self.spin(60)

    def spin(self,ms=40):
        self.w.after(ms,self.w.quit)
        tk.Misc.mainloop(self.w)
        self.w.update_idletasks()

    def finish(self):
        if not self.g["stopping"]:
            self.g["shutdown"]()
        for worker in self.g["workers"]:
            worker.shutdown(wait=True)
        self.g.clear()
        gc.collect()
        self.assertEqual(self.errors,[])

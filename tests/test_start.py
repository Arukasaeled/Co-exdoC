from app_fixture import AppTest
from unittest.mock import patch
import runpy

class Startup(AppTest):
    def test_frame(self):
        with patch("tkinter.Tk",side_effect=AssertionError):
            runpy.run_path("launcher.pyw")
        self.assertEqual(self.w.attributes("-alpha"),1)
        self.assertTrue(self.g["home"].actions)

from app_fixture import AppTest
from unittest.mock import patch
from parameters import compile_settings, InvalidField

class Editor(AppTest):
    def test_late_catalog_and_close(self):
        self.g['edit_profile']()
        box=self.g['sheet']
        box.values['model'].set('typed-by-user')
        box.values['extra'].set('custom')
        box.tuning.values['timeout'].set('1.5')
        self.source.set_result((None,{'alpha':{}}))
        self.spin(90)
        self.assertEqual(box.values['model'].get(),'typed-by-user')
        self.assertEqual(box.values['extra'].get(),'custom')
        self.assertEqual(box.tuning.values['timeout'].get(),'1.5')
        self.assertTrue(box.dirty())
        box.tuning.values['context'].set('abc')
        self.assertTrue(box.dirty())
        self.assertEqual(box.tuning.book.index('current'),0)
        with patch("tkinter.messagebox.askyesnocancel",return_value=None) as confirm:
            self.w.tk.call(self.w.protocol("WM_DELETE_WINDOW"))
            self.assertIs(self.g['sheet'],box)
            confirm.assert_called_once()
        self.g['close_sheet'](True)
        self.g['edit_profile']()
        self.assertFalse(box.dirty())
        self.assertEqual(box.values['model'].get(),'alpha')
        self.assertEqual(box.tuning.values['alias'].get(),'')
        box.tuning.values['timeout'].set('1.7')
        self.assertEqual(box.tuning.result(['alpha'],{})[2]['stream_idle_timeout_ms'],1700)

    def test_focus_model_identity(self):
        self.source.set_result((None,dict.fromkeys(['alpha','beta','gamma'],{})))
        self.g['edit_profile']()
        box=self.g['sheet']
        self.spin(100)
        menu=box.choices
        x,y,_,h=menu.bbox(1)
        with patch("tkinter.messagebox.askokcancel",return_value=True):
            menu.event_generate('<ButtonPress-1>',x=48,y=y+h//2)
        self.spin()
        self.assertEqual(box.tuning.current,'beta')
        self.assertEqual(menu.index('active'),1)
        menu.focus_force()
        menu.event_generate('<space>')
        self.spin()
        self.assertNotIn('gamma',box.selection.enabled)
        self.assertNotIn('beta',box.selection.enabled)
        box.keyword.set("gamma")
        self.assertEqual(box.selection.focused,'gamma')
        box.keyword.set("")
        self.assertEqual(menu.index('active'),2)
        box.values['model'].set('beta')
        self.assertEqual(box.selection.project('beta',''),['beta','alpha'])

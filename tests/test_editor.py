from app_fixture import AppTest
from unittest.mock import patch
from prism.parameters import compile_settings, InvalidField
import tkinter as tk
import direct


def find_button(parent, text):
    for widget in parent.winfo_children():
        if isinstance(widget,tk.Button) and widget["text"]==text:
            return widget
        found=find_button(widget,text)
        if found is not None:
            return found

class Editor(AppTest):
    def click_caption(self,text):
        button=find_button(self.g["sheet"],text)
        self.assertTrue(button.winfo_ismapped())
        self.assertEqual(button.winfo_children(),[])
        y=button.winfo_height()//2
        center=button.winfo_width()//2
        for event,x in [("<Enter>",3),("<Motion>",center),("<ButtonPress-1>",center),
                        ("<ButtonRelease-1>",center)]:
            button.event_generate(event,x=x,y=y)
        self.spin(100)

    def test_create_then_back_using_pointer(self):
        self.source.set_result((None,{"alpha":{},"beta":{}}))
        self.g["edit_profile"]()
        self.spin()
        box=self.g["sheet"]
        for key,value in dict(name="Sandbox",url="https://provider.invalid/v1",key="dummy").items():
            box.values[key].set(value)
        with patch.object(box.tuning,"load",side_effect=AssertionError("unexpected reload during save")):
            self.click_caption("创建实例")
            for _ in range(30):
                if not self.g["sheet"] and len(self.g["rows"])==1:
                    break
                self.spin()
        self.assertIsNone(self.g["sheet"])
        self.assertFalse(box.winfo_ismapped())
        self.assertEqual(box.values["key"].get(),"")
        self.assertEqual(len(direct.read_cards()),1)
        self.assertEqual(len(self.g["home"].visible),1)
        for action in ("返回实例","取消"):
            self.g["edit_profile"]()
            self.spin()
            self.click_caption(action)
            self.assertIsNone(self.g["sheet"])
            self.assertFalse(box.winfo_ismapped())

    def test_return_from_dirty_editor_then_reopen(self):
        self.source.set_result((None,{"alpha":{},"beta":{}}))
        self.g["edit_profile"]()
        self.spin()
        box=self.g["sheet"]
        box.values["name"].set("draft")
        box.tuning.book.select(1)
        box.tuning.values["alias"].set("old alias")
        self.spin()
        with patch("tkinter.messagebox.askyesnocancel",side_effect=[None,False]):
            self.click_caption("返回实例")
            self.assertIs(self.g["sheet"],box)
            self.assertEqual(box.values["name"].get(),"draft")
            self.click_caption("返回实例")
        self.assertFalse(box.winfo_ismapped())
        self.g["edit_profile"]()
        self.spin()
        self.assertFalse(box.dirty())
        self.assertEqual(box.values["name"].get(),"")
        self.assertEqual(box.tuning.values["alias"].get(),"")
        self.assertEqual(direct.read_cards(),[])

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

    def test_small_window_and_single_write(self):
        from prism.controls import px
        from concurrent.futures import Future
        self.w.geometry(f"{px(865)}x{px(422)}")
        self.g['edit_profile']()
        self.spin()
        box=self.g['sheet']
        self.assertEqual(box.area.yview()[0],0)
        self.assertLess(box.area.winfo_rooty()+box.area.winfo_height(),self.w.winfo_rooty()+self.w.winfo_height()-px(35))
        for key,value in dict(name="Sample",key="example",url="https://provider.example",model="alpha").items():
            box.values[key].set(value)
        box.tuning.values["stream"].set("200")
        box.save()
        self.spin()
        field=box.tuning.inputs["stream"]
        self.assertEqual(box.tuning.book.index("current"),2)
        self.assertGreaterEqual(field.winfo_rooty(),box.area.winfo_rooty())
        self.assertLessEqual(field.winfo_rooty()+field.winfo_height(),box.area.winfo_rooty()+box.area.winfo_height())
        box.tuning.values["stream"].set("2")
        pending=Future()
        with patch.object(self.g["pool"],"submit",return_value=pending) as submit:
            box.save()
            box.save()
            self.assertTrue(box.saving)
            submit.assert_called_once()
            self.assertFalse(self.g["close_sheet"]())
        pending.set_exception(Exception())
        self.spin()
        self.assertFalse(box.saving)
        self.assertTrue(box.dirty())

    def test_keyboard_rows_and_wheel(self):
        from types import SimpleNamespace
        from direct import Card
        g=self.g
        h=g["home"]
        cards=[Card(str(i),str(i),model_ids=("other-"+str(i),)) for i in range(22)]
        g["rows"].update({c.id:c for c in cards})
        g["update_rows"]()
        for _ in range(4):
            g["wheel_scroll"](SimpleNamespace(delta=-30,widget=h))
        self.assertEqual(h.offset,1)
        h.locate("19")
        h.move_row(1)
        self.assertEqual(h.key,"launch20")
        g["edit_profile"]()
        g["close_sheet"](saved=True)
        self.assertEqual(h.row_id,"20")
        h.query.set("other-18")
        self.assertEqual([c.id for c,*_ in h.visible],["18"])

    def test_interrupt_tabs_and_scroll(self):
        from prism import controls
        self.w.geometry(f"{controls.px(865)}x{controls.px(422)}")
        self.source.set_result((None,{"alpha":{"context_window":128000}}))
        g=self.g
        g["edit_profile"]()
        b=g["sheet"]
        self.spin(200)
        rail=b.tuning.rail
        with patch.object(controls,"MOTION",True):
            for index in (2,0,1):
                rail.event_generate("<Button-1>",x=controls.px(34+110*index),y=controls.px(16))
                self.spin(25)
            self.spin(210)
            self.assertEqual(b.tuning.book.index("current"),1)
            self.assertEqual(rail.position,1)
            self.assertIsNone(rail.job)
            area=b.area
            area.glide(2)
            self.spin(170)
            self.assertGreater(area.yview()[0],0)
            area.glide(-1)
            b.tuning.book.select(0)
            self.spin()
            self.assertIsNone(area.job)
            b.values["url"].set("https://example.test/v1")
            self.spin()
            self.assertEqual(b.route.previous[1],"example.test")
            g["close_sheet"](True)
            self.spin()
            self.assertIsNone(b.route.job)
        with patch.object(controls,"MOTION",False):
            g["edit_profile"]()
            self.spin()
            rail.event_generate("<Button-1>",x=controls.px(250),y=controls.px(12))
            self.spin()
            self.assertEqual(rail.position,2)
            self.assertIsNone(rail.job)

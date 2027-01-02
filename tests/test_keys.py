"""Multiple keys share one editor but never a launch identity or credentials."""
import time
from threading import Event
from concurrent.futures import Future
from unittest.mock import patch

import direct
from app_fixture import AppTest
from prism import controls as ui
from prism.window import minimum
from test_editor import find_button
from test_profiles import sample


class Keys(AppTest):
    def wait_for(self,predicate):
        deadline=time.monotonic()+3
        while not predicate():
            if self.errors:
                raise self.errors[0]
            if time.monotonic()>deadline:
                self.fail("Timed out waiting for the key editor")
            self.spin(15)

    def setUp(self):
        super().setUp()
        self.source.set_result((None,{"alpha":{},"beta":{}}))
        self.ident=direct.save_profile(sample())
        self.box=self.g["workspace"]
        self.g["refresh"]()
        self.wait_for(lambda:self.box.ready and self.box.profile_id==self.ident)
        self.spin(40)

    def open(self):
        self.box.key_button.invoke()
        self.spin(40)
        panel=self.g["inspector"]
        self.assertIsNotNone(panel)
        self.assertEqual(panel.secret.get(),"")
        self.assertEqual(panel.entry["show"],"●")
        return panel

    def add_key(self):
        panel=self.open()
        panel.add.invoke()
        panel.name.set("Review")
        panel.secret.set("secondary-demo")
        panel.save_button.invoke()
        self.wait_for(lambda:self.box.ready and self.box.revision==2)
        self.assertEqual(self.box.values["key"].get(),"")
        selected=self.g["rows"][self.ident]
        self.assertEqual(selected.key_name,"Review")
        self.assertEqual(self.box.key_id,selected.key_id)
        self.assertEqual(self.g["shoulder"].record[-1],"Review")
        self.assertEqual(len(self.g["rows"]),1)
        return selected

    def test_edit_fetch_copy_and_remove(self):
        self.w.geometry("%dx%d"%minimum())
        review=self.add_key()
        self.spin(45)
        self.assertTrue(self.box.key_button.winfo_viewable())
        self.assertLessEqual(self.box.key_button.winfo_rooty()+self.box.key_button.winfo_height(),
                             self.box.fields["key"].winfo_rooty()+ui.px(32))
        late=Future()
        late.set_running_or_notify_cancel()
        with patch.object(self.g["network_pool"],"submit",return_value=late) as fetch:
            find_button(self.box,"获取模型").invoke()
            self.assertEqual(fetch.call_args.args[2],"secondary-demo")
        panel=self.open()
        self.assertGreaterEqual(panel.save_button.winfo_rooty(),panel.entry.winfo_rooty()+panel.entry.winfo_height())
        panel.list.selection_set("0")
        self.spin()
        panel.use.invoke()
        self.wait_for(lambda:self.box.ready and not self.box.key_id)
        late.set_result(("https://bad.example",["unexpected"]))
        self.spin(60)
        self.assertEqual(self.box.values["url"].get(),"https://provider.example")
        self.assertNotIn("unexpected",self.box.shown)
        panel=self.open()
        panel.edit(1)
        panel.name.set("Secondary")
        panel.save_button.invoke()
        self.wait_for(lambda:self.box.ready and self.box.revision==3)
        self.assertEqual(self.g["rows"][self.ident].root,review.root)
        self.box.values["key"].set("replacement")
        self.box.save()
        self.wait_for(lambda:self.box.ready and self.box.revision==4)
        data,_=direct.profile(self.ident)
        self.assertEqual(data["key"],"example")
        self.assertEqual(data["keys"][0]["key"],"replacement")
        self.assertEqual(data["keys"][0]["name"],"Secondary")
        self.g["edit_profile"](self.g["rows"][self.ident],True)
        box=self.g["sheet"]
        self.wait_for(lambda:box.ready and not box.loading)
        box.save()
        self.wait_for(lambda:len(self.g["rows"])==2 and self.box.ready)
        copy,_=direct.profile(self.g["current_id"])
        self.assertEqual(copy["key"],"replacement")
        self.assertFalse(copy.get("keys"))
        self.g["select_card"](self.ident)
        self.wait_for(lambda:self.box.ready and self.box.profile_id==self.ident)
        panel=self.open()
        self.assertEqual(panel.index,1)
        with patch("tkinter.messagebox.askokcancel",return_value=True):
            panel.remove.invoke()
        self.wait_for(lambda:self.box.ready and self.box.revision==5)
        self.assertFalse(self.box.key_id)
        self.assertEqual(direct.profile(self.ident)[0]["keys"],[])

    def test_distinct_launch_focus_and_close(self):
        review=self.add_key()
        main=review.for_key("")
        live={}
        both_started=Event()
        def observe(cards):
            return live.copy(),{c.id:c.revision for c in cards}
        def launch(entry,exe,activate):
            card=entry[0]
            self.assertFalse(activate)
            self.assertEqual(entry[3],"secondary-demo" if card.key_id else "example")
            if card.key_id:
                self.assertTrue(both_started.wait(2),"A sibling blocked the second key launch")
            else:
                both_started.set()
            live[card.root]=direct.Runtime(7811+len(live),12.,True,card.revision,card.model)
            direct.running.return_value={r:v.pid for r,v in live.items()}
        def quit_one(c,pid,started):
            del live[c.root]
            direct.running.return_value={r:v.pid for r,v in live.items()}
        with patch.object(direct,"observe",side_effect=observe),patch.object(direct,"launch",side_effect=launch) as start, \
                patch.object(direct,"focus",return_value=True) as focus,patch.object(direct,"has_backend",return_value=True), \
                patch.object(direct.psutil,"Process"),patch.object(direct,"quit_instance",side_effect=quit_one) as quit_request:
            self.box.fire.invoke()
            panel=self.open()
            panel.edit(0)
            self.assertEqual(panel.start["state"],"normal")
            panel.start.invoke()
            self.wait_for(lambda:len(self.g["active"])==2 and not self.g["pending"] and self.box.ready)
            self.assertEqual(start.call_count,2)
            panel=self.open()
            panel.edit(1)
            self.assertEqual(panel.start["text"],"切回窗口")
            self.assertEqual(panel.remove["state"],"disabled")
            pid=live[review.root].pid
            panel.start.invoke()
            self.wait_for(lambda:focus.called and self.box.ready)
            focus.assert_called_once_with(pid)
            self.assertEqual(start.call_count,2)
            panel=self.open()
            with patch("tkinter.messagebox.askokcancel",return_value=True):
                panel.stop.invoke()
            self.wait_for(lambda:len(self.g["active"])==1 and not self.g["closing"])
            quit_request.assert_called_once_with(review,pid,12.)
            self.assertEqual(set(live),{main.root})
            self.assertEqual(self.box.fire["text"],"启动直连")

    def test_queue_keeps_its_key_and_draft_can_be_cancelled(self):
        review=self.add_key()
        plan=self.g["plan"]
        plan.start([review])
        panel=self.open()
        panel.edit(0)
        panel.use.invoke()
        self.wait_for(lambda:self.box.ready and not self.box.key_id)
        with patch.dict(self.g,{"open_one":lambda c,b:plan.record(c,"started")}):
            self.g["next_one"]()
        self.assertEqual(list(plan.results),[review.run_id])
        panel=self.open()
        panel.add.invoke()
        panel.name.set("Unsaved")
        with patch("tkinter.messagebox.askokcancel",return_value=False):
            panel.dismiss()
        self.assertIs(self.g["inspector"],panel)
        with patch("tkinter.messagebox.askokcancel",return_value=True):
            panel.dismiss()
        self.assertIsNone(self.g["inspector"])
        self.assertEqual(len(direct.profile(self.ident)[0]["keys"]),1)

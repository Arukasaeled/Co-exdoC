"""Exercise the single-window renderer and integrated editor with disposable profiles."""
import io
import json
import time
from concurrent.futures import Future
import tkinter as tk
from unittest.mock import patch
from urllib.error import HTTPError

import direct
from app_fixture import AppTest
from prism import controls as ui
from prism.scene import ACTION, detents, primary_key, viewport
from prism.window import minimum
from test_editor import find_button
from test_profiles import sample


class Console(AppTest):
    def setUp(self):
        super().setUp()
        self.source.set_result((None,{"alpha":{}, "beta":{}, "gamma":{}}))
        self.ids=[direct.save_profile(sample(name)) for name in ("A","B","C")]
        self.g["refresh"]()
        self.box=self.g["workspace"]
        self.shell=self.g["shell"]
        # The asynchronous profile read, native focus and first GPU frame can
        # complete on different ticks, especially on a cold Windows desktop.
        deadline=time.monotonic()+2
        while not (self.box.ready and self.box.profile_id==self.ids[0] and "gamma" in self.box.shown
                   and self.shell.scene.dial[2] and self.shell.scene.hit(*self.shell.scene.dial[:2])==self.ids[0]):
            if time.monotonic()>=deadline:
                self.fail("First profile and model list did not become interactive")
            self.spin(20)
        self.assertEqual(self.box.profile_id,self.ids[0])
        self.assertEqual(self.box.values["key"].get(),"")

    def test_wheel_keyboard_and_dirty_save(self):
        for _ in range(3):
            self.shell.scroll(-30)
        self.assertEqual(self.g["current_id"],self.ids[0])
        self.shell.scroll(-30)
        self.spin(180)
        self.assertEqual(self.box.values["name"].get(),"B")
        self.box.values["name"].set("Renamed")
        with patch("tkinter.messagebox.askyesnocancel",side_effect=[None,True]):
            self.g["step_card"](1)
            self.assertEqual(self.g["current_id"],self.ids[1])
            self.g["step_card"](1)
            self.spin(320)
        self.assertEqual(direct.profile(self.ids[1])[0]["name"],"Renamed")
        self.assertEqual(self.box.values["name"].get(),"C")
        self.w.focus_force()
        self.w.event_generate("<Right>")
        self.spin(150)
        self.assertEqual(self.box.values["name"].get(),"A")
        with patch.dict(self.g,{"open_one":lambda card:self.assertEqual(card.id,self.ids[0])}):
            self.w.event_generate("<Return>")
            self.assertGreater(self.shell.scene.fired,0)
            size,_=self.shell.size
            self.assertEqual(self.shell.scene.touch_point,primary_key(*(v/ui.SCALE for v in size))[:2])

    def test_star_save_and_external_change(self):
        box=self.box
        x,y,w,h=box.choices.bbox("beta","default")
        box.choices.event_generate("<ButtonPress-1>",x=x+w//2,y=y+h//2)
        self.spin()
        self.assertEqual(box.values["model"].get(),"beta")
        self.w.focus_force()
        self.w.event_generate("<Control-Return>")
        self.spin(300)
        saved,rev=direct.profile(self.ids[0])
        self.assertEqual(saved["model"],"beta")
        self.assertEqual(saved["key"],"example")
        self.assertEqual((box.profile_id,box.revision),(self.ids[0],rev))
        box.values["name"].set("Local draft")
        direct.save_profile(dict(saved,name="Other window"),self.ids[0],rev)
        self.g["refresh"](True)
        self.spin(120)
        self.assertEqual(box.values["name"].get(),"Local draft")
        box.save()
        self.spin(100)
        self.assertTrue(box.dirty())
        self.assertEqual(direct.profile(self.ids[0])[0]["name"],"Other window")

    def test_model_face_accepts_input_between_glyphs(self):
        box=self.box
        view,canvas=box.choices,self.shell.canvas
        x,y,w,h=view.bbox("beta","default")
        def point(sequence,dx=x+ui.px(7),dy=y+ui.px(7),**kw):
            canvas.event_generate(sequence,x=view.winfo_rootx()-canvas.winfo_rootx()+dx,
                                  y=view.winfo_rooty()-canvas.winfo_rooty()+dy,**kw)
        point("<Motion>")
        self.assertEqual(view.over,"beta")
        point("<ButtonPress-1>")
        self.assertIsNone(self.shell.drag)
        self.assertEqual(box.values["model"].get(),"beta")
        self.spin(130)
        self.assertEqual(box.board.chips(time.monotonic())[5],1.)
        point("<ButtonRelease-1>",dx=-30)
        self.spin(260)
        self.assertEqual(box.board.chips(time.monotonic())[5],0.)
        point("<Motion>",dx=-30)
        self.assertEqual(view.over,"")
        point("<ButtonPress-1>",dx=ui.px(88))
        point("<ButtonRelease-1>",dx=ui.px(88))
        self.spin(90)
        self.assertTrue(box.board.opened)
        self.assertEqual(box.tuning.current,"beta")
        self.assertIsNone(self.shell.drag)

    def test_late_profile_and_model_response(self):
        import win32gui as gui
        first=Future()
        first.set_running_or_notify_cancel()
        with patch.object(self.g["network_pool"],"submit",return_value=first):
            find_button(self.box,"获取模型").invoke()
        late=Future()
        late.set_running_or_notify_cancel()
        with patch.object(self.g["pool"],"submit",return_value=late):
            self.g["step_card"](1)
            # A short 84 ms quiet window coalesces detents before reading the
            # selected card, leaving the previous editor inert while it moves.
            self.spin(235)
        self.assertIs(self.box.read_job,late)
        self.assertFalse(gui.IsWindowEnabled(self.box.winfo_id()))
        self.assertFalse(self.box.ready)
        self.assertFalse(any(w.winfo_ismapped() and w.winfo_width()>=.95*self.box.winfo_width()
                             for w in self.box.winfo_children() if isinstance(w,tk.Label)))
        with patch.dict(self.g,{"open_one":self.fail}),patch.object(direct,"save_profile") as save:
            self.g["fire"]()
            self.box.save()
            save.assert_not_called()
        self.g["step_card"](1)
        self.spin(140)
        late.set_result(direct.profile(self.ids[1]))
        first.set_result(("https://wrong.example",["wrong"]))
        self.spin(80)
        self.assertEqual(self.box.values["name"].get(),"C")
        self.assertEqual(self.box.values["url"].get(),"https://provider.example")
        self.assertNotIn("wrong",self.box.shown)
        self.assertFalse(self.box.dirty())
        self.assertTrue(gui.IsWindowEnabled(self.box.winfo_id()))

    def test_gpu_wait_keeps_the_tk_event_loop_responsive(self):
        shell=self.shell
        painter=shell.painter
        readback=painter.readback
        delayed=[3]
        def overlap(dest,*,wait=True):
            self.assertFalse(wait)
            if delayed[0]:
                delayed[0]-=1
                return False
            return readback(dest,wait=wait)
        with patch.object(painter,"readback",side_effect=overlap):
            started=time.perf_counter()
            latency=[]
            self.w.after(3,lambda:latency.append(time.perf_counter()-started))
            shell.draw()
            self.spin(55)
        self.assertEqual(delayed,[0])
        self.assertEqual(len(latency),1)
        self.assertLess(latency[0],.045)
        # The painted current moves continuously while foregrounded, so a
        # following frame may already have been submitted by this check.
        self.assertFalse(self.errors)

    def test_first_profile_read_starts_before_the_spring_landing(self):
        shell,box=self.shell,self.box
        shell.last_scroll=-1.
        self.assertGreater(len(shell.scene.data),1)
        with patch.object(direct,"profile",wraps=direct.profile) as read:
            shell.scroll(-120)
            self.assertEqual(self.g["current_id"],self.ids[1])
            self.assertEqual(shell.scene.touch_point,shell.scene.dial[:2])
            self.assertEqual(box.profile_id,self.ids[1])
            self.assertEqual(box.values["name"].get(),"A")
            self.assertIsNotNone(box.read_timer)
            self.spin(45)
            read.assert_not_called()
            self.spin(120)
            read.assert_called_once_with(self.ids[1])
            self.assertTrue(box.ready)
            self.assertEqual(box.values["name"].get(),"B")
            self.assertTrue(shell.scene.animating)

    def test_dial_reads_only_the_settled_profile(self):
        box=self.box
        hint,=box.search.winfo_children()
        self.assertTrue(hint.winfo_viewable())
        self.assertEqual(hint["text"],"搜索模型")
        with patch.object(direct,"profile",wraps=direct.profile) as read:
            for delta in (-120,-120,120,-120,120):
                self.shell.scroll(delta)
            self.assertEqual(self.g["current_id"],self.ids[1])
            self.assertFalse(box.ready)
            self.assertEqual(box.values["name"].get(),"A")
            read.assert_not_called()
            self.spin(200)
            read.assert_called_once_with(self.ids[1])
            self.assertEqual(box.values["name"].get(),"B")
            self.assertTrue(box.ready)

    def test_fractional_wheel_and_grip_extend_pending_selection(self):
        shell,box=self.shell,self.box
        scene=shell.scene
        x,y,r=scene.dial
        with patch.object(direct,"profile",wraps=direct.profile) as read:
            shell.scroll(-120)
            original=box.read_timer
            shell.scroll(-15)
            self.assertGreater(scene.offset,.6)
            self.assertLess(scene.velocity,0)
            self.assertNotEqual(original,box.read_timer)
            shell.canvas.event_generate("<ButtonPress-1>",x=ui.px(x-.8*r),y=ui.px(y))
            self.assertTrue(scene.gripped)
            self.assertIsNone(box.read_timer)
            self.spin(225)
            read.assert_not_called()
            shell.canvas.event_generate("<ButtonRelease-1>",x=ui.px(x-.8*r),y=ui.px(y))
            self.spin(120)
            read.assert_called_once_with(self.ids[1])
            self.assertEqual(box.values["name"].get(),"B")

    def test_failed_profile_read_clears_old_fields_and_recovers_on_refresh(self):
        box=self.box
        with patch.object(direct,"profile",side_effect=direct.Problem("读取失败")):
            self.shell.scroll(-120)
            self.spin(240)
        self.assertEqual(box.profile_id,self.ids[1])
        self.assertFalse(box.ready or box.loading or box.active)
        self.assertFalse(box.choices.get_children())
        self.assertFalse(any(field.get() for field in box.values.values()))
        self.assertEqual(self.g["key_mode"](),4)
        self.w.focus_force()
        self.w.event_generate("<F5>")
        self.spin(280)
        self.assertTrue(box.ready and box.active)
        self.assertEqual(box.values["name"].get(),"B")
        self.assertFalse(box.dirty())

    def test_drag_rejects_jitter_and_flushes_the_last_move_on_release(self):
        s=self.shell
        s.start_drag((200,250))
        with patch.object(s,"move") as move:
            s.queue_drag((201,249))
            self.assertIsNone(s.drag_job)
            s.queue_drag((211,240))
            job=s.drag_job
            s.queue_drag((222,237))
            self.assertEqual(s.drag_job,job)
            s.end_drag()
            self.spin(35)
            move.assert_called_once_with((222,237))
            self.assertIsNone(s.drag)
            self.assertIsNone(s.drag_job)

    def test_pull_reversal_and_release(self):
        scene=self.shell.scene
        x,y,r=scene.dial
        stride=.285*r
        def drag(event,t):
            self.shell.canvas.event_generate("<"+event+">",x=ui.px(x),y=ui.px(y+t*stride))
            self.spin(38)
        def position(key):
            return next(row[2] for row in scene.hits if row[0]==key)
        with patch.dict(self.g,{"open_one":self.fail}):
            drag("ButtonPress-1",0)
            self.assertTrue(scene.gripped)
            self.assertEqual(scene.down,self.ids[0])
            self.assertGreater(scene.levels[self.ids[0]][1],.8)
            drag("B1-Motion",-.32)
            self.assertAlmostEqual(position(self.ids[0]),y-.32*stride,delta=1)
            self.assertEqual(self.g["current_id"],self.ids[0])
            drag("ButtonRelease-1",-.32)
            self.assertFalse(scene.gripped)
            self.spin(240)
            self.assertAlmostEqual(position(self.ids[0]),y)
            drag("ButtonPress-1",0)
            drag("B1-Motion",-.73)
            self.assertEqual(self.g["current_id"],self.ids[1])
            self.assertAlmostEqual(position(self.ids[1]),y+.27*stride,delta=1)
            self.spin(130)
            self.assertEqual(self.box.values["name"].get(),"A")
            self.assertFalse(self.box.ready)
            self.assertIsNone(self.box.read_job)
            drag("B1-Motion",.68)
            self.assertEqual(self.g["current_id"],self.ids[2])
            with patch.object(direct,"profile",wraps=direct.profile) as read:
                drag("ButtonRelease-1",.68)
                read.assert_called_once_with(self.ids[2])
            self.spin(240)
            self.assertAlmostEqual(position(self.ids[2]),y)
            self.assertEqual(self.box.values["name"].get(),"C")
            self.assertIsNone(scene.pull)
            self.assertIsNone(self.shell.turn)
            # A native confirmation dialog can take capture during a drag.
            self.box.values["name"].set("Draft")
            def cancel(*args,**kwargs):
                self.w.event_generate("<FocusOut>")
                return None
            with patch("tkinter.messagebox.askyesnocancel",side_effect=cancel):
                drag("ButtonPress-1",0)
                drag("B1-Motion",-.75)
            self.assertIsNone(self.shell.turn)
            self.assertIsNone(scene.pull)
            self.assertFalse(scene.gripped)
            self.assertEqual(self.box.values["name"].get(),"Draft")

    def test_drawer_keyboard_and_focus(self):
        box=self.box
        rail=box.tuning.rail
        self.w.geometry("%dx%d"%minimum())
        box.fields["name"].focus_force()
        def key(sequence):
            self.w.focus_get().event_generate("<"+sequence+">")
            self.spin(240)
        for number,target in [(2,box.tuning.target),(3,box.tuning.inputs["context"])]:
            key(f"Control-Key-{number}")
            self.assertEqual(self.w.focus_get(),target)
            self.assertEqual(rail.position,number-1)
            self.assertTrue(box.drawer.winfo_ismapped())
            self.assertLess(box.drawer.winfo_rooty()+box.drawer.winfo_height(),rail.winfo_rooty())
            self.assertLess(box.drawer.winfo_rootx()+box.drawer.winfo_width(),box.aside.winfo_rootx())
            key("Tab")
            self.assertTrue(str(self.w.focus_get()).startswith(str(box.area)+"."))
        key("Control-Key-1")
        self.assertFalse(box.board.opened)
        self.assertEqual(self.w.focus_get(),self.w)
        for index,field in [(0,"header"),(3,"extra")]:
            rail.event_generate("<Button-1>",x=ui.px(34+110*index),y=ui.px(16))
            self.spin(235)
            self.assertEqual(self.w.focus_get(),box.fields[field])
            self.assertEqual(rail.position,index)
        key("Escape")
        self.assertFalse(box.drawer.winfo_ismapped())
        self.assertEqual(rail.itemcget(rail.bar,"state"),"hidden")
        key("Control-Key-3")
        box.tuning.values["context"].set("160k")
        key("Control-Return")
        self.assertEqual(direct.profile(self.ids[0])[0]["settings"]["model_context_window"],160000)

    def test_rocker_releases_outside_its_lettering(self):
        rail,canvas=self.box.tuning.rail,self.shell.canvas
        self.w.focus_force()
        x=rail.winfo_rootx()-canvas.winfo_rootx()+int(2*rail.pitch)+ui.px(8)
        y=rail.winfo_rooty()-canvas.winfo_rooty()+ui.px(10)
        canvas.event_generate("<Motion>",x=x,y=y)
        canvas.event_generate("<ButtonPress-1>",x=x,y=y)
        self.spin(70)
        self.assertEqual(rail.touch(time.monotonic())[:3],(2,2,1.))
        self.assertIsNone(self.shell.drag)
        self.assertTrue(self.box.board.opened)
        canvas.event_generate("<ButtonRelease-1>",x=x,y=y+ui.px(60))
        self.spin(245)
        self.assertEqual(rail.touch(time.monotonic())[2:],(0.,2))
        self.assertEqual(self.w.focus_get(),self.box.tuning.inputs["context"])

    def test_native_lists_do_not_add_windows_or_discard_edits(self):
        import win32gui as gui
        box=self.box
        box.fields["name"].focus_force()
        box.values["name"].set("local draft")
        box.fields["name"].event_generate("<F6>")
        self.spin(90)
        inspector=self.g["inspector"]
        self.assertIs(self.w.grab_current(),inspector)
        self.assertTrue(gui.IsChild(self.shell.owner,inspector.winfo_id()))
        choices=self.w.focus_get()
        self.assertIsInstance(choices,tk.Listbox)
        self.assertEqual(choices.size(),3)
        choices.event_generate("<Tab>")
        self.assertIsInstance(self.w.focus_get(),tk.Button)
        self.w.focus_get().event_generate("<Escape>")
        self.spin()
        self.assertIsNone(self.g["inspector"])
        self.assertEqual(self.w.focus_get(),box.fields["name"])
        self.assertEqual(box.values["name"].get(),"local draft")
        self.g["close_results"].append("Demo · 已退出")
        self.g["details"]()
        self.spin()
        self.assertIsInstance(self.w.focus_get(),tk.Text)
        self.assertTrue(gui.IsChild(self.shell.owner,self.g["inspector"].winfo_id()))
        self.w.focus_get().event_generate("<Escape>")
        self.assertIsNone(self.g["inspector"])
        self.assertTrue(box.dirty())

    def test_dial_and_lower_key_use_visible_state(self):
        s=self.shell
        self.w.focus_force()
        seen=[]
        def click(key):
            _,x,y,*_=next(slot for slot in s.scene.hits if slot[0]==key)
            widget=s.canvas if key is ACTION else self.box.board
            x+= (self.w.winfo_rootx()-widget.winfo_rootx())/ui.SCALE
            y+= (self.w.winfo_rooty()-widget.winfo_rooty())/ui.SCALE
            for event in ("<Motion>","<ButtonPress-1>","<ButtonRelease-1>"):
                widget.event_generate(event,x=ui.px(x),y=ui.px(y))
            self.spin(285)
        with patch.dict(self.g,{"open_one":lambda card:seen.append(card.id)}):
            click(self.ids[1])
            self.assertEqual(self.box.profile_id,self.ids[1])
            click(ACTION)
            self.assertEqual(seen,[self.ids[1]])
            self.g["search_profiles"]()
            self.spin(140)
            self.assertEqual(s.scene.dial[2],0)
            click(ACTION)
            self.assertFalse(self.g["overview"])
            self.g["edit_profile"]()
            self.spin(150)
            click(ACTION)
            self.assertIn("实例名称",self.g["editor_box"].validation)
            self.assertEqual(seen,[self.ids[1]])

    def test_model_fetch_and_visible_pins(self):
        box=self.box
        board,view=box.board,box.choices
        names=["alpha","beta",*("remote-"+str(i) for i in range(40))]
        body=json.dumps({"data":[{"id":s} for s in names]}).encode()
        with patch.object(direct,"build_opener") as make:
            make.return_value.open.return_value=io.BytesIO(body)
            find_button(box,"获取模型").invoke()
            self.spin(260)
            self.assertEqual(make.return_value.open.call_args.args[0].full_url,"https://provider.example/models")
        self.assertEqual(box.shown,names)
        self.assertGreater(board.finished,board.started)

        self.assertLess(view.yview()[1]-view.yview()[0],.99)
        view.yview_moveto(.2)
        before=view.yview()[0]
        view.event_generate("<MouseWheel>",delta=-120)
        self.spin(50)
        self.assertGreater(view.yview()[0],before,(view.yview(),view.glide_speed,view.glide_job,view.glide_time))
        mid=view.yview()[0]
        self.spin(250)
        self.assertGreater(view.yview()[0],mid)
        self.assertIsNone(view.glide_job)
        view.yview_moveto(0)

        def verify():
            self.spin(100)
            expected=[]
            top=view.winfo_rooty()-board.winfo_rooty()
            for slug in box.shown:
                bounds=view.bbox(slug)
                if not bounds:
                    continue
                mid=bounds[1]+bounds[3]/2
                if bounds[1]<view.winfo_height() and bounds[1]+bounds[3]>0:
                    mode=2 if slug==box.values["model"].get() else int(slug in box.selection.enabled)
                    expected.append(((top+mid)/ui.SCALE,mode))
            self.assertEqual(board.pins,expected)
            self.assertEqual(board.pin_clip,(top/ui.SCALE,(top+view.winfo_height())/ui.SCALE))
            signals=board.signals(time.monotonic())
            self.assertEqual(signals[7],len(expected))
            self.assertEqual(signals[12:],[v for row in expected for v in row])

        verify()
        # Check a fractional position without depending on timer precision.
        view.show_rows(1.25)
        verify()
        self.assertLess(board.pins[-1][0]-board.bed[2]/2,board.pin_clip[1])
        self.assertGreater(board.pins[-1][0],board.pin_clip[1])
        view.show_rows(1.75)
        verify()
        self.assertLess(board.pins[0][0],board.pin_clip[0])
        self.assertGreater(board.pins[0][0]+board.bed[2]/2,board.pin_clip[0])
        view.yview_moveto(0)
        verify()
        y=view.bbox("alpha")[3]//2
        view.event_generate("<Motion>",x=ui.px(25),y=y)
        self.assertEqual(view.over,"alpha")
        canvas=self.shell.canvas
        canvas.event_generate("<MouseWheel>",delta=-120,x=view.winfo_rootx()-canvas.winfo_rootx()+ui.px(98),
                              y=view.winfo_rooty()-canvas.winfo_rooty()+y)
        verify()
        self.assertNotEqual(view.identify_row(y),"alpha")
        self.assertEqual(self.g["current_id"],self.ids[0])
        view.yview_moveto(1)
        verify()
        self.assertEqual(view.over,view.identify_row(y))
        self.assertNotEqual(view.over,"alpha")
        self.assertTrue(board.pins and not any(mode for _,mode in board.pins))
        box.keyword.set("remote-39")
        verify()
        self.assertEqual(len(board.pins),1)
        self.assertEqual(view.over,"remote-39")
        view.focus_force()
        view.event_generate("<space>")
        verify()
        self.assertEqual(board.pins[0][1],1)
        view.event_generate("<Control-d>")
        verify()
        self.assertEqual(board.pins[0][1],2)
        box.keyword.set("no-match")
        verify()
        self.assertEqual(board.pins,[])
        self.assertFalse(view.over)
        box.keyword.set("")
        view.yview_moveto(0)
        verify()
        self.assertEqual(board.pins[0][1],1)

    def test_instance_overview_scroll_has_an_inertial_tail(self):
        home=self.g["home"]
        for index in range(20):
            direct.save_profile(sample(f"Scroll {index:02d}"))
        self.g["refresh"]()
        self.spin(230)
        self.g["search_profiles"]()
        self.spin(60)
        self.assertGreater(home.maximum,0)
        home.show_rows(.1)
        key="launch"+self.ids[1]
        x,y,w,h,_=home.actions[key]
        with patch.object(home,"render",wraps=home.render) as rebuilt:
            home.show_rows(.4)
            rebuilt.assert_not_called()
        moved=home.actions[key][1]
        self.assertAlmostEqual(y-moved,.3*home.row_height,delta=1)
        point=tk.Event()
        point.x,point.y=ui.px(x+w/2),ui.px(moved+h/2)
        self.assertEqual(home.hit(point),key)
        home.show_rows(0)
        home.glide(1)
        home.glide(1)
        home.glide(1)
        self.spin(50)
        self.assertGreater(home.offset,0,(home.maximum,home.capacity,home.glide_speed,home.glide_remainder,
                                           home.glide_job,home.winfo_ismapped()))
        intermediate=home.offset
        self.spin(430)
        self.assertGreater(home.offset,intermediate)
        self.assertIsNone(home.glide_job)

    def test_failed_and_invalidated_fetch(self):
        box=self.box
        initial=box.shown.copy()
        with patch.object(direct,"build_opener") as make:
            make.return_value.open.side_effect=HTTPError("https://provider.example",401,"Denied",{},None)
            find_button(box,"获取模型").invoke()
            self.spin(200)
        self.assertEqual(box.shown,initial)
        self.assertIn("鉴权失败",self.g["foot"].message)
        self.assertTrue(self.g["foot"].bad)
        self.assertLess(box.board.signals(time.monotonic())[8],0)
        stale=Future()
        stale.set_running_or_notify_cancel()
        with patch.object(self.g["network_pool"],"submit",return_value=stale):
            find_button(box,"获取模型").invoke()
        box.values["url"].set("https://new.example")
        stale.set_result(("https://wrong.example",["wrong"]))
        self.spin(130)
        self.assertEqual(box.shown,initial)
        self.assertEqual(box.values["url"].get(),"https://new.example")
        self.assertLess(box.board.signals(time.monotonic())[8],0)
        self.assertEqual(find_button(box,"获取模型")["state"],"normal")

    def test_reduced_motion_and_lighting(self):
        s=self.shell
        with patch.object(ui,"MOTION",False),patch.object(ui,"motion_preference"):
            angle=s.scene.rotation
            self.g["step_card"](1)
            self.spin(180)
            self.assertFalse(s.scene.animating)
            self.assertNotEqual(s.scene.rotation,angle)
            self.assertEqual(s.scene.hit(*s.scene.dial[:2]),self.ids[1])
            self.assertEqual(s.scene.intensity,0)
            self.assertEqual((self.box.winfo_x(),self.box.winfo_y()),(0,0))
            self.assertFalse(s.precise)
            self.box.board.branch(2)
            self.assertIsNone(self.box.board.slide)
            self.assertIsNone(self.box.tuning.rail.job)
            self.assertEqual(self.box.tuning.rail.position,2)
            self.box.board.close()
            self.spin(90)
            before=bytes(s.buffer)
            self.g["toggle_frost"]()
            self.spin(125)
            self.assertFalse(self.g["home"].frost_on)
            self.assertTrue(before==bytes(s.buffer),"disabled animations changed the painted surface")
            self.assertIsNone(s.job)

    def test_ambient_flow_runs_without_pointer_and_keeps_alpha_stable(self):
        shell=self.shell
        shell.scene.pointer=False
        shell.scene.on_surface=False
        shell.scene.intensity=0
        shell.redraw()
        self.spin(160)
        before=bytes(shell.buffer)
        self.spin(180)
        after=bytes(shell.buffer)
        self.assertFalse(shell.scene.pointer)
        self.assertNotEqual(before,after,"ambient GPU flow stopped with the pointer outside")
        self.assertEqual(before[3::4],after[3::4],"ambient movement changed transparent hit coverage")
        self.assertIsNotNone(shell.interval,"ambient shader has no continuing frame schedule")

    def test_overview_and_preview_preserve_draft(self):
        box=self.box
        box.values["name"].set("Still editing")
        self.w.focus_force()
        self.w.event_generate("<Control-k>")
        self.spin(100)
        home=self.g["home"]
        self.assertTrue(home.winfo_ismapped())
        self.assertEqual(home.focus_get(),home.search)
        home.query.set("no such entry")
        self.assertFalse(home.visible)
        home.search.event_generate("<Escape>")
        self.assertEqual(len(home.visible),3)
        home.search.event_generate("<Escape>")
        self.spin()
        self.assertTrue(box.winfo_ismapped())
        self.g["view_link"]()
        self.spin()
        self.assertTrue(self.g["sheet"].winfo_ismapped())
        self.g["close_sheet"]()
        self.spin()
        self.assertTrue(box.dirty())
        self.assertEqual(box.values["name"].get(),"Still editing")
        with patch("tkinter.messagebox.askokcancel",return_value=False) as question, \
                patch.dict(self.g,{"open_one":self.fail}):
            self.g["fire"]()
            question.assert_called_once()
        with patch("tkinter.messagebox.askyesnocancel",return_value=False):
            self.g["step_card"](1)
        self.spin(160)
        self.assertEqual(box.profile_id,self.ids[1])
        self.assertEqual(direct.profile(self.ids[0])[0]["name"],"A")

    def test_keyboard_default_and_save_from_button(self):
        choices=self.box.choices
        choices.focus_force()
        self.spin(20)
        self.assertEqual(self.w.focus_get(),choices)
        choices.focus("gamma")
        choices.event_generate("<Control-d>")
        self.assertEqual(self.box.values["model"].get(),"gamma")
        with patch.dict(self.g,{"open_one":self.fail}):
            self.box.fire.focus_force()
            self.box.fire.event_generate("<Control-Return>")
            self.spin(300)
        self.assertEqual(direct.profile(self.ids[0])[0]["model"],"gamma")
        self.assertFalse(self.box.dirty())

    def test_combo_grab_does_not_break_dial(self):
        shell=self.shell
        x,y,r=shell.scene.dial
        self.assertGreater(r,0)
        def roll():
            shell.canvas.event_generate("<MouseWheel>",x=ui.px(x),y=ui.px(y),delta=-120)
            self.spin(150)
        for combo in (self.box.fields["model"],self.box.tuning.target):
            if combo is self.box.tuning.target:
                self.box.board.branch(1)
                self.spin(240)
                self.assertFalse(shell.scene.on_dial(x,y))
            self.w.tk.call("ttk::combobox::Post",combo)
            try:
                self.spin()
                self.assertTrue(self.w.tk.call("grab","current",self.w))
                roll()
                self.assertEqual(self.g["current_id"],self.ids[0])
            finally:
                self.w.tk.call("ttk::combobox::Unpost",combo)
            self.spin()
        self.box.board.close()
        self.spin(80)
        roll()
        self.assertEqual(self.g["current_id"],self.ids[1])

    def test_launch_focus_and_close_from_workbench(self):
        card=self.g["rows"][self.ids[0]]
        runtime=direct.Runtime(76123,12.0,True,card.revision,card.model)
        live={}
        def observe(cards):
            return live.copy(),{c.id:c.revision for c in cards}
        def launch(entry,exe,activate):
            self.assertEqual(entry[0],card)
            self.assertFalse(activate)
            live[card.root]=runtime
            direct.running.return_value={card.root:runtime.pid}
        def quit_one(c,pid,start):
            live.clear()
            direct.running.return_value={}
        with patch.object(direct,"observe",side_effect=observe), \
                patch.object(direct,"launch",side_effect=launch) as start, \
                patch.object(direct,"focus",return_value=True) as focus, \
                patch.object(direct,"has_backend",return_value=True), \
                patch.object(direct.psutil,"Process"), \
                patch.object(direct,"quit_instance",side_effect=quit_one) as quit_request:
            self.box.fire.invoke()
            self.spin(700)
            start.assert_called_once()
            self.assertEqual(self.g["shoulder"].pid,runtime.pid)
            self.assertEqual(self.box.fire["text"],"切回窗口")
            self.g["pick"](card.id)
            self.spin(180)
            focus.assert_called_once_with(runtime.pid)
            with patch("tkinter.messagebox.askokcancel",return_value=True):
                self.g["close_one"](card,runtime.pid)
                self.spin(220)
            quit_request.assert_called_once_with(card,runtime.pid,runtime.started)
            self.assertEqual(self.box.fire["text"],"启动直连")
            self.assertIsNone(self.g["shoulder"].pid)

    def test_single_root_alpha_and_detents(self):
        import win32api
        import win32gui as gui
        import win32con as wc
        shell=self.shell
        for child in (shell.hwnd,self.box.board.winfo_id(),self.box.choices.winfo_id()):
            self.assertTrue(gui.IsChild(shell.owner,child))
        self.assertTrue(gui.GetWindowLong(shell.owner,wc.GWL_EXSTYLE)&wc.WS_EX_LAYERED)
        self.assertTrue(gui.GetWindowLong(shell.client.winfo_id(),wc.GWL_STYLE)&wc.WS_CHILD)
        width,height=shell.size[0]
        def alpha(dx,dy):
            x,y=round(width*dx),round(height*dy)
            return shell.buffer[4*(width*y+x)+3]
        for x,y in ((.005,.005),(.995,.005),(.005,.995),(.995,.995),
                    (.5,.146),(.825,.777),(.50,.986)):
            self.assertEqual(alpha(x,y),0)
        for x,y in ((.28,.174),(.06,.47),(.225,.49),(.52,.50),(.50,.863)):
            self.assertEqual(alpha(x,y),255)
        self.assertEqual(shell.scene.hit(*shell.scene.dial[:2]),self.ids[0])
        self.assertEqual(shell.scene.hit(width*.5/ui.SCALE,height*.863/ui.SCALE),ACTION)
        left,top,w,h=viewport((width,height))
        key=win32api.RGB(*bytes.fromhex(ui.CLEAR[1:]))
        self.assertEqual(gui.GetLayeredWindowAttributes(shell.client.winfo_id()),
                         (key,255,wc.LWA_COLORKEY|wc.LWA_ALPHA))
        self.assertEqual((left,top),(shell.client.winfo_x(),shell.client.winfo_y()))
        self.assertEqual((w,h),(shell.client.winfo_width(),shell.client.winfo_height()))
        self.assertTrue(gui.GetWindowLong(shell.client.winfo_id(),wc.GWL_EXSTYLE)&wc.WS_EX_LAYERED)
        self.assertFalse(gui.GetWindowLong(shell.owner,wc.GWL_EXSTYLE)&wc.WS_EX_TOPMOST)
        for index in range(3):
            slots=detents(self.g["home"].data,self.ids[index])
            self.assertEqual(dict(slots)[0][0].id,self.ids[index])
            self.assertEqual(len(set(row[0].id for _,row in slots)),3)

import tkinter as tk
import unittest
from unittest.mock import Mock, patch
from prism import deck
from prism.scene import NEW, Scene
from direct import Card


class Motion(unittest.TestCase):
    def test_dial_targets_follow_loaded_profiles_before_next_gpu_frame(self):
        scene=Scene()
        scene.frame((1450,816),1,"#0c1b38",True,True,True,[0,0,1100,365,86,65,0,0,-1,10,0,1],0)
        x,y,r=scene.dial
        self.assertIs(scene.hit(x,y),NEW)
        scene.select([(Card("A","A"),0,None,"未启动")],"A")
        self.assertEqual(scene.hit(x,y),"A")
        self.assertIs(scene.hit(x,y+r*.556),NEW)
        scene.select([],None)
        self.assertIs(scene.hit(x,y),NEW)
        self.assertIsNone(scene.hit(x,y+r*.556))

    def test_precision_scroll_reverses_without_a_second_timer_and_respects_reduced_motion(self):
        from prism.scroll import RowGlide
        rows=RowGlide()
        rows.winfo_ismapped=lambda:True
        rows.after=Mock(return_value="timer")
        rows.after_cancel=Mock()
        positions=[5.]
        rows.show_rows=positions.append
        with patch.object(deck.ui,"MOTION",True):
            rows.wheel_rows(.25,positions[-1],20,2)
            self.assertTrue(5<positions[-1]<6)
            rows.wheel_rows(1,positions[-1],20,2)
            at_turn=positions[-1]
            rows.wheel_rows(-1,at_turn,20,2)
            self.assertLess(positions[-1],at_turn)
            self.assertLess(rows.glide_target,at_turn)
            rows.after.assert_called_once()
        with patch.object(deck.ui,"MOTION",False):
            for _ in range(4):
                rows.wheel_rows(.25,positions[-1],20,2)
            rows.after_cancel.assert_called_once_with("timer")
            self.assertIsNone(rows.glide_job)
            self.assertEqual(positions[-1],6)

    def test_pointer_visuals_are_filtered_while_hit_coordinates_stay_exact(self):
        scene=Scene()
        scene.select([(Card("A","A"),1,None,"未启动"),(Card("B","B"),2,None,"未启动")],"A")
        signals=[0,0,1100,365,86,65,0,0,-1,10,0,1]
        scene.mouse=(440,330)
        scene.pointer=scene.on_surface=True
        _,glyphs=scene.frame((1450,816),1,"#0c1b38",True,True,True,signals,0)
        x,y=next((cx,cy) for key,cx,cy,_,_ in scene.hits if key=="A")
        scene.mouse=(x,y)
        scene.frame((1450,816),1,"#0c1b38",True,True,True,signals,0)
        scene.mouse=(x+1,y+1)
        values,glyphs=scene.frame((1450,816),1,"#0c1b38",True,True,True,signals,0)
        self.assertLess(values[4],scene.mouse[0]-1)
        self.assertLess(values[5],scene.mouse[1]-1)
        self.assertTrue(scene.animating)
        self.assertEqual(scene.hit(*scene.mouse),"A")

    def test_desktop_pointer_leans_glass_without_activating_controls(self):
        scene=Scene()
        scene.mouse=(725,704)
        signals=[130,217,1163,366,86,65,0,0,-1,10,0,1]
        def sample(point,motion=True,lighting=True):
            scene.last-=.032
            return scene.frame((1450,816),1,"#0c1b38",True,lighting,motion,signals,0,outside=point)[0]
        right=sample((2300,1100))
        self.assertTrue(all(0<v<1 for v in right[-4:-2]))
        before=scene.hits.copy()
        left=sample((-900,-900))
        self.assertLess(left[-4],right[-4])
        self.assertEqual(scene.hits,before)
        self.assertEqual(scene.mouse,(725,704))
        self.assertIsNone(scene.hover)
        self.assertEqual(scene.intensity,0)
        self.assertEqual(sample((2300,1100),lighting=False)[-4:-2],[0.,0.])
        self.assertEqual(sample((2300,1100),motion=False)[-4:-2],[0.,0.])

    def test_two_profile_spring_keeps_the_neighbour_below_the_hub(self):
        scene=Scene()
        scene.select([(Card(s,s),i,None,"未启动") for i,s in enumerate("AB")],"A")
        signals=[0,0,1100,365,86,65,0,0,-1,10,0,1]
        for offset in (.04,0,-.04):
            scene.pull=offset
            scene.frame((1450,816),1,"#0c1b38",True,True,True,signals,0)
            x,y,r=scene.dial
            self.assertEqual(scene.hit(x,y),"A")
            self.assertEqual(scene.hit(x,y+.285*r),"B")
            self.assertIsNone(scene.hit(x,y-.285*r))

    def test_crossings_reversal_and_filter(self):
        w=tk.Tk()
        self.addCleanup(w.destroy)
        w.withdraw()
        deck.ui.setup(w)
        commands=dict.fromkeys(("warm","theme","preview","import","edit","new","refresh","quit","quit_all","open","all"),Mock())
        commands["warm"]=lambda size,dark,ready:ready(deck.frost.surfaces(*size,deck.ui.SCALE,dark))
        h=deck.Deck(w,tk.PhotoImage(width=1,height=1),commands,False)
        h.update_data([(Card(str(i),"item"),i,i,"运行中") for i in range(3)],False,True,"全部关闭",True)
        with patch.object(deck,"PREFERENCE",Mock()):
            h.begin(deck.px(990),deck.px(564))
            for i in range(50):
                h.pointer=(i,35)
                h.thaw()
                h.leave(None)
                h.after_cancel(h.motion)
                h.thaw()
                h.after_cancel(h.motion)
            h.melt=(1,2,.01)
            h.thaw()
            self.assertIsNone(h.motion)
            self.assertEqual(h.itemcget(h.spot,'state'),'hidden')
            h.toggle()
            h.toggle()
            h.settle()
            self.assertFalse(h.dark)
            for i in range(20):
                h.position(.3)
                h.choose((h.index+1)%3,False)
                self.assertIsNone(h.wipe)
                self.assertEqual(sum(k.startswith('edit') for k in h.actions),len(h.visible))
                h.toggle(False)
            self.assertFalse(h.find_withtag("previous"))
            self.assertIsNone(h.switch_job)

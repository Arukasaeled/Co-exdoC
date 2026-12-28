import tkinter as tk
import unittest
from unittest.mock import Mock, patch
import deck
from direct import Card


class Motion(unittest.TestCase):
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

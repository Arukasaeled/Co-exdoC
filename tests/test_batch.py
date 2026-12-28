from app_fixture import AppTest
from unittest.mock import patch
from direct import Card
import time

class Batches(AppTest):
    def test_cross_page_undo_preserves_queue(self):
        g=self.g
        cards=[Card(str(i),str(i),revision=1) for i in range(5)]
        g['rows'].update({c.id:c for c in cards})
        g['active'].update({c.root:100+i for i,c in enumerate(cards[:3])})
        plan=g['plan']
        plan.start(cards[3:])
        plan.due=time.monotonic()+9
        cards[3].revision=2
        self.assertFalse(g['permit'](cards[3])[0])
        g['update_rows']()
        with patch("tkinter.messagebox.askokcancel",return_value=True),patch("direct.quit_instance") as quit:
            g['confirm_scope']([(cards[0],100,None)],True)
            self.assertFalse(g['permit'](cards[1])[1])
            g['edit_profile']()
            self.spin(60)
            self.assertTrue(g['strip'].winfo_ismapped())
            g["undo_close"]()
            self.assertEqual(list(plan.waiting),['3','4'])
            self.assertTrue(plan.due>time.monotonic())
            quit.assert_not_called()

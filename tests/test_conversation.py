import json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from threading import Event
from unittest.mock import patch
import conversation as cv

def msg(kind,body,**kw):
    return json.dumps(dict(type="event_msg",payload=dict(type=kind,message=body,**kw)))

class Preview(unittest.TestCase):
    def test_mixed(self):
        rows=[msg("user_message","Q"),msg("agent_message","skip",phase="commentary"),
              msg("agent_message","old",id="1"),'bad',
              msg("item_completed","",item=dict(id="1",type="AgentMessage",phase="final_answer",
                  content=[dict(type="Text",text="answer")])),
              msg("item_completed","",item=dict(type="UserMessage",content=[dict(type="text",text="Q")])),
              msg("user_message","Q",turn_id="another")]
        turns,warnings=cv.parse_turns(rows,Event())
        self.assertEqual(len(turns),3)
        self.assertTrue(warnings)
        self.assertIn("answer",turns[0])
        self.assertNotIn("skip",turns[0])
        self.assertNotIn("old",turns[0])

    def test_long_sections_are_lossless(self):
        preview=cv.Preview("sample","thread",["first"]+["答复"*50000]*5,1,0,set())
        pages=list(preview.sections())
        self.assertEqual(pages[0][0],1)
        chunks=[preview.section(end,offset,size) for end,_,_,offset,size in pages[1:]]
        self.assertLessEqual(max(map(len,chunks)),24000)
        self.assertEqual("".join(chunks),preview.page(6))

    def test_index(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(cv.Path,"home",return_value=Path(temp)),patch.object(cv,"read_cards",return_value=[]):
            home=Path(temp)/".codex"
            (home/"sessions").mkdir(parents=True)
            ident=str(uuid.uuid4())
            path=home/"sessions"/(ident+".jsonl")
            path.write_text(msg("user_message","q"))
            (home/"state_9.sqlite").write_bytes(b"incompatible format")
            db=sqlite3.connect(home/"state_5.sqlite")
            db.execute("CREATE TABLE threads(id TEXT,rollout_path TEXT)")
            db.execute("INSERT INTO threads VALUES (?,?)",(ident,str(path)))
            db.commit()
            db.close()
            result=cv.preview(ident,Event())
            self.assertEqual(result.skipped,1)
            self.assertIn("q",result.page(1))

    def test_scoped_ids_and_progress_twins(self):
        def item(tid,mid,body,phase):
            return msg("item_completed","",turn_id=tid,item=dict(type="AgentMessage",
                id=mid,phase=phase,content=[dict(type="Text",text=body)]))
        rows=[]
        for tid in ("a","b"):
            rows.extend([msg("user_message","repeat",turn_id=tid,id="q"),
                         msg("agent_message","hidden",turn_id=tid,id="p"),
                         item(tid,"p","hidden","commentary"),
                         item(tid,"x","also hidden","commentary"),
                         msg("agent_message","also hidden",turn_id=tid),
                         item(tid,"a","done","final_answer")])
        turns,_=cv.parse_turns(rows,Event())
        self.assertEqual(len(turns),2)
        for turn in turns:
            self.assertNotIn("hidden",turn)
            self.assertIn("repeat",turn)
            self.assertIn("done",turn)


from app_fixture import AppTest
from concurrent.futures import Future
import tkinter as tk

class PreviewWindow(AppTest):
    def test_late_reply_after_address_change(self):
        def children(widget):
            for child in widget.winfo_children():
                yield child
                yield from children(child)
        self.g["view_link"]()
        widgets=list(children(self.g["sheet"]))
        address=next(w for w in widgets if isinstance(w,tk.Entry))
        output=next(w for w in widgets if isinstance(w,tk.Text))
        read=next(w for w in widgets if isinstance(w,tk.Button) and w["text"]=="读取")
        first,second=Future(),Future()
        first.set_running_or_notify_cancel()
        def result(name):
            return cv.Preview(name,name,[name],1,0,set())
        with patch.object(self.g["preview_pool"],"submit",side_effect=[first,second]) as submit:
            address.insert(0,"first")
            read.invoke()
            address.delete(0,"end")
            address.insert(0,"second")
            self.assertTrue(submit.call_args.args[-1].is_set())
            read.invoke()
            second.set_result(result("second"))
            self.spin()
            first.set_result(result("first"))
            self.spin()
            self.assertIn("second",output.get("1.0","end"))
            self.assertNotIn("first",output.get("1.0","end"))
            output.tag_add("sel","1.0","end")
            address.insert("end","x")
            self.assertFalse(output.tag_ranges("sel"))
            self.assertEqual(output.get("1.0","end-1c"),"")

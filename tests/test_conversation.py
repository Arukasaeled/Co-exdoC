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

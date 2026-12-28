"""Read a local thread by explicit ID. Only show human-facing text events."""
from contextlib import closing
from pathlib import Path
from dataclasses import dataclass
from urllib.parse import urlsplit
import json
import sqlite3
import uuid

from direct import Problem, read_cards


def thread_id(value):
    try:
        link = urlsplit(value.strip())
        if link.scheme:
            if link.scheme != "codex" or link.netloc != "threads":
                raise ValueError
            value = link.path.strip("/")
        return str(uuid.UUID(value.strip()))
    except ValueError:
        raise Problem("请粘贴 codex://threads/… 深度链接或本地会话 ID。") from None


@dataclass
class Preview:
    source: str
    ident: str
    turns: list
    checked: int
    skipped: int
    warnings: set

    def page(self,end,count=5):
        start=max(0,end-count)
        return "\n\n".join(f"—— 第 {n+1} 轮 ——\n{self.turns[n]}" for n in range(start,end))


def locate(value,cancel):
    ident=thread_id(value)
    homes=[("原版 Codex",Path.home()/".codex")]
    homes.extend((c.name,c.root/"codex-home") for c in read_cards())
    checked=skipped=0
    for name,home in homes:
        if cancel.is_set():
            return
        checked+=1
        for index in sorted(home.glob("state_*.sqlite"),reverse=True):
            try:
                with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True,timeout=.5)) as db:
                    row=db.execute("SELECT rollout_path FROM threads WHERE id=?",(ident,)).fetchone()
                if not row or not isinstance(row[0],str):
                    continue
                path=Path(row[0].removeprefix("\\\\?\\")).resolve()
                if (path.name.endswith(ident+".jsonl") and path.is_file() and
                        any(path.is_relative_to((home/sub).resolve()) for sub in ("sessions","archived_sessions"))):
                    return name,path,checked,skipped
            except (sqlite3.Error,OSError,ValueError):
                skipped+=1
    raise Problem(f"检查了 {checked} 个来源，跳过 {skipped} 个异常索引。未找到本地会话。")


def parse_turns(lines,cancel):
    events=[]
    positions={}
    warnings=set()
    turn=None
    for line in lines:
        if cancel.is_set():
            return [],warnings
        try:
            event=json.loads(line)
            if event.get("type")!="event_msg":
                continue
            data=event["payload"]
            kind=data["type"]
            if kind=="task_started":
                turn=data.get("turn_id")
            if kind not in ("user_message","agent_message","item_completed"):
                continue
            structured=kind=="item_completed"
            item=data["item"] if structured else data
            role=item.get("type")
            if role not in ("user_message","agent_message","UserMessage","AgentMessage"):
                continue
            user=role in ("UserMessage","user_message")
            phase=item.get("phase") or data.get("phase")
            if not user and phase not in ("final_answer",None):
                continue
            body=("\n".join(part["text"] for part in item.get("content",[])
                    if part.get("type") in ("Text","text") and part.get("text"))
                  if structured else data.get("message"))
            if not isinstance(body,str) or not body.strip():
                continue
            tid=data.get("turn_id") or item.get("turn_id") or turn
            mid=item.get("id") or data.get("item_id") or data.get("message_id") or data.get("id")
            key=(user,str(mid)) if mid else None
            ix=positions.get(key)
            if not key:
                warnings.add("缺少部分消息 ID，可能有重复")
            if ix is None and events:
                prior=events[-1]
                if (prior[0]==user and structured!=prior[2] and (not prior[5] or not key)
                        and ((tid and tid==prior[3]) or (not tid and not prior[3] and prior[1]==body))):
                    ix=len(events)-1
            message=(user,body,structured,tid,phase,key)
            if ix is None:
                ix=len(events)
                events.append(message)
            elif structured and not events[ix][2]:
                events[ix]=message
            if key:
                positions[key]=ix
        except (AttributeError,TypeError,KeyError,ValueError):
            warnings.add("已跳过损坏的记录")
    turns=[]
    for user,body,structured,tid,phase,_ in events:
        if user or not turns:
            turns.append([])
        role="用户" if user else "Codex" if phase else "Codex · 未标注阶段"
        if not structured:
            role+=" · 旧格式"
        turns[-1].append(f"【{role}】\n{body}")
    return ["\n\n".join(t) for t in turns],warnings


def preview(value,cancel):
    found=locate(value,cancel)
    if not found:
        return
    name,path,checked,skipped=found
    with path.open("rb") as stream:
        turns,warnings=parse_turns(stream,cancel)
    if cancel.is_set():
        return
    if not turns:
        raise Problem("没有可预览的文字消息。"+"；".join(warnings))
    return Preview(name,thread_id(value),turns,checked,skipped,warnings)

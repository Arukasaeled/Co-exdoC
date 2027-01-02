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

    def sections(self,size=24000):
        # Store offsets only. A single long answer can span several pages.
        for end in range((len(self.turns)-1)%5+1,len(self.turns)+1,5):
            length=sum(len(part) for part in self.fragments(end))
            parts=(length+size-1)//size
            for i in range(parts):
                yield end,i+1,parts,i*size,size

    def fragments(self,end,count=5):
        start=max(0,end-count)
        for n in range(start,end):
            yield ("\n\n" if n!=start else "")+f"—— 第 {n+1} 轮 ——\n"
            yield self.turns[n]

    def section(self,end,offset,size):
        result=[]
        for part in self.fragments(end):
            if offset<len(part):
                chunk=part[offset:offset+size]
                result.append(chunk)
                size-=len(chunk)
                if not size:
                    break
            offset=max(0,offset-len(part))
        return "".join(result)

    def page(self,end,count=5):
        return "".join(self.fragments(end,count))


def locate(value,cancel):
    ident=thread_id(value)
    homes=[("原版 Codex",Path.home()/".codex")]
    homes.extend((c.display_name,c.root/"codex-home") for profile in read_cards() for c in profile.targets())
    checked=skipped=0
    for name,home in homes:
        if cancel.is_set():
            return
        checked+=1
        for index in sorted(home.glob("state_*.sqlite"),reverse=True):
            if cancel.is_set():
                return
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
    paired=set()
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
            elif kind in ("task_complete","turn_aborted"):
                turn=None
            if kind not in ("user_message","agent_message","item_completed"):
                continue
            structured=kind=="item_completed"
            item=data["item"] if structured else data
            role=item.get("type")
            if role not in ("user_message","agent_message","UserMessage","AgentMessage"):
                continue
            user=role in ("UserMessage","user_message")
            phase=item.get("phase") or data.get("phase")
            body=("\n".join(part["text"] for part in item.get("content",[])
                    if part.get("type") in ("Text","text") and part.get("text"))
                  if structured else data.get("message"))
            if not isinstance(body,str) or not body.strip():
                continue
            tid=data.get("turn_id") or item.get("turn_id") or turn
            mid=item.get("id") or data.get("item_id") or data.get("message_id") or data.get("id")
            key=(str(tid or ''),user,str(mid)) if mid else None
            ix=positions.get(key)
            if not key:
                warnings.add("缺少部分消息 ID，可能有重复")
            if ix is None and events:
                prior=events[-1]
                same_id=key and prior[5] and key[2]==prior[5][2]
                compatible_turn=not tid or not prior[3] or tid==prior[3]
                adjacent=(not key or not prior[5]) and prior[1]==body and (tid==prior[3] or (not user and compatible_turn))
                if (len(events)-1 not in paired and prior[0]==user and structured!=prior[2]
                        and ((same_id and compatible_turn) or adjacent)):
                    ix=len(events)-1
            message=(user,body,structured,tid,phase,key)
            if ix is None:
                ix=len(events)
                events.append(message)
            else:
                # Keep phase information until both representations have been seen.
                prior=events[ix]
                if structured!=prior[2]:
                    paired.add(ix)
                if (structured and not prior[2]) or (structured==prior[2] and phase and not prior[4]):
                    events[ix]=(user,body,structured,tid or prior[3],phase or prior[4],key or prior[5])
                elif phase and not prior[4]:
                    events[ix]=(*prior[:4],phase,prior[5])
            if key:
                positions[key]=ix
        except (AttributeError,TypeError,KeyError,ValueError):
            warnings.add("已跳过损坏的记录")
    turns=[]
    last_turn=None
    for user,body,structured,tid,phase,_ in events:
        if not user and phase not in ("final_answer",None):
            continue
        if user or not turns or (tid and last_turn and tid!=last_turn):
            turns.append([])
        last_turn=tid or (None if user else last_turn)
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

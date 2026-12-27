"""Read a local thread by explicit ID. Only show human-facing text events."""
from contextlib import closing
from pathlib import Path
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


def locate(value):
    ident = thread_id(value)
    homes = [("原版 Codex", Path.home()/".codex")]
    homes.extend((c.name, c.root/"codex-home") for c in read_cards())
    for name, home in homes:
        for index in home.glob("state_*.sqlite"):
            with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
                row = db.execute("SELECT rollout_path FROM threads WHERE id=?", (ident,)).fetchone()
            if not row or not row[0]:
                continue
            path = Path(row[0].removeprefix("\\\\?\\")).resolve()
            if not (path.name.endswith(ident+".jsonl") and
                    any(path.is_relative_to((home/folder).resolve()) for folder in ("sessions","archived_sessions"))):
                continue
            if path.is_file():
                return name, path
    raise Problem("在主窗口和本地实例中都未找到这条会话，云端或其他电脑的会话无法读取。")


def preview(value):
    name, path = locate(value)
    messages = []
    legacy = []
    with path.open(encoding="utf-8") as fp:
        for line in fp:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") != "event_msg":
                continue
            payload = event["payload"]
            kind = payload["type"]
            if kind in ("user_message","agent_message") and payload.get("message"):
                legacy.append(("用户" if kind == "user_message" else "Codex",payload["message"]))
            if kind != "item_completed":
                continue
            item = payload.get("item",{})
            if item.get("type") == "UserMessage":
                who = "用户"
            elif item.get("type") == "AgentMessage" and item.get("phase") in ("final_answer",None):
                who = "Codex"
            else:
                continue
            text = "\n".join(part["text"] for part in item.get("content",[])
                             if part.get("type") in ("Text","text") and part.get("text"))
            if text:
                messages.append((who,text))
    if not (messages or legacy):
        raise Problem("该会话还没有可预览的文字消息。")
    return name, "\n\n".join("【"+who+"】\n"+text for who,text in (messages or legacy))

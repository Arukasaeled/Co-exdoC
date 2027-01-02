"""Independent Windows Codex profiles with optional CC Switch import."""
import uuid
import ctypes
import ipaddress
import json
import os
import re
import sqlite3
import subprocess
import time
import tomllib
from contextlib import closing, contextmanager, ExitStack
import msvcrt
from dataclasses import dataclass, replace
from functools import lru_cache, cached_property
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from http.client import HTTPException

import psutil
import win32crypt
import pywintypes

RECIPE = json.loads(Path(__file__).with_name("codex.recipe.json").read_bytes())
# An MSIX parent can redirect LocalAppData writes to another drive. Keep
# atomic file replacements and all Codex processes on the same physical path.
ROOT = Path.home() / ".codex-direct" / "profiles"
STORE = ROOT.parent / "profiles.sqlite"
CC = Path.home() / ".cc-switch"
DB = CC / "cc-switch.db"
PREFIX = "CODEX_DIRECT_"
TOP_SETTINGS = ("web_search", "model_reasoning_effort", "model_context_window",
                "model_auto_compact_token_limit", "model_verbosity")
TRANSPORT = ("request_max_retries", "stream_max_retries", "stream_idle_timeout_ms")


class Problem(Exception):
    pass


@dataclass
class Card:
    id: str
    name: str
    model: str = ""
    host: str = ""
    count: int = 0
    error: str = ""
    revision: int = 0

    model_ids: tuple = ()
    # Only aliases and opaque IDs belong on cards. Secrets stay in the
    # encrypted profile and the environment of the selected child process.
    key_names: tuple = ()
    key_id: str = ""
    key_revisions: tuple = ()

    @property
    def key_name(self):
        return dict(self.key_names)[self.key_id] if self.key_id else "主 Key"

    @property
    def display_name(self):
        return f"{self.name} · {self.key_name}" if self.key_names else self.name

    def for_key(self,key_id):
        if key_id and key_id not in dict(self.key_names):
            raise Problem("该 Key 已移除，请刷新后重新选择。")
        return self if key_id==self.key_id else replace(self,key_id=key_id)

    def targets(self):
        yield self.for_key("")
        for key_id,_ in self.key_names:
            yield self.for_key(key_id)

    @cached_property
    def run_id(self):
        # Preserve primary launch records and the original directory verbatim.
        return self.id if not self.key_id else self.id+"::key:"+self.key_id

    def needs_restart(self,revision):
        return not dict(self.key_revisions).get(self.key_id,self.revision)<=revision<=self.revision

    @cached_property
    def root(self):
        namespace="co-exdoc:key:" if self.key_id else "cc-switch:codex:"
        return ROOT / uuid.uuid5(uuid.NAMESPACE_URL, namespace+self.run_id).hex[:16]


def app_path():
    cmd = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); (Get-AppxPackage -Name OpenAI.Codex).InstallLocation"
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                         creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=20)
    folder = out.stdout.decode("utf-8-sig").strip()
    entry = RECIPE["discovery"][0]
    exe = Path(folder) / entry["exe"]
    if not folder or not exe.is_file() or not folder.endswith("__" + entry["packageFamily"].split("_")[-1]):
        raise Problem("找不到官方 Windows 商店版 Codex。")
    return exe


def check_url(value):
    try:
        url = urlsplit(value)
        host = url.hostname
        if (url.scheme != "https" or not host or url.username is not None or url.port == 0
                or url.query or url.fragment or "\\" in value or re.search(r"\s", value)
                or host.rstrip(".").endswith(("localhost", ".local"))):
            raise Problem("请填写外部 HTTPS 接口地址，不能带凭据、查询参数或片段。")
    except ValueError:
        raise Problem("无法解析接口地址或端口。") from None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or re.fullmatch(r"[\d.]+", host) or "%" in host:
            raise Problem("请使用外部 HTTPS 域名。")
    else:
        if not address.is_global:
            raise Problem("不能使用本地地址。")
    return host


def check_connection(url, key, headers):
    host = check_url(url)
    if not key or key == "PROXY_MANAGED" or re.search(r"[\s\x00]",key):
        raise Problem("请填写有效的独立 API Key。")
    for k, v in headers.items():
        if (not re.fullmatch(r"[-a-zA-Z0-9_]+", k) or k.lower() in
                ("authorization","host","proxy-authorization","content-length","transfer-encoding","connection")
                or not v or re.search(r"[\r\n\x00]", v)):
            raise Problem("额外请求头格式不正确，不能覆盖主机、鉴权或传输字段。")
    return host


def connection_fields(data, old):
    url=data["url"].rstrip("/")
    if url.endswith(("/models","/responses")):
        url=url.rsplit("/",1)[0]
    changed=url!=old.get("url","").rstrip("/")
    if changed and not data["key"]:
        raise Problem("请为这个接口填写 API Key，更换地址后不沿用旧凭据。")
    key=data["key"] or old.get("key","")
    headers={} if changed else old.get("headers",{})
    if data["header"]:
        headers=json.loads(data["header"])
        if not isinstance(headers,dict) or not all(isinstance(v,str) for v in headers.values()):
            raise Problem("请求头应为 JSON 对象，每个值需为字符串。")
    check_connection(url,key,headers)
    return url,key,headers


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        # Provider requests can carry secret custom headers as well as a bearer token.
        return None


def model_id_ok(value):
    return (isinstance(value,str) and 0<len(value)<=256 and
            not re.search(r"[\s,，\x00-\x1f\x7f]",value) and not value.startswith("ccs-"))


def fetch_models(url, key, headers):
    """Read only the chosen provider's model list. Never probe a second host."""
    check_connection(url,key,headers)
    opener=build_opener(NoRedirect())
    base=url.rstrip("/")
    candidates=[base] if urlsplit(base).path else [base,base+"/v1"]
    for prefix in candidates:
        try:
            req=Request(prefix+"/models",headers={"Accept":"application/json",**headers,
                        "Authorization":"Bearer "+key},method="GET")
            with opener.open(req,timeout=10) as response:
                body=response.read(4*1024*1024+1)
            if len(body)>4*1024*1024:
                raise Problem("模型列表响应超过 4 MB。请检查接口地址。")
            result=json.loads(body)
        except HTTPError as exc:
            exc.close()
            if exc.code in (404,405) and prefix!=candidates[-1]:
                continue
            if exc.code in (401,403):
                raise Problem("鉴权失败，请检查 API Key、请求头和模型列表权限。") from None
            if 300<=exc.code<400:
                raise Problem("接口要求重定向，未跟随。请填写最终 HTTPS 地址。") from None
            raise Problem(f"获取模型失败（HTTP {exc.code}），请检查 Base URL 或手动添加模型。") from None
        except (URLError,HTTPException,OSError):
            raise Problem("无法连接供应商，请检查网络、HTTPS 证书或接口地址。") from None
        except (ValueError,UnicodeError):
            if prefix!=candidates[-1]:
                continue
            raise Problem("接口没有返回有效的 JSON 模型列表。") from None
        entries=result.get("data",result.get("models")) if isinstance(result,dict) else result
        if not isinstance(entries,list):
            raise Problem("无法识别模型列表，请检查 Base URL 或手动添加模型。")
        ids=[r.get("id") if isinstance(r,dict) else r for r in entries]
        names=list(dict.fromkeys(m for m in ids if model_id_ok(m)))
        if not names:
            raise Problem("供应商没有返回可用的模型 ID。")
        return prefix,names


PROFILE_VERSION=2
EFFORTS=("none","minimal","low","medium","high","xhigh","max","ultra","persistent")
MODEL_FIELDS={"model","contextWindow","displayName","inputModalities","fast",
              "allowedEfforts","reasoningLevels","defaultEffort"}


def validate_model(row):
    if not isinstance(row,dict) or not model_id_ok(row.get("model")):
        raise Problem("模型 ID 无效，不能含空格、逗号或使用 ccs- 聚合前缀。")
    if "displayName" in row and not isinstance(row["displayName"],str):
        raise Problem("模型显示名必须是文字。")
    if "fast" in row and type(row["fast"]) is not bool:
        raise Problem("模型 Fast 设置必须是布尔值。")
    if "inputModalities" in row and row["inputModalities"] not in (
            ["text"],["text","image"],["text","audio"],["text","image","audio"]):
        raise Problem("不支持该模型输入类型组合。")
    for key in ("allowedEfforts","reasoningLevels"):
        if key in row and (not isinstance(row[key],list) or any(v not in EFFORTS for v in row[key])):
            raise Problem("模型推理档位无效。")
    if "defaultEffort" in row:
        effort=row["defaultEffort"]
        if effort not in EFFORTS or ("allowedEfforts" in row and effort not in row["allowedEfforts"]):
            raise Problem("默认推理强度不在允许的档位内。")
    check_integer(row,"contextWindow",1,2147483647)


def check_integer(group,key,low,high):
    if key in group and (type(group[key]) is not int or not low<=group[key]<=high):
        raise Problem(f"{key} 应为 {low} 至 {high} 的整数。")


def window_limit(models,shared,base):
    limits=[]
    for row in models:
        slug=row["model"]
        value=row.get("contextWindow") or shared or base.get(slug,{}).get("context_window")
        if value:
            limits.append((value,slug))
    return min(limits) if limits else (None,None)


def check_compact(models,cfg,base):
    limit,slug=window_limit(models,cfg.get("model_context_window"),base)
    if limit and cfg.get("model_auto_compact_token_limit",0)>=limit:
        raise Problem(f"自动压缩阈值应小于 {slug} 的上下文窗口（{limit:,}）。")


def key_value(data,key_id):
    if not key_id:
        return data["key"]
    for item in data.get("keys",[]):
        if item["id"]==key_id:
            return item["key"]
    raise Problem("该 Key 已移除，请刷新后重新选择。")


def change_key(card,key_id,name,secret,*,remove=False):
    """Modify one key without giving the management sheet any saved secrets."""
    data,revision=profile(card.id)
    if revision!=card.revision:
        raise Problem("实例已在其他窗口更新，请返回工作台刷新。")
    if key_id is None:
        key_id=uuid.uuid4().hex
        data.setdefault("keys",[]).append(dict(id=key_id,name=name,key=secret))
    elif not key_id:
        if remove:
            raise Problem("主 Key 关联原有会话，只能更换密钥。")
        data["key"]=secret or data["key"]
    else:
        item=next((k for k in data.get("keys",[]) if k["id"]==key_id),None)
        if not item:
            raise Problem("该 Key 已移除，请刷新后重新选择。")
        if remove:
            data["keys"].remove(item)
            key_id=card.key_id if card.key_id!=key_id else ""
        else:
            item.update(name=name,key=secret or item["key"])
    save_profile(data,card.id,revision)
    return key_id


def validate_keys(data):
    keys=data.get("keys",[])
    if not isinstance(keys,list):
        raise Problem("附加 Key 列表格式错误。")
    names,ids,values={"主 key"},set(),{data["key"]}
    for item in keys:
        if not isinstance(item,dict) or not all(isinstance(item.get(k),str) for k in ("id","name","key")):
            raise Problem("附加 Key 缺少标识、别名或密钥。")
        ident,name,value=item["id"],item["name"],item["key"]
        if not re.fullmatch("[0-9a-f]{32}",ident) or ident in ids:
            raise Problem("附加 Key 标识无效或重复。")
        if not 1<=len(name)<=24 or name!=name.strip() or not name.isprintable() or name.casefold() in names:
            raise Problem("请填写 1 至 24 个字符的 Key 别名，不能重名。")
        check_connection(data["url"],value,{})
        if value in values:
            raise Problem("该实例已保存相同的 API Key。")
        ids.add(ident)
        names.add(name.casefold())
        values.add(value)
    if names.intersection(v.casefold() for v in values):
        raise Problem("请勿使用密钥作为别名。")
    revisions=data.get("key_revisions",{})
    if not isinstance(revisions,dict) or any(type(v) is not int or v<1 for v in revisions.values()):
        raise Problem("Key 版本记录无效。")


def validate(data):
    if not isinstance(data,dict) or any(not isinstance(data.get(k),str) for k in ("name","url","key","model")):
        raise Problem("实例缺少必要的文字字段。")
    check_integer(data,"version",1,PROFILE_VERSION)
    if (not isinstance(data.get("headers"),dict) or not all(isinstance(k,str) and isinstance(v,str)
            for k,v in data["headers"].items()) or type(data.get("websockets",False)) is not bool):
        raise Problem("请求头或传输设置格式错误。")
    host=check_connection(data["url"],data["key"],data["headers"])
    validate_keys(data)
    if not data["name"].strip() or len(data["name"])>60:
        raise Problem("请输入 1 至 60 个字符的实例名。")
    cfg=data.get("settings",{})
    conn=data.get("transport",{})
    if not isinstance(cfg,dict) or not isinstance(conn,dict) or not isinstance(data.get("models"),list):
        raise Problem("实例选项、传输设置或模型列表格式错误。")
    for key,choices in (("web_search",("disabled","cached","live")),("model_verbosity",("low","medium","high")),
                        ("model_reasoning_effort",EFFORTS)):
        if key in cfg and cfg[key] not in choices:
            raise Problem(f"无法识别 {key}。")
    for key in ("model_context_window","model_auto_compact_token_limit"):
        check_integer(cfg,key,1,2147483647)
    for key in TRANSPORT[:2]:
        check_integer(conn,key,0,100)
    check_integer(conn,"stream_idle_timeout_ms",1,86400000)
    ids=set()
    for row in data["models"]:
        validate_model(row)
        if row["model"] in ids:
            raise Problem("模型列表中有重复 ID。")
        ids.add(row["model"])
    if data["model"] not in ids:
        raise Problem("模型列表中缺少默认模型。")
    check_compact(data["models"],cfg,{})
    return host


def extensions(data):
    return (set(data)-{"version","name","key","keys","key_revisions","url","headers","model","models","settings","transport","websockets"}
            or set(data.get("settings",{}))-set(TOP_SETTINGS)
            or set(data.get("transport",{}))-set(TRANSPORT)
            or any(set(row)-MODEL_FIELDS for row in data["models"]))


def connect():
    STORE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(STORE)
    db.execute("""CREATE TABLE IF NOT EXISTS profiles
                  (id TEXT PRIMARY KEY, data BLOB NOT NULL, revision INTEGER NOT NULL)""")
    db.execute("CREATE TABLE IF NOT EXISTS archived (id TEXT PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS launches
        (id TEXT PRIMARY KEY, pid INTEGER, started REAL, revision INTEGER, model BLOB)""")
    return db


def encode(data):
    validate(data)
    # Old clients must not carry extra credentials to an edited endpoint.
    version=PROFILE_VERSION if data.get("keys") else 1
    return win32crypt.CryptProtectData(json.dumps(dict(data,version=version)).encode(), "Co-exdoC", None,None,None,1)


def decode(blob):
    try:
        data=json.loads(win32crypt.CryptUnprotectData(blob,None,None,None,1)[1])
    except (pywintypes.error, ValueError, TypeError):
        raise Problem("该配置无法解密，请确认使用保存配置的 Windows 账户。") from None
    validate(data)
    data.setdefault("version",1)
    data.setdefault("settings",{})
    data.setdefault("transport",{})
    data.setdefault("websockets",False)
    return data


def profile(ident):
    with closing(connect()) as db:
        row = db.execute("SELECT data, revision FROM profiles WHERE id=? AND id NOT IN (SELECT id FROM archived)", (ident,)).fetchone()
    if not row:
        raise Problem("找不到该实例，请刷新。")
    return decode(row[0]), row[1]


def stored_names(db):
    names={}
    for ident,blob in db.execute("SELECT id,data FROM profiles"):
        try:
            names[decode(blob)["name"].strip().casefold()]=ident
        except Problem:
            continue
    return names


def updated_keys(data,old,revision):
    """A sibling key change must not make a running window look outdated."""
    def shared(record):
        return {k:v for k,v in record.items() if k not in ("version","key","keys","key_revisions")}
    def values(record):
        return {"":record["key"],**{k["id"]:k["key"] for k in record.get("keys",[])}}
    before,after=values(old),values(data)
    if data["url"].rstrip("/")!=old["url"].rstrip("/") and set(before.values()) & set(after.values()):
        raise Problem("更改接口后不能沿用原密钥。请先移除附加 Key，或复制为新实例并填写新密钥。")
    if shared(data)==shared(old):
        same={k:old.get("key_revisions",{}).get(k,revision) for k,v in after.items() if before.get(k)==v}
        if same:
            data["key_revisions"]=same
    return before.keys()-after.keys()


def save_profile(data, ident=None, revision=0):
    data=data.copy()
    data.pop("key_revisions",None)
    with ExitStack() as locks,closing(connect()) as db, db:
        if ident is not None:
            old,rev=profile(ident)
            if rev!=revision:
                raise Problem("配置已在其他窗口更新，请刷新后重新编辑。")
            validate(data)
            removed=updated_keys(data,old,revision)
            if removed:
                roots=[Card(ident,"",key_id=k).root for k in sorted(removed)]
                for root in roots:
                    locks.enter_context(launch_lock(root))
                if set(roots).intersection(running()):
                    raise Problem("请先完全退出该 Key 对应的窗口再移除。")
        blob=encode(data)
        db.execute("BEGIN IMMEDIATE")
        owner=stored_names(db).get(data["name"].strip().casefold())
        if owner is not None and owner!=ident:
            raise Problem("该实例名已使用（含归档），请输入其他名称。")
        if ident is None:
            ident = "local-" + uuid.uuid4().hex
            db.execute("INSERT INTO profiles VALUES(?,?,1)", (ident,blob))
        elif not db.execute("UPDATE profiles SET data=?,revision=revision+1 WHERE id=? AND revision=? AND id NOT IN (SELECT id FROM archived)",
                            (blob,ident,revision)).rowcount:
            raise Problem("配置已在其他窗口更新，请刷新后重新编辑。")
    return ident


@dataclass
class ImportItem:
    ident: str
    name: str
    reason: str
    blob: bytes = b""


def preview_import():
    # Adapted from Codex Deck. Existing local edits always take precedence.
    sql = """SELECT id, name, settings_config, meta FROM providers
             WHERE app_type='codex' AND COALESCE(category,'') != 'official'
             ORDER BY COALESCE(sort_index,999999),name"""
    try:
        with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)) as source:
            rows = source.execute(sql).fetchall()
    except sqlite3.Error:
        raise Problem("无法读取 CC Switch 数据库。可以直接新建本地实例。") from None
    with closing(connect()) as db:
        names=stored_names(db)
        existing={row[0] for row in db.execute("SELECT id FROM profiles")}
    items=[]
    for ident,name,raw,meta in rows:
        reason=""
        blob=b""
        try:
            if not isinstance(ident,str) or not ident:
                raise Problem("缺少实例 ID")
            if ident in existing:
                raise Problem("已存在")
            data=json.loads(raw)
            cfg=tomllib.loads(data["config"])
            p=cfg["model_providers"][cfg["model_provider"]]
            if (p.get("wire_api")!="responses" or
                    json.loads(meta or "{}").get("apiFormat") not in (None,"openai_responses")
                    or any(k in p for k in ("auth","aws","query_params","env_key","env_http_headers"))):
                raise Problem("需要特殊鉴权或协议转换。")
            record=dict(name=name,url=p["base_url"],model=cfg["model"],
                        key=data["auth"]["OPENAI_API_KEY"],headers=p.get("http_headers",{}),
                        websockets=p.get("supports_websockets",False),models=data["modelCatalog"]["models"],
                        transport={k:p[k] for k in TRANSPORT if k in p},
                        settings={k:cfg[k] for k in TOP_SETTINGS if k in cfg})
            validate(record)
            if name.strip().casefold() in names:
                raise Problem("实例名已使用")
            blob=encode(record)
            existing.add(ident)
            names[name.strip().casefold()]=ident
        except Problem as exc:
            reason=str(exc)
        except (ValueError,KeyError,TypeError,AttributeError):
            reason="配置格式不兼容"
        items.append(ImportItem(ident,name or "未命名",reason,blob))
    return items


def import_cc(items):
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        names=stored_names(db)
        for item in items:
            if item.reason:
                continue
            if db.execute("SELECT 1 FROM profiles WHERE id=?",(item.ident,)).fetchone():
                raise Problem("预览后实例已被导入，请重新预览。此次未写入。")
            key=item.name.strip().casefold()
            if key in names:
                raise Problem("预览后出现同名实例，请重新预览。此次未写入。")
            db.execute("INSERT INTO profiles VALUES(?,?,1)",(item.ident,item.blob))
            names[key]=item.ident
    return sum(not item.reason for item in items)


def archive(card,restore=False):
    with ExitStack() as locks,closing(connect()) as db,db:
        if not restore:
            roots=[c.root for c in card.targets()]
            for root in roots:
                locks.enter_context(launch_lock(root))
            if set(roots).intersection(running()):
                raise Problem("请先完全退出该实例的所有 Key 窗口再归档。")
        db.execute("BEGIN IMMEDIATE")
        if restore:
            db.execute("DELETE FROM archived WHERE id=?",(card.id,))
        else:
            if not db.execute("SELECT 1 FROM profiles WHERE id=? AND revision=?",(card.id,card.revision)).fetchone():
                raise Problem("配置已变更，请刷新后再归档。")
            db.execute("INSERT OR IGNORE INTO archived VALUES(?)",(card.id,))


def card_for(ident, data, revision):
    return Card(ident,data["name"],data["model"],check_url(data["url"]),len(data["models"]),revision=revision,
                model_ids=tuple(m["model"] for m in data["models"]),
                key_names=tuple((k["id"],k["name"]) for k in data.get("keys",[])),
                key_revisions=tuple(data.get("key_revisions",{}).items()))


def read_cards(selected=None,*,archived=False,key_id=""):
    if selected is not None:
        data, rev = profile(selected)
        p = dict(base_url=data["url"], http_headers=data["headers"],supports_websockets=data["websockets"])
        p.update({k:v for k,v in data.get("transport",{}).items() if k in TRANSPORT})
        card=card_for(selected,data,rev).for_key(key_id)
        return card, data["settings"], p, key_value(data,key_id), data["models"]
    cards = []
    with closing(connect()) as db:
        for ident, blob, rev in db.execute("SELECT id,data,revision FROM profiles WHERE (id IN (SELECT id FROM archived))=? ORDER BY rowid",(archived,)):
            try:
                cards.append(card_for(ident,decode(blob),rev))
            except Problem as exc:
                cards.append(Card(ident,"不可用的配置 · "+ident[-8:],error=str(exc),revision=rev))
    return cards


def clean_env():
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("CODEX_", "OPENAI_", "CC_SWITCH_")) and k != "ELECTRON_RUN_AS_NODE"}


@lru_cache(maxsize=2)
def templates(exe):
    cli = exe.parent / "resources" / "codex.exe"
    result = subprocess.run([cli, "debug", "models", "--bundled"], capture_output=True,
                            env=clean_env(), creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
    if result.returncode:
        raise Problem("无法读取当前桌面版的离线模型目录。")
    return {m["slug"]: m for m in json.loads(result.stdout)["models"]}


def effort_levels(row, template):
    native = [level["effort"] for level in template.get("supported_reasoning_levels",[])]
    if "allowedEfforts" in row:
        return list(row["allowedEfforts"])
    levels = list(row.get("reasoningLevels") or native)
    if "persistent" in native and "persistent" not in levels:
        levels.append("persistent")
    return levels


def catalog(exe, models, default_window=None):
    base = templates(exe)
    out = []
    for i, row in enumerate(models):
        slug = row["model"]
        template=base.get(slug)
        if template is None:
            # /models lists identifiers, not model capabilities. Keep the provider ID intact.
            template=dict(slug=slug,description=slug,shell_type="unified_exec",
                          base_instructions="You are a coding assistant.",
                          supported_reasoning_levels=[],default_reasoning_level=None,
                          input_modalities=["text"],support_verbosity=False,
                          supports_reasoning_summaries=False,experimental_supported_tools=[],
                          truncation_policy={"mode":"tokens","limit":10000})
        m = dict(template, display_name=row.get("displayName") or slug, visibility="list",
                 supported_in_api=True, priority=i, upgrade=None, availability_nux=None)
        window = row.get("contextWindow") or default_window
        if window:
            m["context_window"] = m["max_context_window"] = int(window)
        if row.get("inputModalities"):
            m["input_modalities"] = row["inputModalities"]
        if row.get("fast") is False:
            m["additional_speed_tiers"] = []
            m["service_tiers"] = [tier for tier in m.get("service_tiers",[]) if tier["id"]!="priority"]
        if row.get("fast") is True and not m.get("service_tiers"):
            m["additional_speed_tiers"] = ["fast"]
            m["service_tiers"] = [{"id":"priority","name":"Fast","description":"Priority processing"}]
        if "allowedEfforts" in row or row.get("reasoningLevels") or row.get("defaultEffort"):
            levels = {r["effort"]: r for r in m["supported_reasoning_levels"]}
            efforts = effort_levels(row,template)
            if row.get("defaultEffort") and row["defaultEffort"] not in efforts:
                efforts.append(row["defaultEffort"])
            m["supported_reasoning_levels"] = [
                levels.get(k, {"effort": k, "description": k}) for k in efforts]
            if m.get("default_reasoning_level") not in efforts:
                m["default_reasoning_level"] = efforts[0] if efforts else None
        if row.get("defaultEffort") in [r["effort"] for r in m["supported_reasoning_levels"]]:
            m["default_reasoning_level"]=row["defaultEffort"]
        out.append(m)
    return {"models": out}


def config(card, cfg, p, key, folder, filename='models.json'):
    # Allow only model settings. No proxy, command, hook or MCP settings from the main instance.
    secrets = {PREFIX + "KEY": key}
    top = {"model_provider": "direct", "model": card.model,
           "model_catalog_json": str(folder / filename), "cli_auth_credentials_store": "file"}
    for k in TOP_SETTINGS:
        if k in cfg:
            top[k] = cfg[k]
    provider = {"name": card.name, "wire_api": "responses", "base_url": p["base_url"],
                "env_key": PREFIX + "KEY", "requires_openai_auth": False,
                "supports_websockets": p.get("supports_websockets", False)}
    provider.update({k:p[k] for k in TRANSPORT if k in p})
    headers = {}
    for i, (k, v) in enumerate(p.get("http_headers", {}).items()):
        headers[k] = PREFIX + "HEADER_" + str(i)
        secrets[headers[k]] = v
    def table(d):
        return "".join(f"{json.dumps(k)} = {json.dumps(v, ensure_ascii=False)}\n" for k,v in d.items())
    content = table(top) + "\n[model_providers.direct]\n" + table(provider)
    if headers:
        content += "\n[model_providers.direct.env_http_headers]\n" + table(headers)
    content += '\n[shell_environment_policy]\nexclude = ["CODEX_DIRECT_*"]\n'
    return content, secrets


def running():
    found = {}
    for proc in psutil.process_iter(['name']):
        if proc.info["name"] != RECIPE["processMatch"]["exeName"]:
            continue
        try:
            args = proc.cmdline()[1:]
            if any(arg.startswith("--type=") for arg in args):
                continue
            for arg in args:
                if arg.startswith("--user-data-dir="):
                    found[Path(arg.split("=", 1)[1])] = proc.pid
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            raise Problem("无法识别现有窗口，请在相同 Windows 用户权限下运行。")
    return found


@dataclass(frozen=True)
class Runtime:
    pid: int
    started: float
    backend: bool
    revision: int | None = None
    model: str = ""


def remember_launch(card,process):
    blob=win32crypt.CryptProtectData(card.model.encode(),"Co-exdoC",None,None,None,1)
    with closing(connect()) as db,db:
        db.execute("INSERT OR REPLACE INTO launches VALUES(?,?,?,?,?)",
                   (card.run_id,process.pid,process.create_time(),card.revision,blob))


def has_backend(process):
    for child in process.children(recursive=True):
        try:
            if child.name().lower()=="codex.exe" and "app-server" in child.cmdline():
                return True
        except (psutil.NoSuchProcess,psutil.AccessDenied):
            continue
    return False


def observe(cards):
    live=running()
    result={}
    with closing(connect()) as db:
        revisions=dict(db.execute("SELECT id,revision FROM profiles WHERE id NOT IN (SELECT id FROM archived)"))
        for card in (target for profile_card in cards for target in profile_card.targets()):
            pid=live.get(card.root)
            if not pid:
                continue
            try:
                proc=psutil.Process(pid)
                started=proc.create_time()
                ready=has_backend(proc)
            except psutil.NoSuchProcess:
                continue
            row=db.execute("SELECT revision,model FROM launches WHERE id=? AND pid=? AND started=?",
                           (card.run_id,pid,started)).fetchone()
            revision,model=None,""
            if row:
                try:
                    model=win32crypt.CryptUnprotectData(row[1],None,None,None,1)[1].decode()
                    revision=row[0]
                except (pywintypes.error,UnicodeDecodeError):
                    pass
            result[card.root]=Runtime(pid,started,ready,revision,model)
    return result,revisions


def retain_settings(path, generated):
    if not path.exists():
        return generated
    old_text = path.read_text(encoding="utf-8-sig")
    old = tomllib.loads(old_text)
    managed = tomllib.loads(generated)
    if any(k in old for k in ("openai_base_url", "chatgpt_base_url", "profile", "profiles", "sqlite_home")):
        raise Problem("独立配置出现其他服务或数据目录覆盖，请检查 config.toml。")
    providers=old.get("model_providers",{})
    direct=providers.get("direct",{})
    supported=set(managed["model_providers"]["direct"])|set(TRANSPORT)|{"env_http_headers"}
    unknown=set(direct)-supported
    if unknown or any(not str(v).startswith(PREFIX+"HEADER_") for v in direct.get("env_http_headers",{}).values()):
        raise Problem("direct 表含自定义字段 "+", ".join(sorted(unknown) or ["env_http_headers"])+"。已停止，原文件未改动。")
    policy=old.get("shell_environment_policy",{})
    exclusions=list(dict.fromkeys([*policy.get("exclude",[]),PREFIX+"*"]))
    managed["model_providers"]={**providers,**managed["model_providers"]}
    managed["shell_environment_policy"]={**policy,"exclude":exclusions}
    expected={**{k:v for k,v in old.items() if k not in TOP_SETTINGS},**managed}
    if expected==old:
        return old_text
    # Reuse the original policy header and preserve other providers verbatim.
    if "shell_environment_policy" in old:
        generated=generated.split("\n[shell_environment_policy]")[0]+"\n"
    top,sections=[],[]
    section=()
    block=""
    for line in old_text.splitlines(keepends=True):
        block+=line
        try:
            parsed=tomllib.loads(block)
        except tomllib.TOMLDecodeError:
            continue
        if block.lstrip().startswith("["):
            section=()
            while isinstance(parsed,dict) and parsed:
                k,parsed=next(iter(parsed.items()))
                section+=k,
            if section==("shell_environment_policy",):
                sections.append(block.rstrip()+"\nexclude = "+json.dumps(exclusions,ensure_ascii=False)+"\n")
                block=""
                continue
        if not section:
            if not (set(TOP_SETTINGS)|set(managed)).intersection(parsed):
                top.append(block)
        elif section[:2]!=("model_providers","direct") and not (
                section==("shell_environment_policy",) and "exclude" in parsed):
            sections.append(block)
        block=""
    result="".join(top).rstrip()+"\n"+generated+"\n"+"".join(sections)
    try:
        if tomllib.loads(result)==expected:
            return result
    except tomllib.TOMLDecodeError:
        pass
    raise Problem("自定义 TOML 结构与托管字段冲突，已保留原文件，请检查 config.toml。")


@contextmanager
def launch_lock(root):
    if not root.resolve().is_relative_to(ROOT.resolve()):
        raise Problem("实例目录超出管理范围。")
    root.mkdir(parents=True,exist_ok=True)
    with (root/".launch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            raise Problem("另一个管理器正在启动此实例。") from None
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)


def publish(folder,filename,content,models):
    """Only the final TOML replacement makes the immutable catalog live."""
    path=folder/"config.toml"
    content=retain_settings(path,content)
    catalog_path=folder/filename
    if Path(tomllib.loads(content)["model_catalog_json"])!=catalog_path:
        raise Problem("模型目录引用不匹配。")
    tmp=folder/(filename+".toml.new")
    staging=folder/(filename+".new")
    installed=False
    try:
        staging.write_text(json.dumps(models,ensure_ascii=False),encoding="utf-8")
        tmp.write_text(content,encoding="utf-8")
        staging.replace(catalog_path)
        installed=True
        tmp.replace(path)
    except OSError:
        if installed:
            catalog_path.unlink(missing_ok=True)
        raise
    finally:
        staging.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)

def prepare(entry, exe, *, activate=False):
    card, cfg, p, key, models = entry
    root = card.root
    if not activate and root in running():
        raise Problem("该实例已打开。更换配置前请先退出它。")
    launch = RECIPE["launch"]
    env = clean_env()
    for var, value in launch["env"].items():
        resolved = Path(value.rstrip("?").format(profile=root, exeDir=exe.parent))
        if value.endswith("?") and not resolved.is_file():
            continue
        env[var] = str(resolved)
    folder = Path(env["CODEX_HOME"])
    env["CODEX_SQLITE_HOME"] = str(folder)
    # Top-level overrides would mask individual catalog entries when switching models.
    effective=cfg.copy()
    if any(row.get("contextWindow") for row in models):
        effective.pop("model_context_window",None)
    if len(models)>1 and any(row.get("defaultEffort") for row in models):
        effective.pop("model_reasoning_effort",None)
    filename=f"models-r{card.revision}-{uuid.uuid4().hex}.json"
    content, secrets = config(card, effective, p, key, folder,filename)
    env.update(secrets)
    args = [str(exe), *[arg.format(profile=root) for arg in launch["args"]]]
    if activate:
        if root not in running() or tomllib.loads((folder/"config.toml").read_text(encoding="utf-8"))["model_providers"]["direct"] != tomllib.loads(content)["model_providers"]["direct"]:
            raise Problem("供应商已变更或实例已退出，请从托盘彻底退出对应实例并刷新。")
        return args, env
    check_compact(models,cfg,templates(exe))
    model_data = catalog(exe, models, cfg.get("model_context_window"))
    for path in (folder, Path(env["CODEX_ELECTRON_USER_DATA_PATH"])):
        if not path.resolve().is_relative_to(ROOT.resolve()):
            raise Problem("配置目录指向了实例外部。")
        path.mkdir(exist_ok=True, parents=True)
    if (folder / 'auth.json').exists():
        raise Problem("该独立目录已有登录凭据。为避免混用，已停止启动。")
    # Repeated starts with the same revision and identical catalog need no new file.
    existing=folder/"config.toml"
    if existing.exists():
        previous=Path(tomllib.loads(existing.read_text(encoding="utf-8-sig")).get("model_catalog_json",""))
        if (previous.parent==folder and previous.name.startswith(f"models-r{card.revision}-")
                and previous.is_file() and previous.read_text(encoding="utf-8")==json.dumps(model_data,ensure_ascii=False)):
            content,_=config(card,effective,p,key,folder,previous.name)
            if retain_settings(existing,content)==existing.read_text(encoding="utf-8-sig"):
                return args,env
            content,_=config(card,effective,p,key,folder,filename)
    publish(folder,filename,content,model_data)
    return args, env


def launch(entry, exe, *, activate=False):
    # Adapted from AI Multi-Instance's launch_profile.
    card=entry[0]
    with launch_lock(card.root):
        current=read_cards(card.id,key_id=card.key_id)
        if current[0].revision!=card.revision:
            raise Problem("配置版本已变化，未启动旧版本。")
        args,env=prepare(current,exe,activate=activate)
        proc=subprocess.Popen(args,env=env,cwd=card.root,close_fds=True,
                               creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                               stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if not activate:
            remember_launch(card,psutil.Process(proc.pid))
        return proc

def quit_instance(card, pid, started=None):
    """Request a normal quit for this profile only, including when hidden in the tray."""
    import win32gui
    import win32process
    import win32con

    current = running().get(card.root)
    if not current:
        return
    if current != pid:
        raise Problem("实例已重新启动，为避免误关，已跳过。")
    try:
        proc = psutil.Process(pid)
        if started is not None and started!=proc.create_time():
            raise Problem("启动时间已变化，已跳过。")
        windows = []
        def visit(hwnd, _):
            if (win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                    and win32gui.GetClassName(hwnd) == "Chrome_WidgetWin_1"
                    and win32gui.GetWindowText(hwnd)):
                x, y, right, bottom = win32gui.GetWindowRect(hwnd)
                windows.append((win32gui.IsWindowVisible(hwnd), (right-x)*(bottom-y), hwnd))
            return True
        def visible_window():
            windows.clear()
            win32gui.EnumWindows(visit, None)
            visible = [w for w in windows if w[0]]
            return max(visible)[2] if visible else None

        hwnd = visible_window()
        if not hwnd and proc.is_running():
            # Electron must reopen its own hidden window to enable the File menu.
            entry = read_cards(card.id,key_id=card.key_id)
            if not proc.is_running():
                return
            launch(entry, Path(proc.exe()), activate=True)
            deadline = time.monotonic()+6
            while not hwnd and time.monotonic()<deadline and proc.is_running():
                time.sleep(.15)
                hwnd = visible_window()
        if not proc.is_running():
            return
        if not hwnd:
            raise Problem("未找到实例窗口，请先切回窗口再关闭。")
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        # Electron may suspend menu updates when another instance fully covers the window.
        win32gui.SetWindowPos(hwnd,win32con.HWND_TOP,0,0,0,0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
        helper = Path(__file__).with_name("quit-instance.ps1")
        cmd = ["powershell.exe","-NoProfile","-NonInteractive","-File",str(helper),str(pid),str(hwnd)]
        try:
            result = subprocess.run(cmd, creationflags=subprocess.CREATE_NO_WINDOW,
                                    capture_output=True, timeout=18)
        except subprocess.TimeoutExpired:
            if proc.is_running():
                raise Problem("退出请求超时，请查看实例窗口。") from None
            return
        if result.returncode == 3 and proc.is_running():
            raise Problem("退出菜单尚未加载，请等窗口就绪后再关闭。")
        if result.returncode and proc.is_running():
            raise Problem("未能调用退出菜单，请切回窗口检查或按 Ctrl+Q。")
        proc.wait(timeout=7)
    except psutil.NoSuchProcess:
        return
    except psutil.TimeoutExpired:
        raise Problem("实例仍在运行，请切回窗口检查退出提示。") from None


def focus(pid):
    user = ctypes.windll.user32
    focused = None
    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    def visit(hwnd, _):
        nonlocal focused
        owner = ctypes.c_ulong()
        handle = ctypes.c_void_p(hwnd)
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(handle) and user.GetWindowTextLengthW(handle):
            if user.IsIconic(handle):
                user.ShowWindow(handle, 9)
            user.SetForegroundWindow(handle)
            focused = user.GetForegroundWindow()==hwnd
            return False
        return True
    user.EnumWindows(visit, 0)
    return focused

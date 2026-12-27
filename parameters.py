"""Per-model edits and profile defaults. Only write explicit overrides."""
import tkinter as tk
from tkinter import ttk
import re

from controls import Button, px, font
from direct import Problem, effort_levels

AUTO = "自动"
INPUTS = {"跟随模板": None, "仅文本": ["text"], "文本、图片": ["text","image"],
          "文本、音频": ["text","audio"], "文本、图片、音频": ["text","image","audio"]}
FAST = {"跟随模板": None, "显示 Fast 选项": True, "隐藏 Fast 选项": False}
SEARCH = {AUTO:None, "关闭":"disabled", "缓存搜索":"cached", "实时搜索":"live"}
DETAIL = {AUTO:None, "简洁":"low", "标准":"medium", "详细":"high"}
EFFORTS = ("none","minimal","low","medium","high","xhigh","max","ultra","persistent")


def number(value, caption, minimum=1, maximum=2_147_483_647):
    value=value.strip().lower()
    if not value:
        return None
    match=re.fullmatch(r"([0-9]{1,10})([km]?)",value)
    if not match:
        raise Problem(f"{caption}请填整数，或留空使用默认值。")
    result=int(match[1])*{"":1,"k":1000,"m":1000000}[match[2]]
    if not minimum<=result<=maximum:
        raise Problem(f"{caption}范围为 {minimum:,} 至 {maximum:,}。")
    return result


def choice(mapping, value):
    return next((name for name,code in mapping.items() if code==value),next(iter(mapping)))


def put(record,key,value):
    if value is None or value=="":
        record.pop(key,None)
    else:
        record[key]=value


class Parameters:
    def __init__(self, box, panel, label, select_default):
        self.set_default=select_default
        self.book=ttk.Notebook(panel,style="Settings.TNotebook")
        self.book.pack(fill="x",pady=(px(10),0))
        self.pages=[]
        for title in ("连接设置","模型参数","实例选项"):
            frame=tk.Frame(self.book,bg=panel["bg"],padx=px(5),pady=px(7))
            frame.columnconfigure(1,weight=1)
            self.book.add(frame,text=title)
            self.pages.append(frame)
        self.base,model,options=self.pages
        self.defaults={}
        self.ids=[]
        self.current=""
        self.drafts={}
        self.templates={}
        self.values={}
        self.inputs={}
        self.name=tk.StringVar(box)
        self.target=ttk.Combobox(model,textvariable=self.name,state="readonly",font=font(),width=22)
        self.target.grid(row=0,column=1,sticky="ew",padx=(0,px(113)),ipady=px(4))
        label(model,"正在设置",13,bold=True).grid(row=0,column=0,sticky="w")
        self.target.bind("<<ComboboxSelected>>",lambda _:self.switch(self.name.get()))
        self.star=Button(model,"设为默认",lambda:self.set_default(self.current),kind="tint",small=True)
        self.star.grid(row=0,column=1,sticky="e")
        self.current_default=label(model,"✓ 默认模型",13,bold=True)
        def field(parent,idx,key,caption,choices=None):
            label(parent,caption,13,bold=True).grid(row=idx,column=0,sticky="w",padx=(0,px(16)))
            self.values[key]=var=tk.StringVar(box)
            if choices is None:
                widget=ttk.Entry(parent,textvariable=var,width=22,font=font(),style="Settings.TEntry")
            else:
                widget=ttk.Combobox(parent,textvariable=var,state="readonly",values=list(choices),font=font(),width=22)
            widget.grid(row=idx,column=1,sticky="ew",ipady=px(3),pady=px(4))
            self.inputs[key]=widget
        field(model,1,"alias","显示名称")
        field(model,2,"window","上下文 · tokens")
        field(model,3,"input","输入类型",INPUTS)
        field(model,4,"fast","快速模式",FAST)
        field(model,5,"effort","默认推理强度",[AUTO])
        label(model,"可选推理档位",13,bold=True).grid(row=6,column=0,sticky="nw",pady=px(4))
        checks=tk.Frame(model,bg=panel["bg"])
        checks.grid(row=6,column=1,sticky="ew")
        self.flags={}
        for i,key in enumerate(EFFORTS):
            var=self.flags[key]=tk.BooleanVar(box)
            check=ttk.Checkbutton(checks,text=key,variable=var,command=self.changed_efforts,style="Settings.TCheckbutton")
            check.grid(row=i//5,column=i%5,sticky="w",padx=(0,px(6)),pady=px(2))
        self.model_hint=label(model,"",12,wraplength=px(405),justify="left")
        self.model_hint.grid(row=7,column=0,columnspan=2,sticky="w",padx=(0,px(105)),pady=(px(4),0))
        Button(model,"恢复模板",self.restore,kind="quiet",small=True).grid(row=7,column=1,sticky="e")
        field(options,0,"context","默认上下文 · tokens")
        field(options,1,"compact","自动压缩阈值 · tokens")
        field(options,2,"search","联网搜索",SEARCH)
        field(options,3,"detail","回答详略",DETAIL)
        field(options,4,"ws","传输方式",["HTTP / SSE","允许 WebSocket"])
        field(options,5,"timeout","流式空闲超时 · 秒")
        field(options,6,"request","请求重试次数")
        field(options,7,"stream","断流重试次数")
        label(options,"留空使用 Codex 默认值。窗口支持 128k、1m 等写法。重试仅访问当前供应商。",12,
              wraplength=px(490),justify="left").grid(row=8,column=0,columnspan=2,sticky="w",pady=(px(4),0))
        self.book.bind("<<NotebookTabChanged>>",lambda _:box.area.yview_moveto(0))

    def set_values(self,**items):
        for key,value in items.items():
            self.values[key].set("" if value is None else str(value))

    def load(self,old,templates):
        self.templates=templates
        self.book.select(0)
        self.current=""
        self.ids=[]
        self.drafts={}
        self.defaults={r["model"]:dict(r) for r in old.get("models",[])}
        cfg=old.get("settings",{})
        p=old.get("transport",{})
        if cfg.get("model_reasoning_effort") and old.get("model") in self.defaults:
            self.defaults[old["model"]].setdefault("defaultEffort",cfg["model_reasoning_effort"])
        self.set_values(context=cfg.get("model_context_window"),compact=cfg.get("model_auto_compact_token_limit"),
                        search=choice(SEARCH,cfg.get("web_search")),detail=choice(DETAIL,cfg.get("model_verbosity")),
                        ws="允许 WebSocket" if old.get("websockets") else "HTTP / SSE",
                        timeout=("%g"%(p["stream_idle_timeout_ms"]/1000)) if "stream_idle_timeout_ms" in p else "",
                        request=p.get("request_max_retries"),stream=p.get("stream_max_retries"))

    def remember(self):
        if self.current:
            self.drafts[self.current]={k:self.values[k].get().strip() for k in ("alias","input","window","fast","effort")}
            self.drafts[self.current]["levels"]=[k for k,v in self.flags.items() if v.get()]

    def update_ids(self,ids):
        if ids==self.ids:
            return
        self.ids=ids
        self.target.configure(values=ids)
        self.book.tab(1,state="normal" if ids else "disabled")
        if self.current not in ids:
            if not ids and self.book.index("current")==1:
                self.book.select(0)
            self.switch(ids[0] if ids else "")
        self.mark_default()

    def mark_default(self):
        active=bool(self.ids and self.current==self.ids[0])
        if active or not self.ids:
            self.star.grid_remove()
            self.current_default.grid(row=0,column=1,sticky="e",padx=4)
        else:
            self.current_default.grid_remove()
            self.star.grid()

    def switch(self,slug):
        self.remember()
        self.current=slug
        self.name.set(slug)
        self.mark_default()
        self.populate()

    def populate(self):
        slug=self.current
        row=self.defaults.get(slug,{})
        src=self.templates.get(slug,{})
        draft=self.drafts.get(slug)
        if not draft:
            types=row.get("inputModalities")
            draft=dict(alias=row.get("displayName",""),window=row.get("contextWindow",""),
                       input=choice(INPUTS,types),fast=choice(FAST,row.get("fast")),
                       effort=row.get("defaultEffort") or AUTO,levels=effort_levels(row,src))
        self.set_values(**{k:v for k,v in draft.items() if k!="levels"})
        for k,var in self.flags.items():
            var.set(k in draft["levels"] or k==draft["effort"])
        self.changed_efforts()
        default=src.get("context_window")
        desc=f"内置窗口 {default:,} tokens" if default else "通用文本模板"
        self.model_hint.configure(text=desc+"。窗口留空继承实例设置。Fast 需供应商支持，使用时可能额外计费。")

    def restore(self):
        self.defaults.pop(self.current,None)
        self.drafts.pop(self.current,None)
        self.populate()

    def changed_efforts(self):
        items=[AUTO]+[k for k,v in self.flags.items() if v.get()]
        self.inputs["effort"].configure(values=items)
        if self.values["effort"].get() not in items:
            self.values["effort"].set(AUTO)

    def result(self,ids,settings):
        self.remember()
        self.update_ids(ids)
        val={k:v.get().strip() for k,v in self.values.items()}
        cfg=settings.copy()
        try:
            window=number(val["context"],"默认上下文")
            compact=number(val["compact"],"自动压缩阈值")
            transport={}
            for k,out,title in (("request","request_max_retries","请求重试次数"),("stream","stream_max_retries","断流重试次数")):
                put(transport,out,number(val[k],title,0,100))
            seconds=number(val["timeout"],"流式空闲超时",1,86400)
            if seconds:
                transport["stream_idle_timeout_ms"]=seconds*1000
        except Problem:
            self.book.select(2)
            raise
        put(cfg,"web_search",SEARCH[val["search"]])
        put(cfg,"model_verbosity",DETAIL[val["detail"]])
        put(cfg,"model_context_window",window)
        put(cfg,"model_auto_compact_token_limit",compact)
        selected=[]
        for slug in ids:
            row=dict(self.defaults.get(slug,{"model":slug}))
            src=self.templates.get(slug,{})
            if slug in self.drafts:
                draft=self.drafts[slug]
                try:
                    own=number(draft["window"],"模型上下文")
                except Problem:
                    self.book.select(1)
                    self.switch(slug)
                    raise
                put(row,"contextWindow",own)
                put(row,"displayName",draft["alias"])
                put(row,"inputModalities",INPUTS[draft["input"]])
                put(row,"fast",FAST[draft["fast"]])
                put(row,"defaultEffort",None if draft["effort"]==AUTO else draft["effort"])
                if set(draft["levels"])!=set(effort_levels(row,src)):
                    row["allowedEfforts"]=draft["levels"]
            effective=row.get("contextWindow") or window or src.get("context_window")
            if effective and compact and compact>=int(effective):
                self.book.select(2)
                raise Problem(f"自动压缩阈值应小于 {slug} 的上下文窗口（{int(effective):,}）。")
            selected.append(row)
        put(cfg,"model_reasoning_effort",selected[0].get("defaultEffort") if len(selected)==1 else None)
        return selected,cfg,transport,val["ws"]=="允许 WebSocket"

"""Per-model edits and profile defaults. Only write explicit overrides."""
import tkinter as tk
from tkinter import ttk
from decimal import Decimal
import re

from prism import controls as ui
from prism.controls import Button, px, font
from prism.studio import TabRail, ScrollArea
from direct import Problem, effort_levels, EFFORTS, check_compact, MODEL_FIELDS

AUTO = "自动"
INPUTS = {"跟随模板": None, "仅文本": ["text"], "文本、图片": ["text","image"],
          "文本、音频": ["text","audio"], "文本、图片、音频": ["text","image","audio"]}
FAST = {"跟随模板": None, "显示 Fast 选项": True, "隐藏 Fast 选项": False}
SEARCH = {AUTO:None, "关闭":"disabled", "缓存搜索":"cached", "实时搜索":"live"}
DETAIL = {AUTO:None, "简洁":"low", "标准":"medium", "详细":"high"}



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
        self.book=ttk.Notebook(panel,style="Settings.TNotebook",takefocus=False)
        self.rail=TabRail(box,self.book)
        self.book.pack(fill="both",expand=True)
        self.areas=[]
        self.pages=[]
        for title in ("连接设置","模型参数","实例选项"):
            page=tk.Frame(self.book,bg=panel["bg"])
            self.book.add(page,text=title)
            area=ScrollArea(page,bg=panel["bg"],highlightthickness=0,width=1,height=1)
            wheel=ttk.Scrollbar(page,style="Slim.Vertical.TScrollbar",orient="vertical",command=area.yview)
            def adjust(a,b,wheel=wheel,area=area):
                wheel.set(a,b)
                visible=float(b)-float(a)<.999
                if visible!=bool(wheel.winfo_manager()):
                    if visible:
                        wheel.pack(side="right",fill="y",before=area)
                    else:
                        wheel.pack_forget()
            area.configure(yscrollcommand=adjust)
            area.pack(fill="both",expand=True)
            frame=tk.Frame(area,bg=panel["bg"],padx=px(1),pady=px(5))
            frame.columnconfigure((0,1) if len(self.pages)==0 else (0,1,2),weight=1,uniform="field")
            token=area.create_window(0,0,window=frame,anchor="nw")
            area.bind("<Configure>",lambda e,a=area,t=token:a.itemconfigure(t,width=e.width))
            frame.bind("<Configure>",lambda e,a=area:a.configure(scrollregion=a.bbox("all")))
            wheel.bind("<Button-1>",area.cancel,add="+")
            self.areas.append(area)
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
        self.populating=False
        self.undo={}
        self.on_change=lambda:None
        def cell(parent,row,column,title):
            group=tk.Frame(parent,bg=ui.CLEAR)
            group.grid(row=row,column=column,sticky="nsew",padx=(px(7) if column else 0,px(7) if column<2 else 0),pady=(0,px(7)))
            label(group,title,12,ui.MUTED,True).pack(anchor="w",pady=(0,px(3)))
            return group
        self.cell=cell
        def field(parent,idx,key,caption,choices=None):
            row,col=divmod(idx-(2 if parent is model else 0),3)
            group=cell(parent,row+int(parent is model),col,caption)
            self.values[key]=var=tk.StringVar(box)
            if choices is None:
                widget=ttk.Entry(group,textvariable=var,width=1,font=font(),style="Settings.TEntry")
            else:
                widget=ttk.Combobox(group,textvariable=var,state="readonly",values=list(choices),font=font(),width=1,style="Settings.TCombobox")
            widget.pack(fill="x")
            self.inputs[key]=widget

        head=tk.Frame(model,bg=ui.CLEAR)
        head.grid(row=0,column=0,columnspan=3,sticky="ew",pady=(0,px(8)))
        self.target=ttk.Combobox(head,textvariable=self.name,state="readonly",font=font(14,True),width=4,style="Settings.TCombobox")
        self.target.grid(row=0,column=0,sticky="ew")
        head.columnconfigure(0,weight=1)
        self.target.bind("<<ComboboxSelected>>",lambda _:self.switch(self.name.get()))
        self.star=Button(head,"设为默认",lambda:self.set_default(self.current),kind="tint",small=True)
        self.star.grid(row=0,column=1,padx=px(10))
        self.current_default=label(head,"★  默认模型",12,ui.ACCENT,True)
        self.restore_button=Button(head,"恢复模板",self.restore,kind="quiet",small=True)
        self.restore_button.grid(row=0,column=2)
        field(model,2,"alias","显示名称")
        field(model,3,"window","上下文窗口  /  tokens")
        field(model,4,"input","输入类型",INPUTS)
        field(model,5,"fast","快速模式",FAST)
        field(model,6,"effort","默认推理强度",[AUTO])
        self.meter=tk.Canvas(model,bg=ui.CLEAR,height=px(54),width=1,highlightthickness=0)
        self.meter.grid(row=2,column=2,sticky="nsew",padx=(px(7),0),pady=(0,px(7)))
        self.meter.bind("<Configure>",lambda e:self.draw_meter())
        self.limits=None
        self.level_label=label(model,"可选推理档位",12,ui.MUTED,True)
        self.level_label.grid(row=3,column=0,columnspan=3,sticky="w",pady=(0,px(4)))
        checks=tk.Frame(model,bg=ui.CLEAR)
        checks.grid(row=4,column=0,columnspan=3,sticky="ew")
        self.flags={}
        for i,key in enumerate(EFFORTS):
            var=self.flags[key]=tk.BooleanVar(box)
            check=ttk.Checkbutton(checks,text=key,variable=var,command=self.changed_efforts,
                                  style="Effort.TCheckbutton",cursor="hand2")
            checks.columnconfigure(i,weight=1)
            check.grid(row=0,column=i,sticky="ew",ipady=px(1),padx=(0,px(4) if i<8 else 0))
        self.model_hint=label(model,"",12,ui.MUTED,wraplength=px(540),justify="left")
        self.model_hint.grid(row=5,column=0,columnspan=3,sticky="w",pady=(px(7),0))

        field(options,0,"context","默认上下文  /  tokens")
        field(options,1,"compact","自动压缩阈值  /  tokens")
        field(options,2,"search","联网搜索",SEARCH)
        field(options,3,"detail","回答详略",DETAIL)
        field(options,4,"ws","传输方式",["HTTP / SSE","允许 WebSocket"])
        field(options,5,"timeout","流式空闲超时  /  秒")
        field(options,6,"request","请求失败重试次数")
        field(options,7,"stream","流式中断重试次数")
        label(options,"留空沿用客户端默认值。窗口可填 128k、1m，重试仅访问当前供应商。",12,
              ui.MUTED,wraplength=px(530),justify="left").grid(row=3,column=0,columnspan=3,sticky="w")
        for key in ("window","context","input","fast","effort","compact"):
            ui.watch(box,self.values[key],self.preview)
        box.area=self.areas[0]
        self.book.bind("<<NotebookTabChanged>>",lambda _:setattr(box,"area",self.areas[self.book.index("current")]),add="+")
        self.book.winfo_toplevel().bind("<FocusIn>",lambda e:self.reveal(e.widget),add="+")

    def focus_field(self,widget):
        widget.focus_set()
        self.book.after_idle(self.reveal,widget)

    def reveal(self,widget):
        if isinstance(widget,tk.Frame):
            return
        index=self.book.index("current")
        area=self.areas[index]
        if not str(widget).startswith(str(area)+".") or not widget.winfo_ismapped():
            return
        area.cancel()
        height=area.winfo_height()
        top=widget.winfo_rooty()-area.winfo_rooty()
        bottom=top+widget.winfo_height()
        delta=top-px(5) if top<0 else bottom-height+px(5) if bottom>height else 0
        if delta:
            area.yview_moveto((area.canvasy(0)+delta)/self.pages[index].winfo_height())

    def set_values(self,**items):
        for key,value in items.items():
            value="" if value is None else str(value)
            if self.values[key].get()!=value:
                self.values[key].set(value)

    def load(self,old,templates):
        self.templates=templates
        if self.book.index("current")!=0:
            self.book.select(0)
        self.rail.cancel()
        self.rail.move_bar(0)
        for area in self.areas:
            area.cancel()
            if area.yview()[0]:
                area.yview_moveto(0)
        self.current=old.get("model","")
        self.drafts={}
        self.undo.clear()
        if self.name.get()!=self.current:
            self.name.set(self.current)
        if not self.ids:
            self.book.tab(1,state="disabled")
            self.rail.colors()
        self.defaults={r["model"]:dict(r) for r in old.get("models",[])}
        cfg=old.get("settings",{})
        p=old.get("transport",{})
        if cfg.get("model_reasoning_effort") and old.get("model") in self.defaults:
            self.defaults[old["model"]].setdefault("defaultEffort",cfg["model_reasoning_effort"])
        self.populating=True
        self.set_values(context=cfg.get("model_context_window"),compact=cfg.get("model_auto_compact_token_limit"),
                        search=choice(SEARCH,cfg.get("web_search")),detail=choice(DETAIL,cfg.get("model_verbosity")),
                        ws="允许 WebSocket" if old.get("websockets") else "HTTP / SSE",
                        timeout=format(Decimal(p["stream_idle_timeout_ms"])/1000,"f") if "stream_idle_timeout_ms" in p else "",
                        request=p.get("request_max_retries"),stream=p.get("stream_max_retries"))

        self.populate()
        self.mark_default()

    def baseline(self,slug):
        row=self.defaults.get(slug,{})
        levels=effort_levels(row,self.templates.get(slug,{}))
        effort=row.get("defaultEffort") or AUTO
        return dict(alias=row.get("displayName",""),window=str(row.get("contextWindow") or ""),
                    input=choice(INPUTS,row.get("inputModalities")),fast=choice(FAST,row.get("fast")),
                    effort=effort,levels=[k for k in EFFORTS if k in levels or k==effort])

    def raw_model(self):
        raw={k:self.values[k].get() for k in ("alias","input","window","fast","effort")}
        raw["levels"]=[k for k,v in self.flags.items() if v.get()]
        return raw

    def changes(self):
        result=dict(self.drafts)
        if self.current:
            result[self.current]=self.raw_model()
        return {k:v for k,v in result.items() if v!=self.baseline(k) or k in self.undo}

    def snapshot(self):
        options={k:self.values[k].get() for k in ("context","compact","search","detail","ws","timeout","request","stream")}
        return options,self.changes()

    def attach(self,templates):
        changes=self.changes()
        self.templates=templates
        self.drafts=changes
        self.populate()

    def remember(self):
        if self.current:
            self.drafts[self.current]=self.raw_model()

    def update_ids(self,ids):
        if ids==self.ids:
            return
        enabled=bool(self.ids)
        self.ids=ids
        self.target.configure(values=ids)
        if enabled!=bool(ids):
            self.book.tab(1,state="normal" if ids else "disabled")
            self.rail.colors()
        if self.current not in ids:
            if not ids and self.book.index("current")==1:
                self.book.select(0)
            self.switch(ids[0] if ids else "")
        self.mark_default()
        self.preview()

    def mark_default(self):
        active=bool(self.ids and self.current==self.ids[0])
        if active or not self.ids:
            if not self.current_default.winfo_manager():
                self.star.grid_remove()
                self.current_default.grid(row=0,column=1,padx=px(15))
        elif not self.star.winfo_manager():
            self.current_default.grid_remove()
            self.star.grid()

    def switch(self,slug):
        self.remember()
        self.current=slug
        self.name.set(slug)
        self.mark_default()
        self.populate()
        self.on_change()

    def populate(self):
        slug=self.current
        draft=self.drafts.get(slug) or self.baseline(slug)
        self.restore_button.set_action("撤销恢复" if slug in self.undo else "恢复模板")

        self.populating=True
        self.set_values(**{k:v for k,v in draft.items() if k!="levels"})
        for k,var in self.flags.items():
            checked=k in draft["levels"] or k==draft["effort"]
            if var.get()!=checked:
                var.set(checked)
        self.changed_efforts()
        self.populating=False
        self.preview()

    def draw_meter(self):
        c=self.meter
        c.delete("all")
        if not self.limits or c.winfo_width()<10:
            return
        value,limit,compact,source=self.limits
        width=c.winfo_width()
        ratio=min(1,(compact or limit or 0)/value) if value else 0
        caption="压缩阈值" if compact else "最小窗口"
        c.create_text(0,px(10),text=caption+" / 当前窗口",fill=ui.MUTED,font=font(12,True),anchor="w")
        c.create_text(width,px(10),text=source,fill=ui.ACCENT,font=font(11),anchor="e")
        for i in range(20):
            color=ui.LINE if i>=ratio*20 else "#e97848" if compact and limit and compact>=limit else ui.ACCENT
            c.create_rectangle(round(width*i/20),px(24),round(width*(i+1)/20)-px(2),px(32),fill=color,width=0)
        def units(n):
            return "未知" if not n else f"{n//1000}k" if n%1000==0 else f"{n:,}"
        c.create_text(width,px(46),text=units(compact or limit)+" / "+units(value),font=font(11,True,"Segoe UI"),
                      fill=ui.INK,anchor="e")

    def preview(self,*args):
        if self.populating:
            return
        if not self.current:
            self.limits=None
            self.draw_meter()
            self.model_hint.configure(text="")
            return
        template=self.templates.get(self.current,{})
        own=self.values["window"].get()
        shared=self.values["context"].get()
        try:
            default=number(shared,"默认上下文")
            compact=number(self.values["compact"].get(),"压缩阈值")
            limits=[]
            for slug in self.ids:
                if slug==self.current:
                    window=number(own,"模型上下文")
                elif slug in self.drafts:
                    window=number(self.drafts[slug]["window"],"模型上下文")
                else:
                    window=self.defaults.get(slug,{}).get("contextWindow")
                effective=window or default or self.templates.get(slug,{}).get("context_window")
                if effective:
                    limits.append(effective)
            limit=min(limits,default=None)
            value=number(own,"模型上下文") or default or template.get("context_window")
        except Problem as exc:
            self.limits=None
            self.draw_meter()
            self.model_hint.configure(text=str(exc))
            return
        source="本模型覆盖" if own.strip() else "实例默认" if shared.strip() else "本机模板" if value else "未知"
        new=(value,limit,compact,source)
        if self.limits!=new:
            self.limits=new
            self.draw_meter()
        features=self.values["input"].get()
        if features=="跟随模板":
            features=choice(INPUTS,template.get("input_modalities",["text"]))+("（模板）" if template else "（通用）")
        effort=self.values["effort"].get()
        if effort==AUTO:
            effort=(template.get("default_reasoning_level") or "自动")+"（模板）"
        fast=self.values["fast"].get()
        if fast=="跟随模板":
            fast=("Fast 可选" if any(t["id"]=="priority" for t in template.get("service_tiers",[])) else "Fast 未声明")+"（模板）"
        hint=(f"{features}   ·   推理 {effort}   ·   {fast}\n"
              + (f"压缩阈值须低于 {limit:,}。 " if limit else "")+"实际能力与 Fast 费用以供应商为准。")
        if self.model_hint["text"]!=hint:
            self.model_hint.configure(text=hint)

    def restore(self):
        slug=self.current
        if slug in self.undo:
            original,self.drafts[slug]=self.undo.pop(slug)
            if original:
                self.defaults[slug]=original
        else:
            original=self.defaults.get(slug)
            self.undo[slug]=(original,self.raw_model())
            if original:
                self.defaults[slug]={k:v for k,v in original.items() if k=="model" or k not in MODEL_FIELDS}
            self.drafts.pop(slug,None)
        self.populate()
        self.on_change()

    def changed_efforts(self):
        items=[AUTO]+[k for k,v in self.flags.items() if v.get()]
        if tuple(items)!=self.inputs["effort"]["values"] or self.level_label["text"]=="可选推理档位":
            self.inputs["effort"].configure(values=items)
            self.level_label.configure(text=f"可选推理档位    {len(items)-1} / {len(self.flags)}")
        if self.values["effort"].get() not in items:
            self.values["effort"].set(AUTO)

    def result(self,ids,settings):
        options,changes=self.snapshot()
        return compile_settings(ids,settings,options,self.defaults,self.templates,changes)


class InvalidField(Problem):
    def __init__(self,key,message,slug=None):
        super().__init__(message)
        self.key,self.slug=key,slug


def compile_settings(ids,settings,values,defaults,templates,changes):
    def checked(key,label,lo=1,hi=2147483647):
        try:
            return number(values[key],label,lo,hi)
        except Problem as exc:
            raise InvalidField(key,str(exc)) from None
    window=checked("context","默认上下文")
    compact=checked("compact","自动压缩阈值")
    transport={}
    put(transport,"request_max_retries",checked("request","请求重试次数",0,100))
    put(transport,"stream_max_retries",checked("stream","断流重试次数",0,100))
    seconds=values["timeout"].strip()
    if seconds:
        if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,3})?",seconds) or not 0<Decimal(seconds)<=86400:
            raise InvalidField("timeout","超时应大于 0 且不超过 86400 秒，最多三位小数。")
        transport["stream_idle_timeout_ms"]=int(Decimal(seconds)*1000)
    cfg=settings.copy()
    for k,v in (("web_search",SEARCH[values["search"]]),("model_verbosity",DETAIL[values["detail"]]),
                ("model_context_window",window),("model_auto_compact_token_limit",compact)):
        put(cfg,k,v)
    selected=[]
    for slug in ids:
        row=dict(defaults.get(slug,{"model":slug}))
        src=templates.get(slug,{})
        if slug in changes:
            draft=changes[slug]
            try:
                own=number(draft["window"],"模型上下文")
            except Problem as exc:
                raise InvalidField("window",str(exc),slug) from None
            put(row,"contextWindow",own)
            put(row,"displayName",draft["alias"].strip())
            put(row,"inputModalities",INPUTS[draft["input"]])
            put(row,"fast",FAST[draft["fast"]])
            put(row,"defaultEffort",None if draft["effort"]==AUTO else draft["effort"])
            if set(draft["levels"])!=set(effort_levels(row,src)):
                row["allowedEfforts"]=draft["levels"]
        selected.append(row)
    try:
        check_compact(selected,cfg,templates)
    except Problem as exc:
        raise InvalidField("compact",str(exc)) from None
    put(cfg,"model_reasoning_effort",selected[0].get("defaultEffort") if len(selected)==1 else None)
    return selected,cfg,transport,values["ws"]=="允许 WebSocket"

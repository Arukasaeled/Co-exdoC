import ctypes
import struct
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from concurrent.futures import ThreadPoolExecutor

import direct as core
from parameters import Parameters, InvalidField
from draft import Selection
import frost
from deck import Deck, initial_theme, LIGHT, DARK
from tkinter import ttk



import controls as ui
from controls import Button as button, px, font, PAPER as paper, ACCENT as accent, MUTED as muted, INK as ink, LINE as rule

def load_logo():
    # Use the PNG frames in the Windows icon at their native DPI.
    data = (Path(__file__).parent / "assets" / "FloorMirror.ico").read_bytes()
    count = struct.unpack_from("<H", data, 4)[0]
    images = {}
    for i in range(count):
        size, length, offset = struct.unpack_from("<B7xII", data, 6 + 16*i)
        images[size or 256] = tk.PhotoImage(data=data[offset:offset+length], format="png")
    win.iconphoto(True, *images.values())
    return images[min(images, key=lambda size: abs(size - px(48)))]

stopping=False

rows = {}
pending = set()
closing = set()
needs_restart = {}
exit_timer = None
queue = []
active = {}
reload_id = 0
scan_job = None
notice_job = None

def label(parent, text, size=13, color=None, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color or ink, font=font(size,bold),
                    anchor="w", padx=0, pady=0, **kw)

def status(text="",bad=False):
    global notice_job
    if notice_job:
        win.after_cancel(notice_job)
    home.notice(text,bad)
    notice_job=win.after(7000,status) if text and not bad else None

def receive(job, ok, fail=None, owner=None):
    """Only the Tk thread may touch widgets."""
    if stopping or job.cancelled():
        return
    owner=owner or win
    if not job.done():
        owner.after(25,receive,job,ok,fail,owner)
    elif job.exception():
        if fail:
            fail(job.exception())
        else:
            status(friendly(job.exception()),True)
    else:
        ok(job.result())

def discover():
    exe=core.app_path()
    return exe,core.templates(exe)

discovery=None

def model_source(force=False):
    global discovery
    if force or discovery is None or (discovery.done() and (discovery.exception() or not discovery.result()[0].is_file())):
        discovery=pool.submit(discover)
    return discovery

def friendly(e):
    if isinstance(e, core.Problem):
        return str(e)
    if isinstance(e, OSError):
        code = getattr(e, "winerror", None)
        tag = f"WinError {code}" if code is not None else f"errno {e.errno}"
        path = e.filename2 or e.filename
        target = core.Path(path).name if path else "启动程序"
        return f"{target}（{tag}）{e.strerror or type(e).__name__}"
    return "无法读取本地配置或实例数据，请检查格式和目录。"

def update_rows():
    data=[]
    for index,card in enumerate(rows.values()):
        pid=active.get(card.root)
        if needs_restart.get(card.root)!=pid:
            needs_restart.pop(card.root,None)
        stage=("关闭中" if card.id in closing else "准备中" if card.id in pending else "等待中" if card in queue else
               "不可用" if card.error else "待重启" if pid and card.root in needs_restart else "运行中" if pid else "未启动")
        data.append((card,index,pid,stage))
    exit_title="撤销关闭" if exit_timer else "关闭中" if closing else "全部关闭"
    home.update_data(data,bool(queue),not (closing or exit_timer) and any(row[-1]=="未启动" for row in data),
                     exit_title,not pending and not closing and (bool(exit_timer) or any(row[2] for row in data)))

def scan():
    global scan_job
    if scan_job and not scan_job.done():
        return
    def apply(result):
        global active
        if result!=active:
            active=result
            update_rows()
    scan_job=monitor_pool.submit(core.running)
    receive(scan_job,apply)

def refresh(manual=False):
    global reload_id
    reload_id+=1
    version=reload_id
    def apply(cards):
        if reload_id!=version:
            return
        rows.clear()
        rows.update((card.id,card) for card in cards)
        update_rows()

        if home.message.startswith("正在加载实例"):
            status()
        if manual:
            status("已刷新本地配置")
        scan()
    receive(pool.submit(core.read_cards),apply)

def import_cards():
    if not messagebox.askokcancel("从 CC Switch 导入",
            "仅导入尚未添加的第三方卡片，包含密钥和额外请求头。已有配置保持不变。",parent=win):
        return
    def completed(result):
        added,skipped=result
        refresh()
        status(f"新增 {added} 个实例，跳过 {skipped} 张不兼容的卡片。已导入的卡片不会重复添加。")
    receive(pool.submit(core.import_cc),completed)


sheet=None

def close_sheet(saved=False,exiting=False):
    global sheet
    if sheet is None:
        return True
    previous=sheet
    if previous is editor_box and not saved:
        if previous.saving:
            previous.feedback("正在保存，请等待写入完成。")
            return False
        if previous.dirty():
            choice=messagebox.askyesnocancel("未保存的实例设置","是否保存后离开？\n选择“否”放弃更改，选择“取消”继续编辑。",parent=win)
            if choice is None:
                return False
            if choice:
                previous.save(exiting)
                return False
    sheet=None
    home.focus_set()
    if previous is editor_box:
        previous.reset()
        previous.place_configure(relx=1)
    else:
        previous.destroy()
    return True


def request_exit():
    if (closing or queue or pending or exit_timer) and not messagebox.askokcancel(
            "退出管理器","退出将取消倒计时和未开始的队列。已发出的请求仍可能完成。确定退出？",parent=win):
        return
    if close_sheet(exiting=True):
        shutdown()

def dialog(title,form=False):
    global sheet
    box=tk.Frame(win,bg=ui.BG)
    if not form:
        sheet=box
        box.place(x=0,y=0,relwidth=1,relheight=1)

    aside=tk.Frame(box,bg=ui.BG)
    aside.place(x=0,y=0,relwidth=.34,relheight=1)
    button(aside,"返回实例",close_sheet,kind="quiet").pack(anchor="w",padx=px(17),pady=px(19))
    brief=tk.Frame(aside,bg=ui.BG)
    brief.pack(fill="x",padx=px(26),pady=px(2 if form else 32))
    if not form:
        ui.picture(brief,logo).pack(anchor="w",pady=(0,px(14)))
    box.heading=label(brief,"可选模型" if form else "本地会话",19,ink,True)
    box.heading.pack(fill="x")
    box.summary=label(brief,"" if form else "仅预览提问和最终答复。选择需要的文字，复制到目标实例即可。",13,muted,wraplength=px(218),justify="left")
    box.summary.pack(anchor="w",pady=(px(9),px(18)))
    hint="凭据由 Windows 加密保存" if form else "不会上传或自动发送会话"
    label(aside,hint,12,muted).pack(side="bottom",anchor="w",padx=px(30),pady=px(25))
    box.aside=aside
    stage=tk.Frame(box,bg=paper)
    stage.place(relx=.34,y=0,relheight=1,relwidth=.66)
    if form:
        area=tk.Canvas(stage,bg=paper,highlightthickness=0)
        wheel=tk.Scrollbar(stage,orient="vertical",command=area.yview)
        def adjust(a,b):
            wheel.set(a,b)
            if float(b)-float(a)<.999:
                wheel.pack(side="right",fill="y",before=area)
            else:
                wheel.pack_forget()
        area.configure(yscrollcommand=adjust)
        area.pack(fill="both",expand=True)
        inner=tk.Frame(area,bg=paper)
        token=area.create_window(0,0,window=inner,anchor="nw")
        area.bind("<Configure>",lambda e:area.itemconfigure(token,width=e.width))
        inner.bind("<Configure>",lambda e:area.configure(scrollregion=area.bbox("all")))
        box.area=area
    else:
        inner=stage
    panel=tk.Frame(inner,bg=paper)
    panel.pack(fill="both",expand=True,padx=px(30),pady=px(24))
    box.title=label(panel,title,21,ink,True)
    box.title.pack(fill="x",pady=(0,px(7)))
    if not form:
        box.focus_set()
    return box,panel

def edit_profile(card=None,duplicate=False):
    global sheet
    if sheet:
        return
    try:
        old,rev=core.profile(card.id) if card else ({},0)
    except Exception as exc:
        status(friendly(exc),True)
        return
    ensure_editor()
    box=sheet=editor_box
    box.begin(card,duplicate,old,rev)
    box.place_configure(relx=0)
    box.lift()

def build_editor():
    import json
    box,panel=dialog("添加供应商",form=True)
    card=None
    old,settings,headers,models={},{},{},{}
    rev=0
    editing=False
    box.saving=False
    box.session=0
    selection=Selection()
    box.selection=selection
    box.network=None
    syncing=False
    subtitle=label(panel,"",12,muted)
    subtitle.pack(fill="x")

    def make_default(slug):
        if slug in selected_ids():
            select_models([slug]+[s for s in selected_ids() if s!=slug])
            tuning.mark_default()
    tuning=Parameters(box,panel,label,make_default)
    box.tuning=tuning
    connection_tip=tk.StringVar(box)
    def show_tip(*args):
        tips=(connection_tip.get(),"每个模型可单独调整。切换模型会保留本次编辑，最后统一保存。",
              "这里的默认值适用于整个实例，模型单独设置的上下文优先。")
        subtitle.configure(text=tips[tuning.book.index("current")])
    tuning.book.bind("<<NotebookTabChanged>>",show_tip,add="+")
    connection_tip.trace_add("write",show_tip)
    form=tuning.base
    form.columnconfigure(1,weight=1)
    values={}
    def field(key,caption,initial="",choices=None,secret=False):
        row=len(values)
        label(form,caption,13,ink,True).grid(row=row,column=0,sticky="w",padx=(0,px(14)))
        var=tk.StringVar(box,value=initial)
        values[key]=var
        if choices is not None:
            w=ttk.Combobox(form,textvariable=var,width=40,font=font(),state="readonly",values=choices)
        else:
            w=tk.Entry(form,textvariable=var,width=41,font=font(),relief="flat",bd=3,
                       highlightthickness=1,bg=palette["field"],highlightbackground=palette["edge"],highlightcolor=accent,fg=ink,insertbackground=accent,
                       show="●" if secret else "", exportselection=False)
        w.grid(row=row,column=1,sticky="ew",ipady=px(4),pady=px(5))
        return w
    name=field("name","供应商 / 实例名称")
    field("url","接口 Base URL")
    key_field=field("key","API Key",secret=True)
    key_field.grid_configure(padx=(0,px(115)))
    field("header","额外请求头 JSON",secret=True)
    model=field("model","默认模型",choices=[])
    model.configure(state="normal")
    extra=field("extra","其他模型（逗号分隔）")
    box.values=values
    hint=label(form,"",12,muted,wraplength=px(505),justify="left")
    hint.grid(row=6,column=0,columnspan=2,sticky="w",pady=px(5))

    error=label(panel,"",12,palette["alert"],wraplength=px(505),justify="left")
    error.pack(fill="x",pady=px(7))
    box.feedback=lambda text:error.configure(text=text)
    actions=tk.Frame(panel,bg=paper)
    actions.pack(fill="x")
    offered=[]
    shown=[]
    request_id=0
    remote=False
    keyword=tk.StringVar(box)
    tools=tk.Frame(box.aside,bg=ui.BG)
    tools.pack(fill="both",expand=True,padx=px(24))
    label(tools,"搜索模型",12,muted).pack(anchor="w")
    search=tk.Entry(tools,textvariable=keyword,font=font(13),bg=palette["field"],fg=ink,
                    relief="flat",bd=4,highlightthickness=1,insertbackground=accent,
                    highlightbackground=palette["edge"],highlightcolor=accent)
    search.pack(fill="x",pady=(px(5),px(10)),ipady=px(3))
    line=tk.Frame(tools,bg=ui.BG)
    line.pack(fill="both",expand=True)
    choices=tk.Listbox(line,exportselection=False,bd=0,highlightthickness=0,activestyle="none",
                       font=font(14),fg=ink,bg=ui.BG,selectforeground=accent,
                       selectbackground=palette["hover"],cursor="hand2")
    scroll=ttk.Scrollbar(line,command=choices.yview)
    def scroll_models(first,last):
        scroll.set(first,last)
        if float(last)-float(first)<.999:
            scroll.pack(side="right",fill="y",before=choices)
        else:
            scroll.pack_forget()
    choices.configure(yscrollcommand=scroll_models)
    choices.pack(side="left",fill="both",expand=True)
    box.choices=choices
    box.keyword=keyword
    box.shown=shown
    last_lines=[]
    def selected_ids():
        return selection.project(values["model"].get(),values["extra"].get())
    def select_models(ids,manual=True):
        nonlocal syncing
        selection.replace(ids)
        if manual:
            selection.touched=True
        syncing=True
        values["model"].set(selection.default)
        values["extra"].set(", ".join(selection.enabled[1:]))
        syncing=False
        tuning.update_ids(selection.enabled)
        show_choices()
    def selection_changed(*args):
        if not syncing and sheet is box:
            selection.touched=True
    def sync_fields(*args):
        if not syncing and sheet is box and values["model"].get().strip() and selected_ids()!=selection.enabled:
            select_models(selected_ids(),False)
    def show_choices(*args):
        if sheet is not box:
            return
        needle=keyword.get().strip().casefold()
        picked=set(selection.enabled)
        options=list(dict.fromkeys([*offered,*selection.enabled]))
        items=[slug for slug in options if needle in slug.casefold()]
        focus=selection.focused
        if shown and choices.size():
            pos=choices.index("active")
            if 0<=pos<len(shown):
                focus=shown[pos]
        top=choices.yview()[0]
        changed=tuning.changes()
        lines=[("☑  " if slug in picked else "☐  ")+
               ("★ " if slug==selection.default else "")+
               ("› " if slug==tuning.current else "")+("* " if slug in changed else "")+slug for slug in items]
        if items!=shown:
            choices.delete(0,"end")
            if lines:
                choices.insert("end",*lines)
        else:
            for i,(a,b) in enumerate(zip(last_lines,lines)):
                if a!=b:
                    choices.delete(i)
                    choices.insert(i,b)
        last_lines[:]=lines
        shown[:]=items
        choices.selection_clear(0,"end")
        if items:
            idx=items.index(focus) if focus in items else 0
            selection.focused=items[idx]
            choices.selection_set(idx)
            choices.activate(idx)
            choices.yview_moveto(0 if args else top)
            if args or choices.focus_get()==choices:
                choices.see(idx)
        box.heading.configure(text=("供应商返回" if remote else "本机模板")+"  "+str(len(shown))+" / "+str(len(options)))
        box.summary.configure(text=f"启用 {len(picked)}  ·  ★ 默认   › 编辑   * 已改" if items else "无匹配，可在连接设置手填模型 ID")
    def choose(event):
        mouse=event.type==tk.EventType.ButtonPress
        if not shown:
            return "break"
        idx=choices.nearest(event.y) if mouse else choices.index("active")
        if not 0<=idx<len(shown):
            return "break"
        if mouse:
            bounds=choices.bbox(idx)
            if not bounds or event.y>=bounds[1]+bounds[3]:
                return "break"
        slug=shown[idx]
        selection.focused=slug
        choices.activate(idx)
        choices.selection_clear(0,"end")
        choices.selection_set(idx)
        choices.focus_set()
        browse=(mouse and event.x>px(26)) or event.keysym=="Return"
        picked=selected_ids()
        if slug not in picked and browse:
            if not messagebox.askokcancel("启用并编辑",f"{slug}\n尚未启用。确认后加入此实例并打开参数页。",parent=box):
                return "break"
        if slug in picked and not browse:
            if slug==selection.default and not messagebox.askokcancel("移除默认模型",
                    ("将改用 "+picked[1]+" 作为默认模型。" if len(picked)>1 else "将清空模型列表，保存前需选择默认模型。"),parent=box):
                return "break"
            picked.remove(slug)
        elif slug not in picked:
            picked.append(slug)
        select_models(picked)
        if browse:
            tuning.switch(slug)
            tuning.book.select(1)
        return "break"
    choices.bind("<Button-1>",choose)
    choices.bind("<space>",choose)
    choices.bind("<Return>",choose)
    choices.bind("<ButtonRelease-1>",lambda e:"break")
    def focus_changed(event):
        idx=choices.index("active")
        if 0<=idx<len(shown):
            selection.focused=shown[idx]
    choices.bind("<KeyRelease>",focus_changed)
    keyword.trace_add("write",show_choices)
    def use_models(names,online):
        nonlocal remote
        remote=online
        offered[:]=names
        model.configure(values=names)
        keyword.set("")
    for field_widget in (model,extra):
        field_widget.bind("<FocusOut>",sync_fields)
        field_widget.bind("<Return>",sync_fields)
    model.bind("<<ComboboxSelected>>",sync_fields)
    tuning.on_change=show_choices

    def invalidate(*args):
        nonlocal request_id
        request_id+=1
        fetch.set_action("获取模型")
        if remote:
            use_models(list(models),False)
            connection_tip.set("连接信息已更改，请重新获取或手动填写模型。")
    def fetch_list():
        nonlocal request_id
        try:
            credentials=core.connection_fields({k:v.get().strip() for k,v in values.items()},old)
        except json.JSONDecodeError:
            error.configure(text="额外请求头需要 JSON 对象。")
            return
        except core.Problem as exc:
            error.configure(text=str(exc))
            return
        request_id+=1
        which=request_id
        fetch.set_action("获取中",True)
        error.configure(text="")
        def completed(result):
            if request_id!=which:
                return
            prefix,names=result
            values["url"].set(prefix)
            preserve=bool(old) or selection.touched or bool(tuning.changes())
            keep=[s for s in selected_ids() if s in names or preserve]
            if not keep:
                keep=[next((s for s in names if s in models),names[0])]
            select_models(keep)
            missing=[s for s in keep if s not in names]
            use_models(names+missing,True)
            fetch.set_action("获取模型")
            connection_tip.set(f"获取到 {len(names)} 个模型。"+(f"保留 {len(missing)} 个未返回的已选模型，请核对。" if missing else "请确认所选模型支持 Responses。"))
        def failed(exc):
            if request_id==which:
                fetch.set_action("获取模型")
                error.configure(text=friendly(exc))
        box.network=network_pool.submit(core.fetch_models,*credentials)
        receive(box.network,completed,failed,box)
    fetch=button(form,"获取模型",fetch_list,True,small=True)
    fetch.grid(row=2,column=1,sticky="e")
    for k in ("url","key","header"):
        values[k].trace_add("write",invalidate)
    def save(exiting=False):
        if box.saving or sheet is not box:
            return
        data={k:v.get().strip() for k,v in values.items()}
        if not data["name"] or not data["model"]:
            tuning.book.select(0)
            (name if not data["name"] else model).focus_set()
            error.configure(text="请输入供应商名称。" if not data["name"] else "请选择或输入默认模型。")
            return
        try:
            if any(c.name.casefold()==data["name"].casefold() and not(editing and c.id==card.id)
                   for c in core.read_cards()):
                raise core.Problem("该实例名已使用，请输入其他名称。")
            try:
                url,key,header=core.connection_fields(data,old)
            except (core.Problem,json.JSONDecodeError):
                tuning.book.select(0)
                raise
            changed=old.get("url","").rstrip("/")!=url
            ids=selected_ids()
            if not ids or not data["model"]:
                tuning.book.select(0)
                raise core.Problem("请先选择一个默认模型。")
            selected,cfg,transport,websockets=tuning.result(ids,settings)
            record=dict(name=data["name"],url=url,key=key,
                        headers=header,model=data["model"],models=selected,settings=cfg,
                        transport=transport,websockets=websockets)
            core.validate(record)
            if editing and changed and not messagebox.askokcancel("更改接口",
                "此实例保留原会话。继续旧对话时，新供应商可能收到历史内容。如需隔离，请取消并复制实例。",parent=box):
                return
            core.save_profile(record,card.id if editing else None,rev)
            if editing and card.root in active:
                needs_restart[card.root]=active[card.root]
        except InvalidField as exc:
            tuning.book.select(1 if exc.slug else 2)
            if exc.slug:
                tuning.switch(exc.slug)
            error.configure(text=str(exc))
            tuning.inputs[exc.key].focus_set()
            return
        except json.JSONDecodeError:
            error.configure(text="请求头 JSON 格式不正确。")
            return
        except Exception as exc:
            error.configure(text=friendly(exc))
            return
        close_sheet(saved=True)
        if exiting:
            shutdown()
            return
        refresh()
        status(("已保存。请先保存工作，再关闭并重新启动此实例。" if card.root in active else "已保存，下次启动时应用。") if editing else "已创建独立实例。点击「启动直连」即可打开。")
    submit=button(actions,"保存配置",save,True)
    submit.pack(side="right")
    button(actions,"取消",close_sheet).pack(side="right",padx=px(8))
    box.save=save

    values["model"].trace_add("write",selection_changed)
    values["extra"].trace_add("write",selection_changed)
    def snapshot():
        return ({k:v.get() for k,v in values.items() if k not in ("key","header")},tuning.snapshot())
    def dirty():
        return bool(values["key"].get() or values["header"].get() or snapshot()!=box.saved_state)
    box.dirty=dirty
    retry=button(actions,"重试目录",lambda:load_templates(True),small=True)
    def reset():
        nonlocal old,headers,models,request_id
        box.session+=1
        request_id+=1
        if box.network:
            box.network.cancel()
        retry.pack_forget()
        old,headers,models={},{},{}
        tuning.load({},{})
        selection.replace([])
        selection.touched=False
        selection.focused=""
        use_models([],False)
        shown.clear()
        choices.delete(0,"end")
        for var in values.values():
            var.set("")
        error.configure(text="")
    def load_templates(force=False):
        epoch=box.session
        retry.pack_forget()
        def failed(exc):
            if epoch!=box.session or sheet is not box:
                return
            error.configure(text="本机模板不可用。可手填模型并保存，启动前需恢复客户端。")
            retry.pack(side="left")
        def ready(result):
            nonlocal models
            if epoch!=box.session or sheet is not box:
                return
            _,models=result
            if not models:
                failed(None)
                return
            tuning.attach(models)
            if not remote:
                use_models(list(dict.fromkeys([*models,*selection.enabled])),False)
            if selection.recommend(models):
                select_models(selection.enabled,False)
                box.saved_state[0]["model"]=selection.default
            if force:
                error.configure(text="")
        receive(model_source(force),ready,failed,box)
    def begin(selected,duplicate,data,revision):
        nonlocal old,headers,models,card,settings,editing,rev
        reset()
        card,old,rev=selected,data,revision
        editing=bool(card and not duplicate)
        box.title.configure(text=("编辑 · "+ui.fit(card.name,font(21,True),px(385))) if editing else "复制为新实例" if duplicate else "新建实例")
        connection_tip.set("完整退出此实例并重新启动后应用更改。" if editing else
                          "沿用接口和凭据，使用独立的空白会话库。" if duplicate else "本机模板仅供参考。可手填模型 ID 或向供应商获取。")
        settings=old.get("settings",{}).copy()
        headers=old.get("headers",{})
        hint.configure(text=(f"密钥与 {len(headers)} 个请求头留空沿用，填写 {{}} 清空请求头。更改地址需重填密钥。" if old else "无额外请求头时可留空。"))
        tuning.load(old,{})
        values["name"].set(old.get("name","")+(" 副本" if duplicate else ""))
        values["url"].set(old.get("url","https://"))
        select_models([old.get("model","")]+[r["model"] for r in old.get("models",[])],False)
        selection.touched=False
        box.saved_state=snapshot()
        fetch.set_action("获取模型")
        submit.set_action("保存配置" if editing else "创建实例")
        load_templates()
        box.area.yview_moveto(0)
        name.focus_set()
    box.reset=reset
    box.begin=begin
    return box

def view_link():
    from tkinter.scrolledtext import ScrolledText
    from conversation import preview
    box,panel=dialog("读取本地会话链接")
    label(panel,"复制前请检查敏感内容。",12,muted).pack(fill="x")
    line=tk.Frame(panel,bg=paper)
    line.pack(fill="x",pady=px(10))
    address=tk.Entry(line,fg=ink,insertbackground=ink,width=54,font=font(),highlightthickness=1,bg=palette["field"],highlightbackground=palette["edge"],highlightcolor=accent,relief="flat",bd=3)
    address.pack(side="left",fill="x",expand=True,ipady=px(5))
    info=label(panel,"支持 codex://threads/… 或会话 ID。不会自动发送或导入。",12,muted)
    info.pack(fill="x")
    output=ScrolledText(panel,bg=palette["field"],fg=ink,insertbackground=ink,height=17,width=78,font=font(),wrap="word",state="disabled",padx=px(9),pady=px(8),exportselection=False)
    output.pack(fill="both",expand=True,pady=px(10))
    def load(*args):
        if reader["state"]=="disabled":
            return
        output.configure(state="normal")
        output.delete("1.0","end")
        output.configure(state="disabled")
        info.configure(text="正在读取本地会话…",fg=muted)
        reader.set_action("读取",True)
        def rendered(result):
            source,body=result
            output.configure(state="normal")
            output.insert("1.0",body)
            output.see("end")
            output.configure(state="disabled")
            reader.set_action("读取")
            info.configure(text="来源  "+source+"     ·     已略去工具日志和附件",fg=accent)
        def failed(e):
            reader.set_action("读取")
            info.configure(text=friendly(e),fg=palette["alert"])
        receive(preview_pool.submit(preview,address.get()),rendered,failed,box)

    def copy_selection():
        if output.tag_ranges("sel"):
            win.clipboard_clear()
            win.clipboard_append(output.get("sel.first","sel.last"))
            info.configure(text="已复制选中文字。请切到目标实例确认后再发送。",fg=accent)
        else:
            info.configure(text="请先在预览中选择要复制的文字。",fg=muted)
    reader=button(line,"读取",load,True)
    reader.pack(side="right",padx=(px(8),0),before=address)
    button(panel,"复制选中文字",copy_selection,True).pack(side="bottom",anchor="e",before=output)
    address.bind("<Return>",load)
    address.focus_set()

def start_card(card,source):
    entry=core.read_cards(card.id)
    if entry[0] != card:
        raise core.Problem("本地配置已更改，请刷新后再启动。")
    pid = core.running().get(card.root)
    if pid and core.focus(pid):
        return
    proc=core.launch(entry,source.result()[0],activate=bool(pid))
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        time.sleep(.5)
        main=core.running().get(card.root)
        if main:
            try:
                for p in core.psutil.Process(main).children(recursive=True):
                    if p.name().lower()=="codex.exe" and "app-server" in p.cmdline():
                        return
            except core.psutil.NoSuchProcess:
                continue
        if not main and proc.poll() is not None:
            break
    raise core.Problem("尚未检测到独立后台。请稍候刷新，确认窗口正常后再使用。")

batch_timer=None

def open_one(card, batch=False):
    if card.id in closing or exit_timer:
        return
    if card.error:
        messagebox.showinfo(card.name,card.error,parent=win)
        return
    if card.id in pending or (not batch and card in queue):
        return
    pending.add(card.id)
    status("正在打开 " + card.name + " …")
    update_rows()
    job=launch_pool.submit(start_card,card,model_source())
    def done():
        global batch_timer
        if not job.done():
            win.after(100,done)
            return
        pending.discard(card.id)
        scan()
        err=job.exception()
        if err:
            status(friendly(err),True)
            if batch:
                queue.clear()
        elif batch and queue:
            status("已打开 "+card.name+"，15 秒后启动下一项")
            batch_timer=win.after(15000,next_one)
        else:
            status("已打开 "+card.name)
        update_rows()
    done()

def next_one():
    global batch_timer
    batch_timer=None
    if queue:
        open_one(queue.pop(0),True)

def open_all():
    global batch_timer
    if queue:
        queue.clear()
        if batch_timer:
            win.after_cancel(batch_timer)
            batch_timer=None
        update_rows()
        status("已取消排队，正在启动的实例将继续打开")
        return
    todo=[card for card in rows.values() if not card.error and card.root not in active
          and card.id not in pending]
    if todo:
        queue.extend(todo)
        next_one()

def close_targets(targets):
    # Serialize menu operations. Each request includes the exact PID seen at click time.
    closing.update(card.id for card,pid in targets)
    failures=[]
    def step(index):
        if index==len(targets):
            scan()
            if failures:
                status("、".join(name for name,_ in failures)+" 未关闭。"+failures[0][1],True)
            else:
                status(f"已关闭 {len(targets)} 个实例" if len(targets)>1 else "已关闭 "+targets[0][0].name)
            update_rows()
            return
        card,pid=targets[index]
        status(f"正在关闭 {card.name} （{index+1}/{len(targets)}）")
        update_rows()
        def finished(error=None):
            closing.discard(card.id)
            if error:
                failures.append((card.name,friendly(error)))
            elif active.get(card.root)==pid:
                active.pop(card.root)
            step(index+1)
        receive(launch_pool.submit(core.quit_instance,card,pid),finished,finished)
    step(0)


def close_one(card,pid):
    if not closing and not exit_timer and card.id not in pending and active.get(card.root)==pid:
        close_targets([(card,pid)])


def close_all():
    global exit_timer,batch_timer
    if exit_timer:
        win.after_cancel(exit_timer)
        exit_timer=None
        status("已撤销关闭，所有实例保持运行。")
        update_rows()
        return
    if closing or pending:
        return
    targets=[(card,active[card.root]) for card in rows.values() if card.root in active]
    if not targets:
        return
    if batch_timer:
        win.after_cancel(batch_timer)
        batch_timer=None
    queue.clear()
    def countdown(seconds):
        global exit_timer
        if seconds:
            exit_timer=win.after(1000,countdown,seconds-1)
            status(f"{seconds} 秒后关闭全部 {len(targets)} 个运行实例（含筛选外）。未完成的任务可能中断。")
            update_rows()
        else:
            exit_timer=None
            close_targets(targets)
    countdown(3)


def tick():
    if win.state()!="iconic":
        scan()
    win.after(4000,tick)

def ensure_editor():
    global editor_box
    if editor_box is None:
        editor_box=build_editor()
        editor_box.place(relx=1,y=0,relwidth=1,relheight=1)

def recolor(widget,colors):
    if isinstance(widget,button):
        widget.base=widget.master["bg"]
        widget.configure(bg=widget.base,activebackground=widget.base)
        widget.render()
        return
    if isinstance(widget,(tk.Frame,tk.Canvas,tk.Label,tk.Entry,tk.Text,tk.Listbox)):
        updates={}
        for k in ("background","foreground","insertbackground","highlightbackground","highlightcolor","selectbackground","selectforeground"):
            if k in widget.keys() and widget[k] in colors:
                updates[k]=colors[widget[k]]
        if updates:
            widget.configure(**updates)
    for child in widget.winfo_children():
        recolor(child,colors)


def appearance(dark):
    global paper,ink,accent,muted,palette
    previous=globals().get("palette")
    if previous is not None and ui.DARK==dark:
        return
    background=ui.BG
    palette=DARK if dark else LIGHT
    paper=ui.PAPER=palette["paper"]
    ui.BG="#15263f" if dark else "#e8f1ff"
    ink=ui.INK=palette["ink"]
    accent=ui.ACCENT=palette["accent"]
    muted=ui.MUTED=palette["muted"]
    ui.DARK=dark
    win.configure(bg=ui.BG)
    value=ctypes.c_int(dark)
    hwnd=ctypes.windll.user32.GetParent(win.winfo_id())
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(value),ctypes.sizeof(value))
    style=ttk.Style(win)
    style.layout("Settings.TNotebook",[("null",{"sticky":"nswe"})])
    element="DarkSelector" if dark else "LightSelector"
    if element not in style.element_names():
        def tile(color):
            return ui.svg(76,33,ui.rounded(76,33,9,color))
        images=(tile(ui.BG),tile("#4358ce"),tile(palette["hover"]))
        setattr(win,element,images)
        style.element_create(element,"image",images[0],("selected",images[1]),("active",images[2]),
                             border=px(10),sticky="nswe")
    style.layout("Settings.TNotebook.Tab",[(element,{"sticky":"nswe","children":[
        ("Notebook.padding",{"sticky":"nswe","children":[("Notebook.focus",{"children":[
            ("Notebook.label",{"sticky":"nswe"})]})]})]})])
    style.configure("Settings.TNotebook",background=paper,borderwidth=0,tabmargins=0)
    style.configure("Settings.TNotebook.Tab",font=font(13,True),padding=(px(18),px(3)),expand=0,
                    background=ui.BG,foreground=muted)
    style.map("Settings.TNotebook.Tab",expand=[("selected",0)],padding=[("selected",(px(18),px(3)))],
              foreground=[("selected","#ffffff")])
    style.configure("Settings.TEntry",fieldbackground=palette["field"],foreground=ink,insertcolor=ink,
                    bordercolor=palette["edge"],lightcolor=palette["field"],darkcolor=palette["field"],padding=px(3))
    style.configure("Settings.TCheckbutton",background=paper,foreground=ink,font=font(12),
                    indicatorbackground=palette["field"],indicatorforeground=accent)
    style.map("Settings.TCheckbutton",background=[("active",palette["hover"])])
    style.configure("Vertical.TScrollbar",background=palette["edge"],troughcolor=ui.BG,
                    bordercolor=ui.BG,lightcolor=ui.BG,darkcolor=ui.BG,arrowcolor=muted,width=px(12))
    style.configure("TCombobox",fieldbackground=palette["field"],background=paper,foreground=ink,
                    bordercolor=palette["edge"],lightcolor=paper,darkcolor=paper,arrowcolor=ink)
    style.map("TCombobox",fieldbackground=[("readonly",palette["field"])],foreground=[("readonly",ink)])
    for key,color in (("background",palette["field"]),("foreground",ink),("selectBackground","#4157c4"),
                      ("selectForeground","white")):
        win.option_add("*TCombobox*Listbox."+key,color)
    if previous:
        changes={previous[k]:palette[k] for k in ("paper","ink","accent","muted","alert","field","edge","hover")}
        changes[background]=ui.BG
        if editor_box:
            recolor(editor_box,changes)
        if sheet and sheet!=editor_box:
            recolor(sheet,changes)


def tab_focus(e):
    if sheet is None:
        return home.tab(e)
    target=e.widget
    for _ in range(64):
        target=target.tk_focusPrev() if e.state & 1 else target.tk_focusNext()
        if not target or target==e.widget:
            break
        if str(target).startswith(str(sheet)+"."):
            target.focus_set()
            break
    return "break"


def wheel_scroll(e):
    if sheet is None:
        home.scroll(-int(e.delta/120))
    elif hasattr(sheet,"area") and e.widget.winfo_class() not in ("TCombobox","Listbox"):
        sheet.area.yview_scroll(-int(e.delta/120),"units")


editor_box=None


def warm(size,dark,done):
    key=(home.layout_generation,dark)
    job=warm_jobs.get(dark)
    if job:
        job.cancel()
    job=warm_jobs[dark]=paint_pool.submit(frost.surfaces,*size,ui.SCALE,dark)
    def apply(value):
        if key==(home.layout_generation,dark) and job is warm_jobs.get(dark):
            done(value)
    receive(job,apply)

def shutdown():
    global stopping
    stopping=True
    for token in win.tk.splitlist(win.tk.call('after','info')):
        win.after_cancel(token)
    for worker in workers:
        worker.shutdown(wait=False,cancel_futures=True)
    win.destroy()

def main():
    global win,logo,home,pool,launch_pool,monitor_pool,network_pool,preview_pool,paint_pool,workers,warm_jobs
    ctypes.windll.user32.SetProcessDPIAware()
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Co-exdoC.Launcher")
    win = tk.Tk()
    win.withdraw()
    win.attributes("-alpha",0.0)
    win.title("Co-exdoC   ·   多开管理器")
    ui.setup(win)
    logo = load_logo()

    win.geometry(f"{px(990)}x{px(564)}")
    win.minsize(px(865),px(422))
    win.configure(bg=ui.BG)
    pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="direct")
    launch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="start")
    monitor_pool=ThreadPoolExecutor(1,"process")
    network_pool=ThreadPoolExecutor(2,"models")
    preview_pool=ThreadPoolExecutor(1,"preview")
    paint_pool=ThreadPoolExecutor(1,"paint")
    workers=(pool,launch_pool,monitor_pool,network_pool,preview_pool,paint_pool)
    warm_jobs={}
    ttk.Style(win).theme_use("clam")
    appearance(initial_theme())
    home=Deck(win,logo,{"preview":view_link,"import":import_cards,"new":edit_profile,
              "edit":edit_profile,"open":open_one,"all":open_all,"refresh":lambda:refresh(True),
              "quit":close_one,"quit_all":close_all,
              "theme":appearance,"warm":warm},ui.DARK)
    home.pack(fill="both",expand=True)
    win.bind("<Tab>",tab_focus)
    win.bind("<Shift-Tab>",tab_focus)
    win.bind("<MouseWheel>",wheel_scroll)
    win.bind("<Escape>",lambda e:close_sheet() if sheet else None)
    win.bind("<Control-Return>",lambda e:sheet.save() if sheet and hasattr(sheet,"save") else None)
    win.bind("<F5>",lambda e:refresh(True))
    win.bind("<Control-k>",lambda e:home.focus_search() if not sheet else None)
    win.bind("<Control-n>",lambda e:edit_profile() if not sheet else None)
    win.bind("<Control-t>",lambda e:home.toggle(False) if not sheet else None)
    for index in range(3):
        win.bind(f"<Control-Key-{index+1}>",lambda e,n=index:editor_box.tuning.book.select(n)
                 if sheet and sheet is editor_box and editor_box.tuning.book.tab(n,"state")=="normal" else None)
    update_rows()
    home.begin(px(990),px(564))
    status("正在加载实例和检查进程…")
    win.protocol("WM_DELETE_WINDOW",request_exit)
    win.deiconify()
    win.update_idletasks()
    win.attributes("-alpha",1.0)
    refresh()
    scan()
    model_source()
    win.after(250,ensure_editor)
    win.after(4000,tick)
    win.mainloop()


if __name__=="__main__":
    main()

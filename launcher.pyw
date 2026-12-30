import ctypes
import struct
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from concurrent.futures import ThreadPoolExecutor

import direct as core
from operations import LaunchPlan, enabled
from parameters import Parameters, InvalidField
import studio
from draft import Selection
import frost
from deck import Deck, initial_theme, switch_image, LIGHT, DARK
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
runtimes={}
scan_generation=0
last_scan='尚未成功扫描'
exit_timer = None
plan=LaunchPlan()
queue=plan.waiting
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
    if stopping or job.cancelled() or (owner is not None and not owner.winfo_exists()):
        return
    owner=owner or win
    if not job.done():
        win.after(25,receive,job,ok,fail,owner)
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
        info=runtimes.get(card.root)
        stage=("关闭中" if card.id in closing else "准备中" if card.id in pending else "等待中" if card.id in queue else
               "不可用" if card.error else "未核对" if scan_stale else "未启动" if not pid else
               "未核对" if not info or info.revision is None else "待重启" if card.revision!=info.revision else
               "运行中" if info.backend else "待确认")

        data.append((card,index,pid,stage))
    exit_title="撤销关闭" if exit_timer else "关闭中" if closing else "全部关闭"
    home.runtimes=runtimes
    home.permissions={card.id:permit(card) for card in rows.values()}
    home.update_data(data,bool(queue) and not (exit_timer or closing),not (pending or scan_stale or closing or exit_timer) and any(row[-1]=="未启动" for row in data),
                     exit_title,not scan_stale and not pending and not closing and (bool(exit_timer) or any(row[2] for row in data)))

def scan(force=False):
    global scan_job,scan_generation
    if not force and scan_job and not scan_job.done():
        return
    scan_generation+=1
    epoch=scan_generation
    observed={c.id:c.revision for c in rows.values() if not c.error}
    def apply(result):
        global active,runtimes,scan_stale,last_scan
        if epoch!=scan_generation:
            return
        current,revisions=result
        last_scan=time.strftime("%H:%M:%S")
        changed=scan_stale or runtimes!=current
        scan_stale=False
        runtimes=current
        active={root:info.pid for root,info in current.items()}
        if changed:
            update_rows()
        if any(revisions.get(k)!=v for k,v in observed.items()) or set(revisions)!=set(rows):
            refresh()
    def failed(exc):
        global scan_stale
        if epoch==scan_generation:
            scan_stale=True
            update_rows()
            status("进程扫描失败，上次成功："+last_scan+"。请刷新。",True)
    scan_job=monitor_pool.submit(core.observe,list(rows.values()))
    receive(scan_job,apply,failed)

def refresh(manual=False,focus=None):
    global reload_id
    reload_id+=1
    version=reload_id
    def apply(cards):
        if reload_id!=version:
            return
        rows.clear()
        rows.update((card.id,card) for card in cards)
        update_rows()
        if focus and not sheet and focus in rows and not home.locate(focus):
            home.reveal_id=focus
            status("实例已保存，当前筛选隐藏了它。点击「定位实例」查看。")

        if home.message.startswith("正在加载实例"):
            status()
        if manual:
            status("已刷新本地配置")
        scan(True)
    receive(pool.submit(core.read_cards),apply)

def list_dialog(title,lines,action=None,apply=None):
    box=tk.Toplevel(win,bg=paper)
    box.title(title)
    box.transient(win)
    box.geometry(f"{px(680)}x{px(365)}")
    footer=tk.Frame(box,bg=paper)
    footer.pack(side="bottom",fill="x",padx=px(14),pady=px(10))
    button(footer,"返回",box.destroy).pack(side="right")
    content=tk.Frame(box,bg=paper)
    content.pack(fill="both",expand=True,padx=px(14),pady=px(14))
    choices=tk.Listbox(content,font=font(),exportselection=False,bg=palette["field"],fg=ink,
                       selectbackground="#4358ce",selectforeground="white",activestyle="none")
    vertical=ttk.Scrollbar(content,command=choices.yview)
    horizontal=ttk.Scrollbar(content,orient="horizontal",command=choices.xview)
    choices.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
    horizontal.pack(side="bottom",fill="x")
    vertical.pack(side="right",fill="y")
    choices.pack(fill="both",expand=True)
    if lines:
        choices.insert("end",*lines)
        choices.selection_set(0)
        choices.activate(0)
    def submit(event=None):
        if choices.curselection():
            index=choices.curselection()[0]
            box.destroy()
            apply(index)
    if action:
        button(footer,action,submit,True).pack(side="right",padx=px(8))
        choices.bind("<Return>",submit)
    box.bind("<Escape>",lambda _:box.destroy())
    box.grab_set()
    choices.focus_set()


def import_cards():
    status("正在检查 CC Switch 卡片…")
    def preview(items):
        if sheet:
            status("已取消导入预览，请在首页重新选择导入。")
            return
        count=sum(not i.reason for i in items)
        lines=[f"{i.reason or '可导入'}  ·  {i.name}  ·  {i.ident}" for i in sorted(items,key=lambda item:item.reason)]
        title=f"CC Switch · 可导入 {count} / 共 {len(items)} 项 · 包含密钥和额外请求头"
        def completed(added):
            refresh()
            status(f"已新增 {added} 个实例，保留或跳过 {len(items)-added} 项。")
        def commit(_):
            receive(pool.submit(core.import_cc,items),completed)
        status(title)
        list_dialog(title,lines or ["没有可检查的第三方实例"],f"导入 {count} 项" if count else None,commit)
    receive(pool.submit(core.preview_import),preview)


def archive_card(card,restore=False):
    if not restore:
        if card.id in pending or card.id in closing or card.id in queue or active.get(card.root):
            status("请等待操作完成并退出实例后再归档。",True)
            return
        if not messagebox.askokcancel("归档实例",f"将隐藏 {card.name}，保留配置、目录和会话。可从首页「归档」恢复。",parent=win):
            return
    def done(_):
        refresh(focus=card.id if restore else None)
        status("已恢复原实例。" if restore else "已归档。配置和会话保留在本机。")
    receive(pool.submit(core.archive,card,restore),done)


def archives():
    def show(cards):
        if not sheet:
            lines=[f"{c.name} · {c.host} · {c.id}" for c in cards]
            list_dialog("已归档的实例",lines or ["暂无已归档实例"],"恢复所选实例" if cards else None,
                        lambda i:archive_card(cards[i],True))
    receive(pool.submit(core.read_cards,archived=True),show)


def check_environment():
    status("正在检查桌面程序、离线模型和退出助手…")
    def checked(result):
        exe,templates=result
        helper=Path(core.__file__).with_name("quit-instance.ps1").is_file()
        status(f"已找到 {exe.name}，本机模板 {len(templates)} 个，退出助手{'已安装' if helper else '缺失'}。未连接供应商。",
               not templates or not helper)
    receive(model_source(True),checked)


def popup(menu,key):
    if key not in home.actions:
        menu.destroy()
        return
    x,y,_,h,_=home.actions[key]
    try:
        menu.tk_popup(home.winfo_rootx()+px(x),home.winfo_rooty()+px(y+h),0)
    finally:
        menu.grab_release()


def row_menu(card):
    pid=active.get(card.root)
    info=runtimes.get(card.root)
    can_open,can_quit=permit(card)
    menu=tk.Menu(win,tearoff=False)
    def show():
        summary=f"{card.name}\n{card.host}\n实例 ID  {card.id}\n已保存 v{card.revision} · {card.model}"
        if pid:
            summary+=f"\nPID {pid} · 启动时 "+(f"v{info.revision} · {info.model}" if info and info.revision else "版本未核对")
        if card.error:
            summary+="\n"+card.error
        messagebox.showinfo("实例详情",summary,parent=win)
    menu.add_command(label="实例详情 · "+card.name,command=show)
    if not card.error:
        menu.add_command(label=("切回窗口" if pid else "启动直连") if can_open else "暂不可操作 · 请等待或刷新",
                         state="normal" if can_open else "disabled",command=lambda:open_one(card))
        menu.add_command(label="编辑实例",command=lambda:edit_profile(card))
        menu.add_command(label="复制为新实例",command=lambda:edit_profile(card,True))
    menu.add_separator()
    if pid:
        menu.add_command(label="关闭实例" if can_quit else "关闭不可用 · 请等待操作完成或刷新",
                         command=lambda:close_one(card,pid),state="normal" if can_quit else "disabled")
    else:
        menu.add_command(label="归档实例" if can_open or card.error else "归档不可用 · 请等待操作完成或刷新",
                         command=lambda:archive_card(card),state="normal" if can_open or card.error else "disabled")
    popup(menu,"more"+card.id)


def keyboard_list():
    if sheet:
        return
    current=list(home.visible)
    def choose(i):
        card=current[i][0]
        if not home.locate(card.id):
            status("列表已经变化，请重新选择。",True)
            return
        row_menu(rows[card.id])
    lines=[f"{c.name} · {c.host} · {c.model} · {stage} · {c.id}" for c,_,_,stage in current]
    list_dialog("当前结果 · 选择实例后打开操作菜单",lines or ["没有匹配的实例"],"实例操作" if lines else None,choose)


def options():
    menu=tk.Menu(win,tearoff=False)
    menu.add_command(label="键盘实例列表    F6",command=keyboard_list)
    menu.add_command(label="环境检查",command=check_environment)
    menu.add_command(label="切换为"+("浅色" if home.dark else "深色")+"    Ctrl+T",command=lambda:home.toggle(False))
    menu.add_command(label="关闭霜纹" if home.frost_on else "开启霜纹",command=home.toggle_frost)
    popup(menu,"options")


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
    # Unmap first. Focus, list navigation and form cleanup must never leave a
    # visible sheet whose callbacks already think we are on the home screen.
    previous.place_forget()
    sheet=None
    if previous is editor_box:
        previous.dismiss()
    else:
        if hasattr(previous,"stop_read"):
            previous.stop_read()
        previous.destroy()
    home.focus_set()
    if previous is editor_box and home.row_id and not saved:
        home.locate(home.row_id)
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
        box.place(x=0,y=0,relwidth=1,relheight=1,height=-px(44) if strip.winfo_manager() else 0)
        strip.lift()

    aside=tk.Frame(box,bg=ui.BG)
    side=.27 if form else .34
    aside.place(x=0,y=0,relwidth=side,relheight=1)
    button(aside,"返回实例",close_sheet,kind="quiet").pack(anchor="w",padx=px(11),pady=px(14))
    brief=tk.Frame(aside,bg=ui.BG)
    brief.pack(fill="x",padx=px(19),pady=px(2 if form else 32))
    if not form:
        ui.picture(brief,logo).pack(anchor="w",pady=(0,px(14)))
    box.heading=label(brief,"模型库" if form else "本地会话",16 if form else 19,ink,True)
    box.heading.pack(fill="x")
    box.summary=label(brief,"" if form else "预览提问与答复。未标注阶段的旧消息可能包含进度，请先核对再复制。",13,muted,wraplength=px(218),justify="left")
    box.summary.pack(anchor="w",pady=(px(4),px(13)))
    hint="凭据由 Windows 加密保存" if form else "不会上传或自动发送会话"
    label(aside,hint,12,muted).pack(side="bottom",anchor="w",padx=px(30),pady=px(25))
    box.aside=aside
    stage=tk.Frame(box,bg=paper)
    stage.place(relx=side,y=0,relheight=1,relwidth=1-side)
    panel=tk.Frame(stage,bg=paper)
    panel.pack(fill="both",expand=True,padx=px(28),pady=px(15 if form else 24))
    header=tk.Frame(panel,bg=paper)
    header.pack(fill="x",pady=(0,px(4)))
    if form:
        box.mark=ui.picture(header,studio.emblem())
        box.mark.pack(side="left",padx=(0,px(12)))
    box.title=label(header,title,20,ink,True)
    box.title.pack(side="left")
    if form:
        box.counter=label(header,"",12,accent,True)
        box.counter.pack(side="right")
    if not form:
        box.focus_set()
    return box,panel

def edit_profile(card=None,duplicate=False):
    global sheet
    if sheet:
        return
    ensure_editor()
    box=sheet=editor_box
    if box.colors is not palette:
        style_editor(box)
    box.place_configure(x=0,y=0,relx=0,relwidth=1,relheight=1,height=-px(44) if strip.winfo_manager() else 0)
    box.lift()
    strip.lift()
    if not card:
        box.begin(None,False,{},0)
        return
    epoch=box.session
    box.loading=True
    box.busy("正在读取实例，可按 Esc 返回")
    def loaded(result):
        if sheet is box and epoch==box.session:
            box.begin(card,duplicate,*result)
    def failed(exc):
        if sheet is box and epoch==box.session:
            close_sheet(saved=True)
            status(friendly(exc),True)
    box.read_job=pool.submit(core.profile,card.id)
    receive(box.read_job,loaded,failed,box)


def build_editor():
    import json
    box,panel=dialog("新建实例",form=True)
    box.colors=palette
    box.side_bg=ui.BG
    card=None
    old,settings,headers,models={},{},{},{}
    rev=0
    editing=False
    box.saving=box.loading=False
    box.read_job=None
    box.session=0
    selection=Selection()
    box.selection=selection
    box.network=None
    syncing=False
    subtitle=label(panel,"",12,muted,wraplength=px(562),justify="left")
    subtitle.pack(fill="x")

    def make_default(slug):
        if slug in selected_ids():
            select_models([slug]+[s for s in selected_ids() if s!=slug])
            tuning.mark_default()
    actions=tk.Frame(panel,bg=paper)
    actions.pack(side="bottom",fill="x",pady=(px(10),0))
    tk.Frame(panel,bg=ui.LINE,height=1).pack(side="bottom",fill="x")
    error=label(actions,"",12,palette["alert"],wraplength=px(295),justify="left")
    error.pack(side="left",fill="x",expand=True)
    shortcut=label(actions,"Ctrl + Enter  保存",12,muted)
    shortcut.place(x=0,rely=.5,anchor="w")
    def feedback(text):
        if text:
            shortcut.place_forget()
        else:
            shortcut.place(x=0,rely=.5,anchor="w")
        error.configure(text=text)
    box.feedback=feedback
    overlay=label(box,"",15,ink,True)
    def busy(text):
        if text:
            overlay.configure(text=text,anchor="center",takefocus=True)
            overlay.place(x=0,y=0,relwidth=1,relheight=1)
            overlay.lift()
            overlay.focus_set()
        else:
            overlay.place_forget()
    box.busy=busy
    tuning=Parameters(box,panel,label,make_default)
    box.tuning=tuning
    connection_tip=tk.StringVar(box)
    def show_tip(*args):
        tips=(connection_tip.get(),"在左侧切换模型，已调整的参数会保留到统一保存。",
              "以下设置应用于所有模型，单个模型的上下文设置优先。")
        subtitle.configure(text=tips[tuning.book.index("current")])
    tuning.book.bind("<<NotebookTabChanged>>",show_tip,add="+")
    connection_tip.trace_add("write",show_tip)
    form=tuning.base
    values={}
    fields={}
    def field(key,caption,initial="",choices=None,secret=False):
        row=len(values)
        group=tuning.cell(form,row//2,row%2,caption)
        var=values[key]=tk.StringVar(box,value=initial)
        if choices is not None:
            w=ttk.Combobox(group,textvariable=var,width=1,font=font(),values=choices,style="Settings.TCombobox")
        else:
            w=ttk.Entry(group,textvariable=var,width=1,font=font(),style="Settings.TEntry",
                        show="●" if secret else "",exportselection=False)
        w.pack(side="left",fill="x",expand=True)
        fields[key]=w
        return w
    name=field("name","实例名称")
    field("url","接口地址  /  Base URL")
    key_field=field("key","API Key",secret=True)
    field("header","额外请求头  /  JSON · 可选",secret=True)
    model=field("model","默认模型",choices=[])
    extra=field("extra","其他模型  /  逗号分隔")
    box.values=values
    def on_wheel(event):
        wheel_scroll(event)
        return "break"
    for combo in [model,tuning.target,*tuning.inputs.values()]:
        if isinstance(combo,ttk.Combobox):
            combo.bind("<MouseWheel>",on_wheel)
    hint=label(form,"",12,muted,wraplength=px(505),justify="left")
    hint.grid(row=3,column=0,columnspan=2,sticky="w",pady=(0,px(10)))
    box.route=studio.Route(form,values)
    box.route.grid(row=4,column=0,columnspan=2,sticky="ew")

    offered=[]
    shown=[]
    request_id=0
    remote=False
    keyword=tk.StringVar(box)
    tools=tk.Frame(box.aside,bg=ui.BG)
    tools.pack(fill="both",expand=True,padx=px(15))
    search=ttk.Entry(tools,textvariable=keyword,font=font(),style="Settings.TEntry",width=1)
    search.pack(fill="x",pady=(0,px(12)))
    placeholder=tk.Label(search,text="搜索模型",font=font(12),fg=muted,bd=0)
    placeholder.configure(bg=palette["field"],cursor="xterm")
    placeholder.bind("<Button-1>",lambda e:search.focus_set())
    def search_hint(*args):
        if keyword.get() or search.focus_get()==search:
            placeholder.place_forget()
        else:
            placeholder.place(x=px(12),rely=.5,anchor="w")
    search.bind("<FocusIn>",search_hint)
    search.bind("<FocusOut>",search_hint)
    keyword.trace_add("write",search_hint)
    line=tk.Frame(tools,bg=ui.BG)
    line.pack(fill="both",expand=True)
    choices=studio.ModelList(line)
    scroll=ttk.Scrollbar(line,command=choices.yview,style="Slim.Vertical.TScrollbar")
    def scroll_models(first,last):
        scroll.set(first,last)
        if float(last)-float(first)<.999:
            if not scroll.winfo_manager():
                scroll.pack(side="right",fill="y",before=choices)
        elif scroll.winfo_manager():
            scroll.pack_forget()
    choices.configure(yscrollcommand=scroll_models)
    choices.pack(side="left",fill="both",expand=True)
    box.choices=choices
    box.keyword=keyword
    box.shown=shown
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
        focus=choices.focus() or selection.focused
        shown[:]=items
        if items:
            selection.focused=focus if focus in items else items[0]
        choices.refresh(items,picked,selection.default,tuning.changes(),selection.focused if items else "",bool(args),tuning.current)
        box.heading.configure(text="模型库    "+str(len(items))+" / "+str(len(options)))
        box.counter.configure(text=f"已启用  {len(picked)}  个模型")
        box.summary.configure(text=("供应商目录" if remote else "本机模板")+"  ·  ★ 默认   • 已改" if items else "无匹配，可手填模型 ID")
    def choose(event):
        mouse=event.type==tk.EventType.ButtonPress
        if not shown:
            return "break"
        slug=choices.identify_row(event.y) if mouse else choices.focus()
        if slug not in shown:
            return "break"
        selection.focused=slug
        choices.focus(slug)
        choices.selection_set(slug)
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
        if picked!=selection.enabled:
            select_models(picked)
        if browse:
            if tuning.current!=slug:
                tuning.switch(slug)
            tuning.book.select(1)
        return "break"
    choices.bind("<Button-1>",choose)
    choices.bind("<space>",choose)
    choices.bind("<Return>",choose)
    choices.bind("<ButtonRelease-1>",lambda e:"break")
    def focus_changed(event):
        if choices.focus() in shown and selection.focused!=choices.focus():
            selection.focused=choices.focus()
            show_choices()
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
    tuning.book.bind("<<NotebookTabChanged>>",lambda _:show_choices(),add="+")

    def invalidate(*args):
        nonlocal request_id
        if sheet is not box:
            return
        request_id+=1
        if box.network:
            box.network.cancel()
        fetch.set_action("获取模型")
        if remote:
            use_models(list(models),False)
            connection_tip.set("连接信息已更改，请重新获取或手动填写模型。")
    def fetch_list():
        nonlocal request_id
        try:
            credentials=core.connection_fields({k:v.get().strip() for k,v in values.items()},old)
        except json.JSONDecodeError:
            feedback("额外请求头需要 JSON 对象。")
            return
        except core.Problem as exc:
            feedback(str(exc))
            return
        request_id+=1
        which=request_id
        fetch.set_action("获取中",True)
        feedback("")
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
                feedback(friendly(exc))
        box.network=network_pool.submit(core.fetch_models,*credentials)
        receive(box.network,completed,failed,box)
    fetch=button(key_field.master,"获取模型",fetch_list,kind="tint",small=True)
    fetch.pack(side="right",padx=(px(6),0))
    for k in ("url","key","header"):
        values[k].trace_add("write",invalidate)
    def save(exiting=False):
        if box.saving or box.loading or sheet is not box:
            return
        data={k:v.get().strip() for k,v in values.items()}
        if not data["name"] or not data["model"]:
            tuning.book.select(0)
            box.after_idle(tuning.focus_field,name if not data["name"] else model)
            feedback("请输入实例名称。" if not data["name"] else "请选择或输入默认模型。")
            return
        try:
            try:
                url,key,header=core.connection_fields(data,old)
            except (core.Problem,json.JSONDecodeError) as exc:
                tuning.book.select(0)
                field_key="header" if isinstance(exc,json.JSONDecodeError) or "请求头" in str(exc) else "key" if "Key" in str(exc) else "url"
                box.after_idle(tuning.focus_field,fields[field_key])
                raise
            changed=old.get("url","").rstrip("/")!=url
            ids=selected_ids()
            if not ids or not data["model"]:
                tuning.book.select(0)
                raise core.Problem("请先选择一个默认模型。")
            selected,cfg,transport,websockets=tuning.result(ids,settings)
            extensions={k:v for k,v in old.get("transport",{}).items() if k not in core.TRANSPORT}
            record=dict(old,name=data["name"],url=url,key=key,headers=header,model=data["model"],
                        models=selected,settings=cfg,transport={**extensions,**transport},websockets=websockets)
            core.validate(record)
            if editing and changed and not messagebox.askokcancel("更改接口",
                "此实例保留原会话。继续旧对话时，新供应商可能收到历史内容。如需隔离，请取消并复制实例。",parent=box):
                return
            job=pool.submit(core.save_profile,record,card.id if editing else None,rev)

        except InvalidField as exc:
            tuning.book.select(1 if exc.slug else 2)
            if exc.slug:
                tuning.switch(exc.slug)
            feedback(str(exc))
            box.after_idle(tuning.focus_field,tuning.inputs[exc.key])
            return
        except json.JSONDecodeError:
            feedback("请求头 JSON 格式不正确。")
            return
        except Exception as exc:
            feedback(friendly(exc))
            return
        box.saving=True
        busy("正在保存实例…")
        epoch=box.session
        def failed(exc):
            if epoch==box.session and sheet is box:
                box.saving=False
                busy("")
                feedback(friendly(exc))
                if "实例名" in str(exc):
                    tuning.book.select(0)
                    box.after_idle(tuning.focus_field,name)
        def saved(ident):
            if epoch!=box.session or sheet is not box:
                return
            box.saving=False
            close_sheet(saved=True)
            if exiting:
                shutdown()
                return
            refresh(focus=ident)
            status(("已保存。请先保存工作，再关闭并重新启动此实例。" if card.root in active else "已保存，下次启动时应用。") if editing else "已创建独立实例。点击「启动直连」即可打开。")
        receive(job,saved,failed,box)
    submit=button(actions,"保存配置",save,True)
    submit.pack(side="right")
    button(actions,"取消",close_sheet).pack(side="right",padx=px(8))
    box.save=save

    values["model"].trace_add("write",selection_changed)
    values["extra"].trace_add("write",selection_changed)
    def snapshot():
        return ({k:v.get() for k,v in values.items() if k not in ("key","header")},tuning.snapshot())
    def dirty():
        return not box.loading and bool(values["key"].get() or values["header"].get() or snapshot()!=box.saved_state)
    box.dirty=dirty
    retry=button(actions,"重试目录",lambda:load_templates(True),small=True)
    def dismiss():
        nonlocal old,headers,models,request_id
        box.session+=1
        box.loading=False
        if box.read_job:
            box.read_job.cancel()
            box.read_job=None
        request_id+=1
        if box.network:
            box.network.cancel()
            box.network=None
        old,headers,models={},{},{}
        values["key"].set("")
        values["header"].set("")
        busy("")

    def reset():
        # Only rebuild the controls when starting a new draft. The previous
        # save has already committed by the time dismiss() is called.
        dismiss()
        retry.pack_forget()
        selection.replace([])
        selection.touched=False
        selection.focused=""
        use_models([],False)
        shown.clear()
        choices.reset()
        for var in values.values():
            var.set("")
        feedback("")
    def load_templates(force=False):
        epoch=box.session
        retry.pack_forget()
        def failed(exc):
            if epoch!=box.session or sheet is not box:
                return
            feedback("本机模板不可用。可手填模型并保存，启动前需恢复客户端。")
            retry.pack(side="right",padx=px(4))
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
                feedback("")
        receive(model_source(force),ready,failed,box)
    def begin(selected,duplicate,data,revision):
        nonlocal old,headers,models,card,settings,editing,rev
        reset()
        card,old,rev=selected,data,revision
        editing=bool(card and not duplicate)
        box.title.configure(text=("编辑 · "+ui.fit(card.name,font(21,True),px(385))) if editing else "复制为新实例" if duplicate else "新建实例")
        connection_tip.set("完整退出此实例并重新启动后应用更改。" if editing else
                          "沿用接口和凭据，使用独立的空白会话库。" if duplicate else "本机模板仅供参考。可手填模型 ID 或向供应商获取。")
        if old and core.extensions(old):
            connection_tip.set("含未识别的扩展项，保存时保留，启动时仅使用支持的字段。")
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
    box.dismiss=dismiss
    box.begin=begin
    return box

def view_link():
    from tkinter.scrolledtext import ScrolledText
    from threading import Event
    from conversation import preview
    box,panel=dialog("读取本地会话链接")
    line=tk.Frame(panel,bg=paper)
    line.pack(fill="x",pady=px(10))
    link=tk.StringVar(box)
    address=tk.Entry(line,textvariable=link,font=font(),bg=palette["field"],fg=ink,insertbackground=ink)
    address.pack(side="left",fill="x",expand=True,ipady=px(5))
    info=label(panel,"粘贴会话链接或 ID。读取和复制均不会自动发送。",12,muted,wraplength=px(490),justify="left")
    info.pack(fill="x")
    footer=tk.Frame(panel,bg=paper)
    footer.pack(side="bottom",fill="x")
    feedback=label(panel,"",12,muted)
    feedback.pack(side="bottom",fill="x",pady=px(4))
    output=ScrolledText(panel,bg=palette["field"],fg=ink,insertbackground=ink,height=14,width=50,font=font(),
                        wrap="word",state="disabled",padx=px(9),pady=px(8),exportselection=False)
    output.pack(fill="both",expand=True,pady=px(8))
    current=None
    result=None
    pages=[]
    index=0
    job=None
    def replace(text):
        output.configure(state="normal")
        output.delete("1.0","end")
        output.insert("1.0",text)
        output.yview_moveto(0)
        output.configure(state="disabled")
    def clear(*args):
        nonlocal current,result
        if current:
            current.set()
            job.cancel()
        pages.clear()
        result=current=None
        replace("")
        reader.set_action("读取")
        feedback.configure(text="")
        info.configure(text="请读取当前链接。",fg=muted)
        for b in (older,newer,copy):
            b.set_action(b["text"],True)
    box.stop_read=clear
    def page(n):
        nonlocal index
        index=n
        end,part,total,offset,size=pages[n]
        replace(result.section(end,offset,size))
        start=max(1,end-4)
        extra=f" · 第 {part}/{total} 段" if total>1 else ""
        info.configure(text=f"{result.source} · {result.ident[:8]} · 第 {start}–{end} / {len(result.turns)} 轮{extra}"+
                       f" · 检查 {result.checked} 个来源，跳过 {result.skipped} 个索引 "+"；".join(sorted(result.warnings)),fg=accent)
        older.set_action("更早",index==0)
        newer.set_action("更新",index==len(pages)-1)
        selection()
    def load(*args):
        nonlocal current,job
        clear()
        current=token=Event()
        info.configure(text="正在读取本地会话…")
        reader.set_action("读取",True)
        def rendered(value):
            nonlocal result
            if token is current and value:
                reader.set_action("读取")
                result=value
                pages.extend(value.sections())
                page(len(pages)-1)
        def failed(exc):
            if token is current:
                reader.set_action("读取")
                info.configure(text=friendly(exc),fg=palette["alert"])
        job=preview_pool.submit(preview,link.get(),token)
        receive(job,rendered,failed,box)
    def selection(*args):
        chosen=bool(result and output.tag_ranges("sel"))
        copy.set_action("复制选中文字",not chosen)
        if result:
            count=len(output.get("sel.first","sel.last")) if chosen else 0
            feedback.configure(text=f"{result.source} · 已选 {count} 字，请先检查敏感信息。")
    def copy_selection():
        if result and output.tag_ranges("sel"):
            text=output.get("sel.first","sel.last")
            win.clipboard_clear()
            win.clipboard_append(text)
            feedback.configure(text=f"已从 {result.source} 复制 {len(text)} 字。请确认后再发送。")
    reader=button(line,"读取",load,True)
    reader.pack(side="right",padx=(px(8),0),before=address)
    older=button(footer,"更早",lambda:page(index-1))
    newer=button(footer,"更新",lambda:page(index+1))
    copy=button(footer,"复制选中文字",copy_selection,True)
    older.pack(side="left")
    newer.pack(side="left",padx=px(6))
    copy.pack(side="right")
    for b in (older,newer,copy):
        b.set_action(b["text"],True)
    link.trace_add("write",clear)
    output.bind("<<Selection>>",selection)
    address.bind("<Return>",load)
    address.focus_set()

def start_card(card,source):
    entry=core.read_cards(card.id)
    if entry[0] != card:
        raise core.Problem("本地配置已更改，请刷新后再启动。")
    pid = core.running().get(card.root)
    if pid:
        result=core.focus(pid)
        if result is True:
            return "窗口已前置"
        if result is False:
            raise core.Problem("窗口仍在后台，请从任务栏定位。")
    exe=source.result()[0]
    if stopping:
        raise core.Problem("管理器正在退出。")
    proc=core.launch(entry,exe,activate=bool(pid))
    deadline=time.monotonic()+12
    while not stopping and time.monotonic()<deadline:
        time.sleep(.35)
        main=core.running().get(card.root)
        if main:
            try:
                if pid:
                    if core.focus(main) is True:
                        return "窗口已前置"
                elif core.has_backend(core.psutil.Process(main)):
                    return "进程已启动，已检测到后台"
            except core.psutil.NoSuchProcess:
                continue
        if not main and proc.poll() is not None:
            break
    raise core.Problem("后台或窗口状态待确认，请查看任务栏。")

batch_timer=None
resume_queue=False
close_results=[]
scan_stale=False


def permit(card):
    return enabled(card,active.get(card.root),pending,closing,queue,bool(exit_timer),scan_stale)


def ribbon(text="",actions=()):
    for child in strip.winfo_children():
        child.destroy()
    if text:
        strip.pack(side="bottom",fill="x",before=home)
        for title,fn in reversed(actions):
            button(strip,title,fn,small=True).pack(side="right",padx=px(4),pady=px(5))
        label(strip,text,12,ink,True).pack(side="left",padx=px(14))
        strip.lift()
    else:
        strip.pack_forget()
    if sheet:
        sheet.place_configure(height=-px(44) if text else 0)


def details():
    history=[name+" · "+out for name,out in plan.results.values()]+close_results
    if history:
        box=tk.Toplevel(win)
        box.title("操作记录")
        from tkinter.scrolledtext import ScrolledText
        view=ScrolledText(box,width=64,height=14,font=font(13),wrap="word",padx=12,pady=12)
        view.pack(fill="both",expand=True)
        view.insert("1.0","\n".join(history))
        view.configure(state="disabled")


def summary():
    if exit_timer or closing:
        return
    acts=[]
    if queue:
        first=next(iter(queue.values()))
        seconds=max(0,int(plan.due-time.monotonic()+.99))
        reason="已暂停" if plan.paused else ("上一个实例正在启动" if plan.in_flight else f"错峰启动 · {seconds} 秒")
        text=f"{reason}   剩余 {len(queue)}   下一项 {ui.fit(first.name,font(12,True),px(150))}"
        acts=[("继续" if plan.paused else "暂停",pause_queue),("跳过",skip_next),("取消队列",cancel_queue)]
    elif plan.in_flight:
        text="正在检查启动进程…"
    elif plan.results or close_results:
        text=f"已记录 {len(plan.results)+len(close_results)} 项结果 · 启动失败 {len(plan.failed)} 项"
        if plan.failed:
            acts.append(("重试失败项",retry_failed))
        acts.append(("收起",lambda:ribbon()))
    else:
        ribbon()
        return
    if plan.results or close_results:
        acts.insert(0,("详情",details))
    ribbon(text,acts)


def open_one(card,batch=False):
    if card.error:
        messagebox.showinfo(card.name,card.error,parent=win)
        return
    if not permit(card)[0]:
        status("该实例暂时不可操作，请等待当前批次完成或刷新状态。",True)
        return
    if batch:
        plan.in_flight=card.id
    pending.add(card.id)
    switching=bool(active.get(card.root))
    status(("正在定位 " if switching else "正在启动 ")+card.name)
    update_rows()
    def finish(message,failed=False):
        pending.discard(card.id)
        scan(True)
        if batch:
            plan.in_flight=""
            plan.record(card,message,failed)
            plan.due=time.monotonic()+3
            plan.remaining=3
            schedule()
        status(card.name+" · "+message,failed)
        update_rows()
    receive(launch_pool.submit(start_card,card,model_source()),
            lambda result:finish(result or "已检测到后台"),lambda exc:finish(friendly(exc),True))
    if batch:
        summary()


def stop_timer():
    global batch_timer
    if batch_timer:
        win.after_cancel(batch_timer)
        batch_timer=None


def schedule():
    global batch_timer
    stop_timer()
    summary()
    if queue and not (plan.paused or plan.in_flight or closing or exit_timer or stopping):
        delay=min(1000,max(1,round((plan.due-time.monotonic())*1000)))
        batch_timer=win.after(delay,next_one)


def pause_queue():
    if plan.paused:
        plan.resume(time.monotonic())
    else:
        plan.pause(time.monotonic())
    schedule()


def skip_next():
    if queue:
        card=queue.pop(next(iter(queue)))
        plan.record(card,"已跳过")
    schedule()
    update_rows()


def cancel_queue():
    plan.cancel()
    schedule()
    update_rows()


def next_one():
    global batch_timer
    batch_timer=None
    if not queue or plan.paused or closing or exit_timer or stopping:
        return
    if time.monotonic()<plan.due:
        schedule()
        return
    ident=next(iter(queue))
    planned=queue[ident]
    card=rows.get(ident)
    if not card or card.error or card.root in active or scan_stale:
        plan.record(planned,"状态不可用或已经运行，未启动",not card or bool(card.error) or scan_stale)
        queue.pop(ident)
        schedule()
        update_rows()
        return
    if card.revision!=planned.revision:
        if not messagebox.askyesno("排队配置已更新",f"{card.name} 已由 v{planned.revision} 更新为 v{card.revision}。\n使用新版本启动？选择“否”跳过此项。",parent=win):
            skip_next()
            return
    queue.pop(ident)
    open_one(card,True)


def retry_failed():
    if queue or plan.in_flight or pending or closing or exit_timer:
        return
    retry=[c for c in plan.failed.values() if c.id in rows and not active.get(c.root)]
    if retry:
        plan.start(retry)
        update_rows()
        schedule()


def scope_menu(quit_mode=False):
    if exit_timer:
        undo_close()
        return
    if not quit_mode and queue:
        cancel_queue()
        return
    if closing or pending or scan_stale:
        status("请等待进程操作完成或刷新状态。",True)
        return
    options=[c for c in rows.values() if permit(c)[int(quit_mode)] and bool(active.get(c.root))==quit_mode]
    matching={c.id for c,*_ in home.visible}
    subset=[c for c in options if c.id in matching]
    action="关闭" if quit_mode else "启动"
    menu=tk.Menu(win,tearoff=False)
    for title,targets in [("当前结果",subset),("全部实例",options)]:
        hidden=sum(c.id not in matching for c in targets)
        batch=[(c,active.get(c.root),getattr(runtimes.get(c.root),'started',None)) for c in targets]
        menu.add_command(label=f"{action}{title} · {len(targets)} 个（隐藏 {hidden}）",
                         state="normal" if batch else "disabled",
                         command=lambda b=batch:confirm_scope(b,quit_mode))
    popup(menu,"quit_all" if quit_mode else "all")


def confirm_scope(batch,quit_mode):
    global exit_timer,resume_queue
    if not batch or closing or pending or exit_timer or stopping or scan_stale:
        return
    if not quit_mode:
        if not queue and not plan.in_flight:
            plan.start([card for card,_,_ in batch])
            update_rows()
            schedule()
        return
    resume_queue=bool(queue) and not plan.paused
    plan.pause(time.monotonic())
    stop_timer()
    names="、".join(item[0].name for item in batch[:6])
    if not messagebox.askokcancel("确认关闭范围",f"将关闭 {len(batch)} 个运行实例：{names}"+(" 等" if len(batch)>6 else "")+
            f"。\n可能中断任务。确认后有 3 秒撤销，执行时取消 {len(queue)} 个等待项。",parent=win):
        undo_close()
        return
    def countdown(seconds):
        global exit_timer
        if seconds:
            exit_timer=win.after(1000,countdown,seconds-1)
            ribbon(f"{seconds} 秒后关闭 {len(batch)} 个实例 · 暂停排队 {len(queue)} 项   Ctrl+Shift+Z 撤销",[("撤销关闭",undo_close)])
            update_rows()
        else:
            exit_timer=None
            plan.cancel()
            close_targets(batch)
    countdown(3)


def undo_close():
    global exit_timer
    if exit_timer:
        win.after_cancel(exit_timer)
        exit_timer=None
    if resume_queue:
        plan.resume(time.monotonic())
    schedule()
    update_rows()
    status("未发出退出请求，启动队列已恢复原状态。")


def close_targets(targets):
    closing.update(card.id for card,_,_ in targets)
    close_results.clear()
    def step(index):
        if stopping:
            return
        if index==len(targets):
            scan(True)
            schedule()
            update_rows()
            return
        card,pid,started=targets[index]
        ribbon(f"正在关闭 {index+1}/{len(targets)} · "+card.name)
        update_rows()
        def finished(error=None):
            closing.discard(card.id)
            scan(True)
            label=card.name+" · "+(friendly(error) if error else "已退出")
            close_results.append(label)
            status(label,bool(error))
            step(index+1)
        receive(launch_pool.submit(core.quit_instance,card,pid,started),finished,finished)
    step(0)


def close_one(card,pid):
    if permit(card)[1] and active.get(card.root)==pid:
        if messagebox.askokcancel("关闭实例",f"确认退出 {card.name}？未完成的任务可能中断。",parent=win):
            stop_timer()
            close_targets([(card,pid,getattr(runtimes.get(card.root),"started",None))])
    else:
        status("实例状态已变更，请刷新。",True)


def open_all():
    scope_menu()


def close_all():
    scope_menu(True)

def tick():
    if win.state()!="iconic":
        ui.motion_preference()
        if not ui.MOTION:
            home.settle()
            home.leave_spot()
        scan()
    win.after(4000,tick)

def prime_editor():
    # Realize the pages one at a time while they are off screen. Stop as soon
    # as the editor is opened. Changing the notebook never changes a draft.
    if editor_box or sheet or stopping:
        return
    if home.wipe or home.drag or home.layout_job:
        win.after(300,prime_editor)
        return
    ensure_editor()
    box=editor_box
    box.place(relx=1,y=0,relwidth=1,relheight=1)
    book=box.tuning.book
    def warm_tab(i):
        if box.session or sheet is box or stopping:
            return
        if home.wipe or home.drag or home.layout_job:
            win.after(300,warm_tab,i)
            return
        if i:
            book.tab(i,state="normal")
            book.select(i)
            win.after(180,warm_tab,i-1)
        else:
            box.place_forget()
            book.select(0)
            book.tab(1,state="disabled")
    win.after(180,warm_tab,2)


def ensure_editor():
    global editor_box
    if editor_box is None:
        studio.styles(win,palette)
        editor_box=build_editor()


def style_editor(box):
    studio.styles(win,palette)
    previous=box.colors
    changes={previous[k]:palette[k] for k in ("paper","ink","accent","muted","alert","field","edge","hover","line")}
    changes[box.side_bg]=ui.BG
    recolor(box,changes)
    box.colors=palette
    box.side_bg=ui.BG
    box.mark.image=studio.emblem()
    box.mark.configure(image=box.mark.image)
    box.tuning.rail.draw()
    box.tuning.draw_meter()


def recolor(widget,colors):
    if isinstance(widget,button):
        widget.base=widget.master["bg"]
        widget.configure(bg=widget.base,activebackground=widget.base)
        widget.render()
        return
    if isinstance(widget,(tk.Frame,tk.Canvas,tk.Label,tk.Entry,tk.Text,tk.Listbox)):
        updates={}
        options=widget.keys()
        for k in ("background","foreground","insertbackground","highlightbackground","highlightcolor","selectbackground","selectforeground"):
            if k in options and widget[k] in colors:
                updates[k]=colors[widget[k]]
        if updates:
            widget.configure(**updates)
    for child in widget.winfo_children():
        recolor(child,colors)


def appearance(dark,force=False):
    global paper,ink,accent,muted,palette
    previous=globals().get("palette")
    if not force and previous is not None and ui.DARK==dark:
        return
    background=ui.BG
    palette=DARK if dark else LIGHT
    paper=ui.PAPER=palette["paper"]
    ui.BG="#151e30" if dark else "#eff3fb"
    ui.LINE=palette["line"]
    ui.HOVER=palette["hover"]
    ink=ui.INK=palette["ink"]
    accent=ui.ACCENT=palette["accent"]
    muted=ui.MUTED=palette["muted"]
    ui.DARK=dark
    win.configure(bg=ui.BG)
    value=ctypes.c_int(dark)
    hwnd=ctypes.windll.user32.GetParent(win.winfo_id())
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(value),ctypes.sizeof(value))
    if force and editor_box:
        studio.styles(win,palette)
    for key,color in (("background",palette["field"]),("foreground",ink),("selectBackground","#4157c4"),
                      ("selectForeground","white")):
        win.option_add("*TCombobox*Listbox."+key,color)
    if previous and sheet and sheet!=editor_box and not force:
        changes={previous[k]:palette[k] for k in ("paper","ink","accent","muted","alert","field","edge","hover")}
        changes[background]=ui.BG
        recolor(sheet,changes)


def tab_focus(e):
    if sheet is None:
        return home.tab(e)
    if sheet is editor_box and (sheet.loading or sheet.saving):
        return "break"
    target=e.widget
    for _ in range(64):
        target=target.tk_focusPrev() if e.state & 1 else target.tk_focusNext()
        if not target or target==e.widget:
            break
        if str(target).startswith((str(sheet)+".",str(strip)+".")):
            target.focus_set()
            break
    return "break"


def wheel_scroll(e):
    if sheet is None:
        area=home
    elif hasattr(sheet,"area") and e.widget.winfo_class() not in ("Listbox","Treeview"):
        area=sheet.area
    else:
        return
    total=getattr(area,"wheel_delta",0)+e.delta
    ticks=int(total/120)
    area.wheel_delta=total-ticks*120
    if ticks:
        if area is home:
            home.scroll(-ticks)
        else:
            area.glide(-ticks)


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

def display_changed(event):
    global logo
    if event.widget!=win or stopping:
        return
    dpi=ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(win.winfo_id()))
    if not dpi or dpi==px(96):
        return
    home.settle()
    old=ui.SCALE
    ui.SCALE=dpi/96
    ui.metrics.cache_clear()
    ui.fit.cache_clear()
    ui.label_width.cache_clear()
    ui.svg.cache_clear()
    switch_image.cache_clear()
    win.minsize(px(865),px(422))
    logo=home.logo=load_logo()
    ui.rescale_widgets(win,old)
    appearance(home.dark,True)
    if editor_box:
        editor_box.mark.image=studio.emblem()
        editor_box.mark.configure(image=editor_box.mark.image)
        editor_box.tuning.rail.draw()
        editor_box.tuning.draw_meter()
    if sheet:
        sheet.place_configure(height=-px(44) if strip.winfo_manager() else 0)
    home.begin(max(px(865),home.winfo_width()),home.winfo_height())


def shutdown():
    global stopping
    stopping=True
    for token in win.tk.splitlist(win.tk.call('after','info')):
        win.tk.call('after','cancel',token)
    for worker in workers:
        worker.shutdown(wait=False,cancel_futures=True)
    win.destroy()
    switch_image.cache_clear()
    ui.svg.cache_clear()
    ui.metrics.cache_clear()
    ui.fit.cache_clear()
    ui.label_width.cache_clear()

def main():
    global strip,win,logo,home,pool,launch_pool,monitor_pool,network_pool,preview_pool,paint_pool,workers,warm_jobs
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Co-exdoC.Launcher")
    win = tk.Tk()
    win.withdraw()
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
              "more":row_menu,"archives":archives,"check":check_environment,"options":options,
              "edit":edit_profile,"open":open_one,"all":open_all,"refresh":lambda:refresh(True),
              "quit":close_one,"quit_all":close_all,
              "theme":appearance,"warm":warm},ui.DARK)
    strip=tk.Frame(win,bg=paper)
    home.pack(fill="both",expand=True)
    win.bindtags(("MainWindow",*win.bindtags()))
    win.bind_class("MainWindow","<Configure>",display_changed)
    win.bind("<Tab>",tab_focus)
    win.bind("<Shift-Tab>",tab_focus)
    win.bind("<MouseWheel>",wheel_scroll)
    win.bind("<Control-Shift-Z>",lambda e:undo_close() if exit_timer else None)
    win.bind("<Escape>",lambda e:close_sheet() if sheet else None)
    win.bind("<Control-Return>",lambda e:sheet.save() if sheet and hasattr(sheet,"save") else None)
    win.bind("<F6>",lambda e:keyboard_list())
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
    refresh()
    scan()
    model_source()
    win.after(250,prime_editor)
    win.after(4000,tick)
    win.mainloop()


if __name__=="__main__":
    main()

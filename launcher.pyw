import ctypes
import struct
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from concurrent.futures import ThreadPoolExecutor
import win32gui

import direct as core
from operations import LaunchPlan, enabled
from prism.parameters import Parameters, InvalidField
from prism import studio, board
from prism.keys import KeyPanel
from draft import Selection
from prism import frost
from prism.window import Shell, fit_window, minimum
from prism.scene import SCREEN, ACTION, DEFAULT, DIAL_READ_DELAY_MS, viewport
from prism.shoulder import Shoulder, Legend
from prism.scene import NEW, SEARCH, OPTIONS
from prism.deck import Deck, initial_theme, switch_image, LIGHT, DARK
from prism import controls as ui
from prism.controls import Button as button, px, font, PAPER as paper, ACCENT as accent, MUTED as muted, INK as ink, LINE as rule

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
workspace = shell = shoulder = None
current_id = None
overview = False
hint_text = ""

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
    show_notice()
    notice_job=win.after(7000,status) if text and not bad else None

def receive(job, ok, fail=None, owner=None, delay=25):
    """Only the Tk thread may touch widgets."""
    if stopping or job.cancelled() or (owner is not None and not owner.winfo_exists()):
        return
    owner=owner or win
    if not job.done():
        win.after(delay,receive,job,ok,fail,owner,min(25,delay*4))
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

def run_state(card):
    pid=active.get(card.root)
    info=runtimes.get(card.root)
    ident=card.run_id
    stage=("关闭中" if ident in closing else "准备中" if ident in pending else "等待中" if ident in queue else
           "不可用" if card.error else "未核对" if scan_stale else "未启动" if not pid else
           "未核对" if not info or info.revision is None else "待重启" if card.needs_restart(info.revision) else
           "运行中" if info.backend else "待确认")
    return pid,stage


def update_rows():
    data=[]
    for index,card in enumerate(rows.values()):
        data.append((card,index,*run_state(card)))
    exit_title="撤销关闭" if exit_timer else "关闭中" if closing else "全部关闭"
    home.runtimes=runtimes
    home.permissions={card.id:permit(card) for card in rows.values()}
    home.key_counts={c.id:sum(t.root in active for t in c.targets()) for c in rows.values() if c.key_names}
    home.update_data(data,bool(queue) and not (exit_timer or closing),not (pending or scan_stale or closing or exit_timer) and any(row[-1]=="未启动" for row in data),
                     exit_title,not scan_stale and not pending and not closing and (bool(exit_timer) or any(row[2] for row in data) or any(home.key_counts.values())),
                     paint=overview)
    if isinstance(inspector,KeyPanel):
        inspector.refresh()

    sync_console()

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

def refresh(manual=False,focus=None,done=None,key_id=None):
    global reload_id
    reload_id+=1
    version=reload_id
    def apply(cards):
        if reload_id!=version:
            return
        selected={card.id:card.key_id for card in rows.values() if card.key_id}
        if focus and key_id is not None:
            selected[focus]=key_id
        rows.clear()
        for card in cards:
            key=selected.get(card.id)
            rows[card.id]=card.for_key(key) if key and key in dict(card.key_names) else card
        update_rows()
        show_profile(focus,manual)
        if done:
            done()
        if focus and not sheet and focus in rows and not any(c.id==focus for c,*_ in home.visible):
            home.reveal_id=focus
            status("当前筛选隐藏了已保存的实例。按 Ctrl+K 后点「定位实例」查看。")

        if home.message.startswith("正在加载实例"):
            status()
        if manual and not (workspace.active and workspace.dirty()):
            status("已刷新本地配置")
        scan(True)
    receive(pool.submit(core.read_cards),apply)

inspector=None


def list_dialog(title,lines,action=None,apply=None,history=False):
    """Local sheets stay in the same HWND and leave any editor draft intact."""
    global inspector
    if inspector:
        inspector.dismiss()
    previous=win.focus_get()
    layer=inspector=board.Surface(stage)
    layer.draggable=False
    layer.place(x=0,y=0,relwidth=1,relheight=1)
    tk.Misc.lift(layer)
    box=tk.Frame(layer,bg=paper)
    box.place(x=px(28),y=px(14),relwidth=1,width=-px(56),relheight=1,height=-px(28))
    head=tk.Frame(box,bg=paper)
    head.pack(fill="x",pady=(0,px(10)))
    label(head,title,15,ink,True).pack(side="left")
    def dismiss(event=None):
        global inspector
        layer.grab_release()
        inspector=None
        layer.destroy()
        target=previous if previous and previous.winfo_exists() and previous.winfo_viewable() else win
        target.focus_set()
        shell.redraw()
        show_notice()
        return "break"
    layer.dismiss=dismiss
    back=button(head,"返回",dismiss,small=True)
    back.pack(side="right")
    if history:
        from tkinter.scrolledtext import ScrolledText
        choices=ScrolledText(box,bg=palette["field"],fg=ink,wrap="word",font=font(13),bd=0,
                             padx=px(12),pady=px(10),exportselection=False)
        choices.insert("1.0","\n".join(lines))
        choices.configure(state="disabled")
        choices.pack(fill="both",expand=True)
    else:
        choices=tk.Listbox(box,font=font(14),exportselection=False,bg=palette["field"],fg=ink,
                           bd=0,highlightthickness=0,selectbackground=palette["on"],
                           selectforeground=accent,activestyle="none")
        vertical=ttk.Scrollbar(box,command=choices.yview,style="Slim.Vertical.TScrollbar")
        horizontal=ttk.Scrollbar(box,orient="horizontal",command=choices.xview)
        choices.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom",fill="x")
        vertical.pack(side="right",fill="y")
        choices.pack(fill="both",expand=True)
        if lines:
            choices.insert("end",*lines)
            choices.selection_set(0)
            choices.activate(0)
    targets=[choices]
    if action:
        def submit(event=None):
            if choices.curselection():
                index=choices.curselection()[0]
                dismiss()
                apply(index)
            return "break"
        perform=button(head,action,submit,True,small=True)
        perform.pack(side="right",padx=px(10))
        targets.append(perform)
        choices.bind("<Return>",submit)
    targets.append(back)
    def cycle(event):
        targets[(targets.index(event.widget)+(-1 if event.state&1 else 1))%len(targets)].focus_set()
        return "break"
    # Keep Tab and editor shortcuts inside the modal while native class
    # bindings still handle navigation, selection and copy.
    for widget in targets:
        widget.bindtags(tuple(str(layer) if tag==str(win) else tag for tag in widget.bindtags()))
        widget.bind("<Tab>",cycle)
        widget.bind("<Shift-Tab>",cycle)
    layer.bind("<Escape>",dismiss)
    layer.bind("<Alt-F4>",dismiss)
    layer.bind("<Control-Shift-Z>",lambda e:undo_close() if exit_timer else None)
    layer.grab_set()
    choices.focus_set()
    shell.redraw()
    show_notice()


def import_cards():
    status("正在检查 CC Switch 卡片…")
    def preview(items):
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
        if card.id==current_id and not leave_workbench(lambda:archive_card(rows[card.id])):
            return
        if any(t.run_id in pending or t.run_id in closing or t.run_id in queue or active.get(t.root)
               for t in card.targets()):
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
    if overview and key in home.actions:
        x,y,_,h,_=home.actions[key]
        left,top=home.winfo_rootx()+px(x),home.winfo_rooty()+px(y+h)
    else:
        widget=shoulder.tools.get("power" if key=="quit_all" else key,shoulder.tools["more"])
        left,top=widget.winfo_rootx(),widget.winfo_rooty()+widget.winfo_height()
    try:
        menu.tk_popup(left,top,0)
    finally:
        menu.grab_release()


def row_menu(card):
    pid=active.get(card.root)
    info=runtimes.get(card.root)
    can_open,can_quit=permit(card)
    menu=tk.Menu(win,tearoff=False)
    def show():
        summary=f"{card.display_name}\n{card.host}\n实例 ID  {card.id}\n已保存 v{card.revision} · {card.model}"
        if pid:
            summary+=f"\nPID {pid} · 启动时 "+(f"v{info.revision} · {info.model}" if info and info.revision else "版本未核对")
        if card.error:
            summary+="\n"+card.error
        messagebox.showinfo("实例详情",summary,parent=win)
    menu.add_command(label="实例详情 · "+card.display_name,command=show)
    if not card.error:
        menu.add_command(label=("切回窗口" if pid else "启动直连") if can_open else "暂不可操作 · 请等待或刷新",
                         state="normal" if can_open else "disabled",command=lambda:launch_selected(card))
        menu.add_command(label="编辑实例",command=lambda:select_card(card.id))
        menu.add_command(label=f"多 Key 管理 · {1+len(card.key_names)} 个",command=lambda:manage_keys(card))
        menu.add_command(label="复制为新实例",command=lambda:edit_profile(card,True))
    menu.add_separator()
    if pid:
        menu.add_command(label=("关闭 "+card.key_name+" 窗口" if card.key_names else "关闭实例") if can_quit else "关闭不可用 · 请等待操作完成或刷新",
                         command=lambda:close_one(card,pid),state="normal" if can_quit else "disabled")
    else:
        menu.add_command(label="归档实例" if can_open or card.error else "归档不可用 · 请等待操作完成或刷新",
                         command=lambda:archive_card(card),state="normal" if can_open or card.error else "disabled")
    popup(menu,"more"+card.id)


def manage_keys(card):
    global inspector
    if inspector or sheet or not card or card.error or card.id not in rows:
        return
    if not leave_workbench(lambda:manage_keys(rows.get(card.id))):
        return
    card=rows[card.id]
    previous=win.focus_get()
    def back():
        global inspector
        panel.grab_release()
        inspector=None
        panel.secret.set("")
        panel.destroy()
        (previous if previous and previous.winfo_exists() and previous.winfo_viewable() else win).focus_set()
        sync_console()
        shell.redraw()
    def choose(target,action):
        latest=rows.get(card.id)
        if not latest or latest.revision!=card.revision:
            panel.report("配置已变化，请返回并刷新后再操作。",True)
            return
        pid=active.get(target.root)
        back()
        if action=="close":
            close_one(target,pid)
            return
        rows[card.id]=target
        update_rows()
        hide_overview()
        show_profile(card.id)
        if action=="start":
            launch_selected(target)
        else:
            status("已选用 "+target.display_name+"，后续获取模型和启动使用此 Key。")
    def write(key_id,name,secret,remove):
        def failed(error):
            panel.saving=False
            panel.actions()
            panel.report(friendly(error),True)
        def saved(selected):
            back()
            hide_overview()
            refresh(focus=card.id,key_id=selected)
            status("已移除 Key，本机会话目录已保留。" if remove else
                   "已保存并选用 "+name+"。更换密钥后，重启对应窗口即可生效。")
        receive(pool.submit(core.change_key,card,key_id,name,secret,remove=remove),saved,failed,panel,5)
    panel=inspector=KeyPanel(stage,card,palette,run_state,permit,choose,write,back)
    shell.redraw()
    show_notice()


def keyboard_list():
    if sheet:
        return
    current=list(home.visible)
    def choose(i):
        card=current[i][0]
        if not home.locate(card.id):
            status("列表已经变化，请重新选择。",True)
            return
        if not overview:
            select_card(card.id)
            if current_id!=card.id:
                return
        row_menu(rows[card.id])
    lines=[f"{c.display_name} · {c.host} · {c.model} · {stage} · {c.id}" for c,_,_,stage in current]
    list_dialog("当前结果 · 选择实例后打开操作菜单",lines or ["没有匹配的实例"],"实例操作" if lines else None,choose)


def options():
    menu=tk.Menu(win,tearoff=False)
    menu.add_command(label="已归档实例",command=archives)
    menu.add_command(label="刷新本地配置    F5",command=lambda:refresh(True))
    menu.add_separator()
    menu.add_command(label="搜索与筛选    Ctrl+K",command=search_profiles)
    menu.add_command(label="键盘实例列表    F6",command=keyboard_list)
    menu.add_command(label="环境检查",command=check_environment)
    menu.add_command(label="切换为"+("浅色" if home.dark else "深色")+"    Ctrl+T",command=lambda:home.toggle(False))
    menu.add_command(label="关闭指针光照" if home.frost_on else "开启指针光照",command=toggle_frost)
    menu.add_command(label="恢复默认窗口大小",command=lambda:fit_window(win))
    popup(menu,"options")


def toggle_frost():
    home.toggle_frost()
    shell.redraw()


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
    if overview:
        home.focus_set()
    else:
        workspace.place(x=0,y=0,relwidth=1,relheight=1)
        win.focus_set()
        win.after_idle(redraw_client)
    sync_console()
    if overview and previous is editor_box and home.row_id and not saved:
        home.locate(home.row_id)
    return True


def request_exit():
    if inspector:
        inspector.dismiss()
        return
    if (closing or queue or pending or exit_timer) and not messagebox.askokcancel(
            "退出管理器","退出将取消倒计时和未开始的队列。已发出的请求仍可能完成。确定退出？",parent=win):
        return
    if close_sheet(exiting=True) and leave_workbench(shutdown,exiting=True):
        shutdown()

def dialog(title):
    global sheet
    box=tk.Frame(stage,bg=paper)
    workspace.place_forget()
    sheet=box
    box.place(x=px(22),y=px(12),relwidth=1,width=-px(44),relheight=1,height=-px(24))
    box.lift()
    sync_console()
    aside=tk.Frame(box,bg=paper)
    aside.place(x=0,y=0,relwidth=.29,relheight=1)
    button(aside,"返回实例",close_sheet,kind="quiet",small=True).pack(anchor="w",padx=px(12),pady=(px(6),0))
    brief=tk.Frame(aside,bg=paper)
    brief.pack(fill="x",padx=px(16),pady=(px(35),0))
    ui.picture(brief,logo).pack(anchor="w",pady=(0,px(14)))
    label(brief,"本地会话",19,ink,True).pack(fill="x")
    label(brief,"预览提问与答复。未标注阶段的旧消息可能包含进度，请先核对再复制。",12,muted,wraplength=px(218),justify="left").pack(anchor="w",pady=(px(5),px(10)))
    label(aside,"不会上传或自动发送会话",12,muted).pack(side="bottom",padx=px(8),pady=px(18))
    panel=tk.Frame(box,bg=paper)
    panel.place(relx=.29,y=px(15),relheight=1,height=-px(30),relwidth=.70)
    label(panel,title,19,ink,True).pack(anchor="w")
    return box,panel


def edit_profile(card=None,duplicate=False):
    global sheet
    if sheet:
        return
    if card and not duplicate:
        select_card(card.id)
        return
    if not card and not rows and workspace.active and workspace.dirty():
        hide_overview()
        workspace.board.close()
        return
    if not leave_workbench(lambda:edit_profile(card,duplicate)):
        return
    hide_overview()
    ensure_editor()
    workspace.place_forget()
    box=sheet=editor_box
    box.active=True
    box.duplicate=duplicate
    sync_console()
    if box.colors is not palette:
        style_editor(box)
    box.place_configure(x=0,y=0,relx=0,relwidth=1,relheight=1)
    box.lift()
    win.after_idle(redraw_client)
    strip.lift()
    if not card:
        box.begin(None,False,{},0)
        return
    epoch=box.session
    box.loading=True
    box.lock(True,"正在读取实例，可按 Esc 返回")
    def loaded(result):
        if sheet is box and epoch==box.session:
            box.begin(card,duplicate,*result)
    def failed(exc):
        if sheet is box and epoch==box.session:
            close_sheet(saved=True)
            status(friendly(exc),True)
    box.read_job=pool.submit(core.profile,card.id)
    receive(box.read_job,loaded,failed,box,1)


def build_editor(embedded=False):
    import json
    box,panel=board.mount(tk.Frame(stage,bg=paper))
    box.active=False
    box.profile_id=box.revision=None
    box.key_id=""
    def current():
        return box.active and (embedded or sheet is box)
    box.colors=palette
    box.side_bg=ui.BG
    card=None
    old,settings,headers,models={},{},{},{}
    rev=0
    editing=False
    box.saving=box.loading=False
    box.read_job=box.read_timer=box.pending_read=None
    box.session=0
    selection=Selection()
    box.selection=selection
    box.network=None
    syncing=False
    populating=False
    subtitle=label(panel,"",12,muted,wraplength=px(562),justify="left")
    subtitle.pack(side="bottom",fill="x",pady=(px(3),0))

    def make_default(slug):
        if slug in selected_ids():
            select_models([slug]+[s for s in selected_ids() if s!=slug])
            tuning.mark_default()
    actions=tk.Frame(box,bg=ui.CLEAR)
    box.validation=""
    def feedback(text):
        box.validation=text
        if not overview and box is (sheet or workspace):
            show_notice()
    box.feedback=feedback
    overlay=label(box,"",14,ink,True,wraplength=px(260),justify="center")
    overlay.configure(bg=paper,padx=px(13),pady=px(7))
    box.ready=True
    def lock(locked,text=""):
        # Keep the selector live, including during slow or failed disk reads.
        # Native children must not accept edits to the departing profile.
        if locked==box.ready:
            if locked and str(win.tk.call("focus")).startswith(str(box)+"."):
                win.focus_set()
            win32gui.EnableWindow(box.winfo_id(),not locked)
            box.ready=not locked
            if shell:
                shell.redraw(paced=not locked)
        if not text:
            if overlay.winfo_manager():
                overlay.place_forget()
            return
        overlay.configure(text=text,anchor="center")
        overlay.place(relx=.523,rely=.5,anchor="center")
        overlay.lift()
    box.lock=lock
    tuning=Parameters(box,panel,label,make_default)
    box.tuning=tuning
    connection_tip=tk.StringVar(box)
    def show_tip(*args):
        tips=(connection_tip.get(),"",
              "以下设置应用于所有模型，单个模型的上下文设置优先。")
        tip=tips[tuning.book.index("current")]
        if subtitle["text"]!=tip:
            subtitle.configure(text=tip)
        if not tip and subtitle.winfo_manager():
            subtitle.pack_forget()
        elif tip and not subtitle.winfo_manager():
            subtitle.pack(side="bottom",fill="x",pady=(px(3),0),before=tuning.book)
    tuning.book.bind("<<NotebookTabChanged>>",show_tip,add="+")
    ui.watch(box,connection_tip,show_tip)
    form=tuning.base
    values={}
    groups={}
    fields=box.fields={}
    def field(key,caption,initial="",choices=None,secret=False):
        if key in ("header","extra"):
            style="Settings.T"
            group=tuning.cell(form,int(key=="extra"),0,caption)
            group.grid_configure(columnspan=2,padx=px(10))
        else:
            style="Gate.Settings.T"
            group=groups[key]=tk.Frame(box,bg=ui.CLEAR)
        var=values[key]=tk.StringVar(box,value=initial)
        if choices is not None:
            w=ttk.Combobox(group,textvariable=var,width=1,font=font(),values=choices,style=style+"Combobox")
        else:
            w=ttk.Entry(group,textvariable=var,width=1,font=font(),style=style+"Entry",
                        show="●" if secret else "",exportselection=False)
        w.pack(side="left",fill="x",expand=True)
        fields[key]=w
        return w
    name=field("name","实例名称")
    field("url","接口地址  /  Base URL")
    key_field=field("key","API Key",secret=True)
    box.key_button=button(box,"多 Key",lambda:manage_keys(card),kind="tint",small=True)
    field("header","额外请求头  /  JSON · 可选",secret=True)
    model=field("model","默认模型",choices=[])
    extra=field("extra","其他模型  /  逗号分隔")
    box.values=values
    # Secret hints never enter a StringVar, the clipboard or the profile.
    secret_labels={}
    for k in ("key","header"):
        widget=fields[k]
        marker=tk.Label(widget,bg=palette["field"],fg=muted,bd=0,font=font(12),cursor="xterm")
        marker.bind("<Button-1>",lambda e,w=widget:w.focus_set())
        secret_labels[k]=marker
    def secrets_hint(*args):
        if populating:
            return
        same=bool(old) and values["url"].get().strip().rstrip("/")==old.get("url","").rstrip("/")
        for k,marker in secret_labels.items():
            widget=fields[k]
            if values[k].get() or widget.focus_get()==widget:
                if marker.winfo_manager():
                    marker.place_forget()
                continue
            if k=="key":
                text=("已加密 · 留空沿用" if not editing or not card.key_names else card.key_name+" · 留空沿用") if same else "请输入 API Key"
                if widget.winfo_width()<px(130):
                    text="留空沿用" if same else "API Key"
                elif widget.winfo_width()>1:
                    text=ui.fit(text,font(12),widget.winfo_width()-px(20))
            else:
                text=f"沿用 {len(headers)} 个请求头" if same and headers else "可选 · JSON 对象"
            if marker["text"]!=text:
                marker.configure(text=text)
            if not marker.winfo_manager():
                marker.place(x=px(12),rely=.5,anchor="w")
    for k in secret_labels:
        fields[k].bind("<FocusIn>",secrets_hint)
        fields[k].bind("<FocusOut>",secrets_hint)
        fields[k].bind("<Configure>",secrets_hint,add="+")
        ui.watch(box,values[k],secrets_hint)
    ui.watch(box,values["url"],secrets_hint)
    def on_wheel(event):
        wheel_scroll(event)
        return "break"
    for combo in [model,tuning.target,*tuning.inputs.values()]:
        if isinstance(combo,ttk.Combobox):
            combo.bind("<MouseWheel>",on_wheel)
    credential_hint=label(form,"",12,muted,wraplength=px(505),justify="left")
    credential_hint.grid(row=3,column=0,columnspan=2,sticky="w",pady=(0,px(10)))
    box.route=studio.Route(form,values)
    box.route.grid(row=4,column=0,columnspan=2,sticky="ew")

    offered=[]
    shown=[]
    request_id=0
    remote=False
    keyword=tk.StringVar(box)
    tools=tk.Frame(box.aside,bg=ui.CLEAR)
    tools.pack(fill="both",expand=True)
    search=box.search=ttk.Entry(tools,textvariable=keyword,font=font(),style="Settings.TEntry",width=1)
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
    ui.watch(box,keyword,search_hint)
    search_hint()
    line=tk.Frame(tools,bg=ui.CLEAR)
    line.pack(fill="both",expand=True)
    choices=studio.ModelList(line)
    no_models=tk.Label(choices,bg=paper,fg=muted,font=font(12),justify="center")
    scroll=ttk.Scrollbar(line,command=choices.yview,style="Slim.Vertical.TScrollbar")
    def scroll_models(first,last):
        choices.sync_hover()
        box.board.schedule()
        scroll.set(first,last)
        if float(last)-float(first)<.999:
            if not scroll.winfo_manager():
                scroll.pack(side="right",fill="y",before=choices)
        elif scroll.winfo_manager():
            scroll.pack_forget()
    choices.configure(yscrollcommand=scroll_models)
    choices.pack(side="left",fill="both",expand=True)
    choices.bind("<<PinHover>>",lambda e:hint(choices.over),add="+")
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
        for k,v in (("model",selection.default),("extra",", ".join(selection.enabled[1:]))):
            if values[k].get()!=v:
                values[k].set(v)
        syncing=False
        tuning.update_ids(selection.enabled)
        show_choices()
    def selection_changed(*args):
        if not syncing and current():
            selection.touched=True
    def sync_fields(*args):
        if not syncing and current() and values["model"].get().strip() and selected_ids()!=selection.enabled:
            select_models(selected_ids(),False)
    def show_choices(*args):
        if populating or not current():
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
        if items:
            no_models.place_forget()
        else:
            no_models.configure(text="无匹配模型" if needle else "获取模型或手填模型 ID")
            no_models.place(relx=.5,rely=.45,anchor="center")
        box.board.schedule()
    def choose(event):
        if not box.ready or not current():
            return "break"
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
        x=event.x if mouse else choices.winfo_width()-px(16) if event.keysym=="d" else px(16)
        choices.press(slug,x)
        picked=selected_ids()
        if (mouse and choices.identify_column(event.x)=="#1") or event.keysym=="d":
            select_models([slug]+[s for s in picked if s!=slug])
            return "break"
        browse=(mouse and event.x>px(26)) or event.keysym=="Return"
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
            if box.board.opened:
                tuning.book.select(1)
            else:
                box.board.branch(1,focus=False)
        return "break"
    choices.bind("<Button-1>",choose)
    choices.bind("<space>",choose)
    choices.bind("<Control-d>",choose)
    choices.bind("<Return>",choose)
    choices.bind("<Control-Return>",lambda e:save_current())
    choices.bind("<KeyRelease-space>",choices.release)
    choices.bind("<KeyRelease-Return>",choices.release)
    choices.bind("<KeyRelease-d>",choices.release)
    def focus_changed(event):
        if choices.focus() in shown and selection.focused!=choices.focus():
            selection.focused=choices.focus()
            show_choices()
    choices.bind("<KeyRelease>",focus_changed)
    ui.watch(box,keyword,show_choices)
    def use_models(names,online):
        nonlocal remote
        remote=online
        if names!=offered:
            offered[:]=names
            model.configure(values=names)
        if keyword.get():
            keyword.set("")
        else:
            show_choices()
    for field_widget in (model,extra):
        field_widget.bind("<FocusOut>",sync_fields)
        field_widget.bind("<Return>",sync_fields)
    model.bind("<<ComboboxSelected>>",sync_fields)
    tuning.on_change=show_choices
    tuning.book.bind("<<NotebookTabChanged>>",lambda _:show_choices(),add="+")

    def invalidate(*args):
        nonlocal request_id
        if populating or not current():
            return
        request_id+=1
        if box.network:
            box.network.cancel()
        fetch.set_action("获取模型")
        box.board.started=-10.
        if remote:
            use_models(list(models),False)
            connection_tip.set("连接信息已更改，请重新获取或手动填写模型。")
    def credentials_for(data):
        source=old
        if box.key_id:
            source=dict(old,key=core.key_value(old,box.key_id))
        return core.connection_fields(data,source)
    def fetch_list():
        nonlocal request_id
        if not box.ready or not current():
            return
        try:
            credentials=credentials_for({k:v.get().strip() for k,v in values.items()})
        except json.JSONDecodeError:
            feedback("额外请求头需要 JSON 对象。")
            return
        except core.Problem as exc:
            feedback(str(exc))
            return
        request_id+=1
        which=request_id
        fetch.set_action("获取中",True)
        box.board.scan()
        shell.redraw()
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
            box.board.scan(True)
            shell.redraw()
            fetch.set_action("获取模型")
            connection_tip.set(f"获取到 {len(names)} 个模型。"+(f"保留 {len(missing)} 个未返回的已选模型，请核对。" if missing else "请确认所选模型支持 Responses。"))
            if not overview and box is (sheet or workspace):
                status(connection_tip.get())
        def failed(exc):
            if request_id==which:
                fetch.set_action("获取模型")
                box.board.started=-10.
                feedback(friendly(exc))
        box.network=network_pool.submit(core.fetch_models,*credentials)
        receive(box.network,completed,failed,box)
    fetch=button(key_field.master,"获取模型",fetch_list,kind="tint",small=True)
    fetch.pack(side="right",padx=(px(6),0))
    for k in ("url","key","header"):
        ui.watch(box,values[k],invalidate)
    def save(exiting=False,after_save=None):
        if not box.ready or box.saving or box.loading or not current():
            return
        data={k:v.get().strip() for k,v in values.items()}
        if not data["name"] or not data["model"]:
            box.board.close()
            box.after_idle(tuning.focus_field,name if not data["name"] else model)
            feedback("请输入实例名称。" if not data["name"] else "请选择或输入默认模型。")
            return
        try:
            try:
                url,key,header=credentials_for(data)
            except (core.Problem,json.JSONDecodeError) as exc:
                box.board.close()
                field_key="header" if isinstance(exc,json.JSONDecodeError) or "请求头" in str(exc) else "key" if "Key" in str(exc) else "url"
                if field_key=="header":
                    box.board.branch(0)
                box.after_idle(tuning.focus_field,fields[field_key])
                raise
            changed=old.get("url","").rstrip("/")!=url
            if changed and old.get("keys"):
                raise core.Problem("更换接口前请移除附加 Key，或复制为新实例并填写新密钥。")
            ids=selected_ids()
            if not ids or not data["model"]:
                tuning.book.select(0)
                raise core.Problem("请先选择一个默认模型。")
            selected,cfg,transport,websockets=tuning.result(ids,settings)
            extensions={k:v for k,v in old.get("transport",{}).items() if k not in core.TRANSPORT}
            record=dict(old,name=data["name"],url=url,key=key,headers=header,model=data["model"],
                        models=selected,settings=cfg,transport={**extensions,**transport},websockets=websockets)
            if box.key_id:
                record["key"]=old["key"]
                record["keys"]=[dict(item,key=key) if item["id"]==box.key_id else item for item in old["keys"]]
            core.validate(record)
            if editing and changed and not messagebox.askokcancel("更改接口",
                "此实例保留原会话。继续旧对话时，新供应商可能收到历史内容。如需隔离，请取消并复制实例。",parent=box):
                return
            job=pool.submit(core.save_profile,record,card.id if editing else None,rev)

        except InvalidField as exc:
            tuning.book.select(1 if exc.slug else 2)
            box.board.open(instant=True)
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
        invalidate()
        lock(True,"正在保存实例…")
        epoch=box.session
        def failed(exc):
            if epoch==box.session and current():
                box.saving=False
                lock(False)
                feedback(friendly(exc))
                if "实例名" in str(exc):
                    box.board.close()
                    box.after_idle(tuning.focus_field,name)
        def saved(ident):
            if epoch!=box.session or not current():
                return
            box.saving=False
            if embedded:
                dismiss()
            else:
                close_sheet(saved=True)
            if exiting:
                shutdown()
                return
            refresh(focus=ident,done=after_save)
            status(("已保存。请重启受影响的窗口以应用配置。" if any(t.root in active for t in card.targets()) else "已保存，下次启动时应用。") if editing else "已创建独立实例。点击「启动直连」即可打开。")
        receive(job,saved,failed,box)
    submit=button(actions,"保存配置",save,True,small=True)
    box.submit=submit
    submit.pack(side="right")
    if embedded:
        box.fire=button(actions,"启动直连",fire,kind="switch",small=True)
        box.fire.pack(side="right",padx=px(7),before=submit)
        submit.kind="normal"
        submit.render()
    else:
        button(actions,"取消",close_sheet,small=True).pack(side="right",padx=px(6))
        button(actions,"返回实例",close_sheet,kind="quiet",small=True).pack(side="right")
    box.board.attach(groups,actions,lambda:shell and shell.redraw())
    box.save=save
    for child in (*fields.values(),*tuning.inputs.values(),tuning.target,search):
        child.bind("<Control-Return>",lambda e:save_current())

    ui.watch(box,values["model"],selection_changed)
    ui.watch(box,values["extra"],selection_changed)
    def snapshot():
        return ({k:v.get() for k,v in values.items() if k not in ("key","header")},tuning.snapshot())
    def dirty():
        return current() and not box.loading and bool(values["key"].get() or values["header"].get() or snapshot()!=box.saved_state)
    box.dirty=dirty
    retry=button(box,"重试目录",lambda:load_templates(True),small=True)
    def cancel_read():
        box.session+=1
        box.pending_read=None
        if box.read_timer:
            box.after_cancel(box.read_timer)
            box.read_timer=None
        if box.loading and overlay.winfo_manager():
            overlay.place_forget()
        if box.read_job:
            box.read_job.cancel()
            box.read_job=None
    box.cancel_read=cancel_read
    def dismiss():
        nonlocal old,headers,models,request_id
        cancel_read()
        box.active=box.loading=False
        box.route.stop()
        box.board.started=box.board.finished=-10.
        choices.clear_pointer()
        request_id+=1
        if box.network:
            box.network.cancel()
            box.network=None
        old,headers,models={},{},{}
        for k in ("key","header"):
            if values[k].get():
                values[k].set("")
        lock(True)

    def clear_display():
        # A failed read must not leave another profile's values on screen.
        for var in values.values():
            var.set("")
        retry.place_forget()
        selection.replace([])
        use_models([],False)
        shown.clear()
        choices.reset()
        box.board.state("读取失败",None)
        box.board.schedule()
    def load_templates(force=False,source=None):
        epoch=box.session
        box.missing_templates=False
        box.board.schedule()
        retry.place_forget()
        def failed(exc):
            if epoch!=box.session or not current():
                return
            feedback("本机模板不可用。可手填模型并保存，启动前需恢复客户端。")
            box.missing_templates=True
            box.board.schedule()
            retry.place(relx=.982,y=px(28),anchor="e")
            retry.lift()
        def ready(result):
            nonlocal models
            if epoch!=box.session or not current():
                return
            _,models=result
            if not models:
                failed(None)
                return
            if tuning.templates is not models:
                tuning.attach(models)
            if not remote:
                use_models(list(dict.fromkeys([*models,*selection.enabled])),False)
            if selection.recommend(models):
                select_models(selection.enabled,False)
                box.saved_state[0]["model"]=selection.default
            if force:
                feedback("")
        receive(source or model_source(force),ready,failed,box)
    def begin(selected,duplicate,data,revision):
        nonlocal old,headers,models,card,settings,editing,rev,populating,remote
        if box.active and not box.loading:
            dismiss()
        box.read_job=None
        box.loading=False
        populating=True
        box.active=True
        remote=False
        if keyword.get():
            keyword.set("")
        selection.focused=""
        feedback("")
        card,old,rev=selected,data,revision
        if duplicate:
            old=dict(data,key=core.key_value(data,card.key_id))
            old.pop("keys",None)
            old.pop("key_revisions",None)
        box.profile_id=card.id if card else None
        box.revision=rev
        editing=bool(card and not duplicate)
        box.key_id=card.key_id if editing else ""
        box.board.keys_visible(editing,card.key_name if editing and card.key_names else "")
        tip=("完整退出此实例并重新启动后应用更改。" if editing else
             "只沿用当前选中 Key，使用独立的空白会话库。" if duplicate else "本机模板仅供参考。可手填模型 ID 或向供应商获取。")
        if old and core.extensions(old):
            tip="含未识别的扩展项，保存时保留，启动时仅使用支持的字段。"
        if connection_tip.get()!=tip:
            connection_tip.set(tip)
        settings=old.get("settings",{}).copy()
        headers=old.get("headers",{})
        credential=("留空沿用已保存的凭据。更改地址需重填密钥，填写 {} 可清空请求头。" if old
                    else "密钥由 Windows 加密保存。无额外请求头时可留空。")
        if credential_hint["text"]!=credential:
            credential_hint.configure(text=credential)
        # A completed discovery can supply model defaults in the first pass.
        # Leave discovery failures and pending futures to the usual handler.
        source=model_source()
        models=source.result()[1] if source.done() and not source.cancelled() and not source.exception() else {}
        tuning.load(old,models)
        if box.board.opened:
            box.board.close()
        for k,v in (("name",old.get("name","")+(" 副本" if duplicate else "")),("url",old.get("url","https://"))):
            if values[k].get()!=v:
                values[k].set(v)
        select_models([old.get("model","")]+[r["model"] for r in old.get("models",[])],False)
        selection.touched=False
        box.saved_state=snapshot()
        fetch.set_action("获取模型")
        submit.kind="normal" if editing else "primary"
        submit.set_action("保存配置" if editing else "创建实例")
        if not models:
            use_models([],False)
        load_templates(source=source)
        populating=False
        if choices.focus()!=selection.default:
            choices.focus("")
        selection.focused=selection.default
        show_choices(True)
        secrets_hint()
        lock(False)
        box.board.schedule()
        if not embedded:
            box.after_idle(name.focus_set)
    box.clear_display=clear_display
    box.dismiss=dismiss
    box.begin=begin
    return box

def view_link():
    if sheet and not close_sheet():
        return
    hide_overview()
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
    ui.watch(box,link,clear)
    output.bind("<<Selection>>",selection)
    address.bind("<Return>",load)
    address.focus_set()

def start_card(card,source):
    entry=core.read_cards(card.id,key_id=card.key_id)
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
        strip.pack(side="bottom",fill="x",before=stage)
        for title,fn in reversed(actions):
            button(strip,title,fn,small=True).pack(side="right",padx=px(4),pady=px(5))
        label(strip,text,12,ink,True).pack(side="left",padx=px(14))
        strip.lift()
    else:
        strip.pack_forget()


def details():
    history=[name+" · "+out for name,out in plan.results.values()]+close_results
    if history:
        list_dialog("操作记录",history,history=True)


def summary():
    if exit_timer or closing:
        return
    acts=[]
    if queue:
        first=next(iter(queue.values()))
        seconds=max(0,int(plan.due-time.monotonic()+.99))
        reason="已暂停" if plan.paused else ("上一个实例正在启动" if plan.in_flight else f"错峰启动 · {seconds} 秒")
        text=f"{reason}   剩余 {len(queue)}   下一项 {ui.fit(first.display_name,font(12,True),px(150))}"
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
        plan.in_flight=card.run_id
    pending.add(card.run_id)
    switching=bool(active.get(card.root))
    status(("正在定位 " if switching else "正在启动 ")+card.display_name)
    update_rows()
    def finish(message,failed=False):
        pending.discard(card.run_id)
        scan(True)
        if batch:
            plan.in_flight=""
            plan.record(card,message,failed)
            plan.due=time.monotonic()+3
            plan.remaining=3
            schedule()
        status(card.display_name+" · "+message,failed)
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
    card=rows.get(planned.id)
    if card:
        try:
            card=card.for_key(planned.key_id)
        except core.Problem:
            card=None
    if not card or card.error or card.root in active or scan_stale:
        plan.record(planned,"状态不可用或已经运行，未启动",not card or bool(card.error) or scan_stale)
        queue.pop(ident)
        schedule()
        update_rows()
        return
    if card.revision!=planned.revision:
        if not messagebox.askyesno("排队配置已更新",f"{card.display_name} 已由 v{planned.revision} 更新为 v{card.revision}。\n使用新版本启动？选择“否”跳过此项。",parent=win):
            skip_next()
            return
    queue.pop(ident)
    open_one(card,True)


def retry_failed():
    if queue or plan.in_flight or pending or closing or exit_timer:
        return
    retry=[c for c in plan.failed.values() if c.id in rows and not active.get(c.root)
           and (not c.key_id or c.key_id in dict(rows[c.id].key_names))]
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
    # Starting a batch uses one explicit choice per profile. Closing a batch
    # covers all its live windows, including siblings outside the current view.
    targets=(t for card in rows.values() for t in card.targets()) if quit_mode else rows.values()
    options=[c for c in targets if permit(c)[int(quit_mode)] and bool(active.get(c.root))==quit_mode]
    matching={c.id for c,*_ in home.visible}
    subset=[c for c in options if c.id in matching]
    action="关闭" if quit_mode else "启动"
    menu=tk.Menu(win,tearoff=False)
    scope=(" · 所有运行窗口" if quit_mode else " · 各实例选中 Key") if any(c.key_names for c in rows.values()) else ""
    for title,targets in [("当前结果",subset),("全部实例",options)]:
        hidden=sum(c.id not in matching for c in targets)
        batch=[(c,active.get(c.root),getattr(runtimes.get(c.root),'started',None)) for c in targets]
        menu.add_command(label=f"{action}{title}{scope} · {len(targets)} 个（隐藏 {hidden}）",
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
    names="、".join(item[0].display_name for item in batch[:6])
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
    closing.update(card.run_id for card,_,_ in targets)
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
        ribbon(f"正在关闭 {index+1}/{len(targets)} · "+card.display_name)
        update_rows()
        def finished(error=None):
            closing.discard(card.run_id)
            scan(True)
            label=card.display_name+" · "+(friendly(error) if error else "已退出")
            close_results.append(label)
            status(label,bool(error))
            step(index+1)
        receive(launch_pool.submit(core.quit_instance,card,pid,started),finished,finished)
    step(0)


def close_one(card,pid):
    if permit(card)[1] and active.get(card.root)==pid:
        if messagebox.askokcancel("关闭实例",f"确认退出 {card.display_name}？未完成的任务可能中断。",parent=win):
            stop_timer()
            close_targets([(card,pid,getattr(runtimes.get(card.root),"started",None))])
    else:
        status("实例状态已变更，请刷新。",True)


def open_all():
    scope_menu()


def close_all():
    scope_menu(True)

def tick():
    if not ctypes.windll.user32.IsIconic(shell.owner):
        animate=ui.MOTION
        ui.motion_preference()
        if animate!=ui.MOTION:
            shell.redraw()
        if not ui.MOTION:
            home.settle()
            home.leave_spot()
        scan()
    win.after(4000,tick)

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
    box.choices.column("default",width=px(33),minwidth=px(33))
    box.choices.reset()
    box.tuning.on_change()
    box.route.draw()
    box.tuning.rail.draw()
    box.board.resize()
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
    ui.BG=paper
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
    if shoulder:
        for obj in (client,):
            recolor(obj,{previous["paper"]:paper,previous["ink"]:ink,previous["muted"]:muted,previous["line"]:ui.LINE})
        for box in (workspace,editor_box):
            if box:
                style_editor(box)
        sync_console()
    if previous and sheet and sheet!=editor_box and not force:
        changes={previous[k]:palette[k] for k in ("paper","ink","accent","muted","alert","field","edge","hover")}
        changes[background]=ui.BG
        recolor(sheet,changes)


def tab_focus(e):
    if overview and not sheet:
        return home.tab(e)
    box=sheet or workspace
    if getattr(box,"saving",False) or getattr(box,"loading",False):
        return "break"
    target=e.widget
    for _ in range(120):
        target=target.tk_focusPrev() if e.state & 1 else target.tk_focusNext()
        if not target or target==e.widget:
            break
        if not target.winfo_viewable():
            continue
        # Raised drawers cover the connection fields without unmapping them.
        if hasattr(box,"board") and box.board.opened and (target.master in box.board.groups.values() or target is box.key_button):
            continue
        if not sheet or str(target).startswith((str(sheet)+".",str(strip)+".",str(shoulder)+".")):
            target.focus_set()
            break
    return "break"


def wheel_scroll(e):
    if hasattr(e,"x_root") and shell and shell.roll(e):
        return "break"
    if e.widget is home or (overview and not sheet):
        return home.glide(-e.delta/120)
    box=sheet or workspace
    if not hasattr(box,"area") or e.widget.winfo_class() in ("Listbox","Treeview"):
        return
    if not box.board.opened:
        return
    area=box.area
    total=getattr(area,"wheel_delta",0)+e.delta
    ticks=int(total/120)
    area.wheel_delta=total-ticks*120
    if ticks:
        area.glide(-ticks)


def surface_input(e):
    if not shell or inspector or overview or shell.drag or shell.turn or shell.scene.down is not None:
        return
    box=sheet or workspace
    if hasattr(box,"choices") and box.choices.winfo_ismapped():
        return studio.through_glass(box,e)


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
    scale=ui.display_scale(win)
    if scale==ui.SCALE:
        return
    home.settle()
    old=ui.SCALE
    ui.SCALE=scale
    ui.metrics.cache_clear()
    ui.fit.cache_clear()
    ui.label_width.cache_clear()
    ui.svg.cache_clear()
    switch_image.cache_clear()
    win.minsize(*minimum())
    layout_client()
    logo=home.logo=load_logo()
    ui.rescale_widgets(win,old)
    appearance(home.dark,True)
    if client.winfo_width()>1:
        home.begin(stage.winfo_width()-px(44),stage.winfo_height()-px(24))
    foot.place_configure(width=-px(490))


def shutdown():
    global stopping
    stopping=True
    if shell:
        shell.close()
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

def hint(text=""):
    global hint_text
    hint_text=text
    show_notice()


def show_notice():
    if not shoulder:
        return
    if inspector:
        foot.show("Esc 返回    ·    Tab 切换操作",False)
        return
    problem="" if overview else getattr(sheet or workspace,"validation","")
    text=hint_text or problem or home.message
    if not text and not rows and not overview and not sheet:
        text="新建首个实例    ·    填写连接信息或从 CC Switch 导入    ·    Ctrl+Enter 创建实例"
    if not text and sheet:
        text="Esc 返回工作台    ·    只读预览，选中文字后可复制" if sheet is not editor_box else "Ctrl+Enter 创建实例    ·    Esc 返回工作台    ·    Windows 加密保存"
    if not text and overview:
        text="输入名称、模型或域名筛选实例    ·    Esc 清空搜索或返回工作台    ·    拖动右上角舷窗切换主题"
    foot.show(text,(bool(problem) or home.bad) and not hint_text)


def slot_hint(key):
    if key in rows:
        card=rows[key]
        hint(f"{card.display_name}    ·    {card.host}    ·    {card.model}")
    else:
        hint({NEW:"新建实例    Ctrl+N",SEARCH:"返回工作台    Esc" if overview else "搜索与批量管理    Ctrl+K",
              OPTIONS:"实例选项    Ctrl+3",
              ACTION:("启动直连","切回窗口","创建实例","返回工作台","请稍候")[key_mode()]}.get(key,""))


def sync_console(step=0):
    if not shoulder:
        return
    card=rows.get(current_id)
    row=next((r for r in home.data if r[0].id==current_id),None)
    pid,state=row[2:] if row else (None,"新建")
    title=card.display_name if card else "Co-exdoC"
    if sheet and sheet is editor_box:
        title,state,pid="复制为新实例" if sheet.duplicate else "新建实例","草稿",None
    elif sheet:
        title,state,pid="会话预览","只读",None
    elif overview:
        title,state,pid="实例管理",str(len(rows))+" 项",None
    shoulder.tools["all"].title="取消剩余启动队列" if queue else "批量启动"
    shoulder.tools["power"].title="撤销关闭  Ctrl+Shift+Z" if exit_timer else "批量关闭"
    key_name=card.key_name if card and card.key_names and not (sheet or overview) else ""
    shoulder.draw((title,state,pid,key_name))
    selected=sheet or workspace
    if hasattr(selected,"board") and not overview:
        if selected.loading:
            selected.board.state("切换中",None)
        elif selected.active:
            selected.board.state(state,pid)
    if workspace and not sheet and not overview:
        disabled=not card or not permit(card)[0] or not workspace.ready
        action=state if state in ("关闭中","准备中","等待中") else "切回窗口" if pid else "启动直连"
        workspace.fire.set_action(action,disabled)
        if not card:
            workspace.fire.pack_forget()
        elif not workspace.fire.winfo_manager():
            workspace.fire.pack(side="right",padx=px(7),before=workspace.submit)
    show_notice()
    if shell:
        shell.update(home.data,current_id,step,action=key_mode())


def redraw_client():
    if not stopping:
        import win32gui,win32con
        win32gui.RedrawWindow(win.winfo_id(),None,None,win32con.RDW_INVALIDATE|win32con.RDW_ALLCHILDREN)


def hide_overview():
    global overview
    if overview:
        overview=False
        home.place_forget()
        workspace.place(x=0,y=0,relwidth=1,relheight=1)
        win.after_idle(redraw_client)
        win.focus_set()
        sync_console()


def search_profiles():
    global overview
    if sheet and not close_sheet():
        return
    overview=True
    workspace.place_forget()
    home.place(x=px(22),y=px(12),relwidth=1,width=-px(44),relheight=1,height=-px(24))
    tk.Misc.lift(home)
    size=stage.winfo_width()-px(44),stage.winfo_height()-px(24)
    if home.last_size!=size:
        home.begin(*size)
    home.focus_search()
    sync_console()


def leave_workbench(then,exiting=False,selecting=False):
    if not workspace or not workspace.active:
        return True
    if workspace.saving:
        status("正在保存，请等待写入完成。",True)
        return False
    if not workspace.dirty():
        return True
    choice=messagebox.askyesnocancel("未保存的实例设置",
        "是否保存后离开？\n选择“否”放弃更改，选择“取消”继续编辑。",parent=win)
    if choice:
        hide_overview()
        workspace.save(exiting,then)
        return False
    if choice is None:
        return False
    workspace.dismiss()
    if not (selecting or exiting):
        show_profile(current_id,True)
    return True


def show_profile(focus=None,manual=False,step=0,settle_ms=0):
    """Only change editors for an explicit selection or a new revision."""
    global current_id
    if not workspace or workspace.saving:
        return
    box=workspace
    ident=focus if focus in rows else current_id if current_id in rows else next(iter(rows),None)
    card=rows.get(ident)
    rev=card.revision if card else 0
    key_id=card.key_id if card else ""
    if (box.active or box.loading) and box.profile_id==ident and box.revision==rev and box.key_id==key_id and not manual:
        return
    if box.active and box.dirty():
        status("已保留未保存的草稿。按 Esc 可放弃草稿并重新读取本地配置。",True)
        return
    current_id=ident
    if not overview:
        home.row_id=ident
    if box.loading:
        box.cancel_read()
    else:
        box.dismiss()
        if box.board.opened:
            box.board.close()
    box.profile_id,box.revision,box.key_id=ident,rev,key_id
    box.loading=True
    # The dial moves on every detent. Keep the previous editor inert and
    # skip database reads and DPAPI decryption for intermediate profiles.
    if step:
        box.board.state("切换中",None)
        shell.update(home.data,ident,step,action=4)
    else:
        sync_console()
    def populate(data,revision):
        box.begin(card,False,data,revision)
        sync_console()
    if not card:
        populate({},0)
        return
    epoch=box.session
    def failed(exc):
        if box.session==epoch:
            box.loading=False
            box.read_job=None
            box.clear_display()
            box.lock(True,friendly(exc)+"  ·  按 F5 重试")
            sync_console()
            status(friendly(exc),True)
    def waiting():
        if box.session==epoch and box.loading:
            box.lock(True,"正在切换到 "+ui.fit(card.name,font(14,True),px(210)))
    def loaded(result):
        if box.session==epoch:
            populate(*result)
            if step:
                shell.arrive()
    def apply():
        box.read_timer=box.pending_read=None
        if card.error:
            failed(core.Problem(card.error))
            return
        box.read_job=pool.submit(core.profile,ident)
        if not box.read_job.done():
            box.after(120,waiting)
        receive(box.read_job,loaded,failed,box,1)
    if step:
        box.pending_read=apply
        defer_dial(None if shell.scene.gripped else settle_ms)
    else:
        apply()


def defer_dial(delay):
    # A partial wheel tick also extends the gesture. Holding the dial suspends
    # the timer entirely, even if the drag has not crossed a detent yet.
    box=workspace
    if not box.pending_read:
        return
    if box.read_timer:
        box.after_cancel(box.read_timer)
        box.read_timer=None
    if delay is not None:
        box.read_timer=box.after(delay,box.pending_read) if delay else box.after_idle(box.pending_read)


def select_card(ident,step=0,settle_ms=0):
    if ident not in rows or (sheet and not close_sheet()):
        return
    hide_overview()
    if current_id==ident and workspace.active:
        win.focus_set()
        return
    if not leave_workbench(lambda:select_card(ident,step),selecting=True):
        return
    ids=list(rows)
    if not step and current_id in rows:
        step=ids.index(ident)-ids.index(current_id)
        if abs(step)>len(ids)/2:
            step+=-len(ids) if step>0 else len(ids)
    show_profile(ident,True,step,settle_ms)


def step_card(direction,settle_ms=DIAL_READ_DELAY_MS):
    ids=list(rows)
    if len(ids)>1:
        index=ids.index(current_id) if current_id in rows else 0
        select_card(ids[(index+direction)%len(ids)],direction,settle_ms)


def pick(key):
    if key is ACTION:
        mode=key_mode()
        if mode==3:
            escape()
        elif mode==2:
            save_current()
        elif mode in (0,1):
            fire()
    elif key is NEW:
        if not sheet or close_sheet():
            edit_profile()
    elif key is SEARCH:
        if not inspector and not getattr(sheet or workspace,"saving",False):
            hide_overview() if overview else search_profiles()
    elif key is OPTIONS:
        box=sheet or workspace
        if not inspector and not overview and hasattr(box,"board") and box.active and box.ready:
            box.board.branch(2)
    elif key==current_id and not sheet and not overview:
        fire()
    else:
        select_card(key)


def launch_selected(card):
    if card and card.error:
        messagebox.showinfo(card.name,card.error,parent=win)
        return
    if not card or not permit(card)[0]:
        return
    if card.id==current_id and workspace.active and workspace.dirty() and not active.get(card.root):
        if not messagebox.askokcancel("启动已保存版本","有尚未保存的修改。确定使用上次保存的配置启动？",parent=win):
            return
    shell.fire()
    open_one(card)


def fire():
    if not sheet and not overview and workspace.active and workspace.ready and workspace.profile_id==current_id:
        launch_selected(rows.get(current_id))


def more():
    if overview:
        home.more(None)
    elif not sheet and current_id in rows:
        row_menu(rows[current_id])
    else:
        options()


def escape():
    if inspector:
        inspector.dismiss()
        return
    box=sheet or workspace
    if not overview and hasattr(box,"board") and box.board.opened:
        box.board.close()
    elif sheet:
        close_sheet()
    elif overview:
        hide_overview()
    elif workspace.active and workspace.dirty():
        leave_workbench(lambda:None)
    else:
        win.focus_set()


def keyboard(event):
    if sheet or overview or not (event.widget is win or isinstance(event.widget,tk.Frame)):
        return
    if event.keysym=="Return":
        fire()
    else:
        step_card(-1 if event.keysym in ("Left","Up") else 1)
    return "break"


def save_current():
    box=sheet or workspace
    if not overview and hasattr(box,"save") and box.active:
        box.save()
    return "break"


def tab_number(n):
    box=sheet or workspace
    if (not overview and hasattr(box,"tuning") and box.active and not box.loading and
            not box.saving and box.tuning.book.tab(n,"state")=="normal"):
        if n==0:
            box.board.close()
        elif box.board.opened and box.tuning.rail.branch==n:
            box.board.focus_branch(n)
        else:
            box.board.branch(n)


def layout_client():
    x,y,r,b=SCREEN
    client.place(relx=x,rely=y,relwidth=r-x,relheight=b-y)


def key_mode():
    if inspector or overview or (sheet and sheet is not editor_box):
        return 3
    box=sheet or workspace
    if not box.active or not box.ready or box.loading or box.saving:
        return 4
    if sheet or current_id not in rows:
        return 2
    if not permit(rows[current_id])[0]:
        return 4
    return int(bool(active.get(rows[current_id].root)))


def signals(now):
    box=sheet or workspace
    if not inspector and not overview and hasattr(box,"board"):
        options=int(box.board.opened and box.tuning.rail.branch==2) if box.active and box.ready else -1
        age=now-box.board.drawer_time if ui.MOTION else 10
        feedback=(*box.board.feedback(now),options,-1 if box.saving else 0,
                  box.tuning.rail.branch,age,float(box.loading),*box.board.chips(now))
        return box.board.signals(now),box.board.animating(now),key_mode(),feedback
    area=[stage.winfo_rootx()-win.winfo_rootx(),stage.winfo_rooty()-win.winfo_rooty(),
          stage.winfo_width(),stage.winfo_height()]
    feedback=(-1,-100,10,-100,-1,-1 if inspector else int(overview))
    return [*(v/ui.SCALE for v in area),0,0,0,0,-1,10,1,2],False,key_mode(),feedback


def main():
    global strip,win,logo,home,pool,launch_pool,monitor_pool,network_pool,preview_pool,paint_pool,workers,warm_jobs
    global stage,shoulder,workspace,shell,foot,client
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Co-exdoC.Launcher")
    win = tk.Tk()
    win.withdraw()
    win.title("Co-exdoC   ·   多开管理器")
    ui.setup(win)
    logo = load_logo()
    fit_window(win)
    pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="direct")
    # A slow app-server readiness check for one key must not hold up another.
    # Batch starts and quits still use their own sequential schedulers.
    launch_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="start")
    monitor_pool=ThreadPoolExecutor(1,"process")
    network_pool=ThreadPoolExecutor(2,"models")
    preview_pool=ThreadPoolExecutor(1,"preview")
    paint_pool=ThreadPoolExecutor(1,"paint")
    workers=(pool,launch_pool,monitor_pool,network_pool,preview_pool,paint_pool)
    warm_jobs={}
    ttk.Style(win).theme_use("clam")
    appearance(initial_theme())
    win.configure(bg=paper)
    commands={"search":search_profiles,"preview":view_link,"import":import_cards,
              "archive":archives,"all":open_all,"power":close_all,"more":more,
              "sync":lambda:refresh(True),"moon":lambda:home.toggle(False),"options":options,
              "min":lambda:shell.minimize(),"close":request_exit}
    canvas=tk.Canvas(win,highlightthickness=0,bd=0,bg=paper)
    canvas.place(x=0,y=0,relwidth=1,relheight=1)
    for event in ("<Motion>","<Leave>","<ButtonPress-1>","<ButtonRelease-1>","<MouseWheel>"):
        canvas.bind(event,surface_input)
    client=tk.Frame(win,bg=paper)
    layout_client()
    shoulder=Shoulder(client,commands,hint)
    shoulder.pack(fill="x")
    foot=Legend(shoulder)
    foot.place(relx=.335,relwidth=.665,width=-px(490),relheight=1)
    strip=tk.Frame(client,bg=paper)
    stage=board.Surface(client)
    stage.pack(fill="both",expand=True)
    home=Deck(stage,logo,{"preview":view_link,"import":import_cards,"new":edit_profile,
              "more":row_menu,"archives":archives,"check":check_environment,"options":options,
              "edit":edit_profile,"open":launch_selected,"all":open_all,"refresh":lambda:refresh(True),
              "quit":close_one,"quit_all":close_all,"back":hide_overview,
              "theme":appearance,"warm":warm},ui.DARK)
    studio.styles(win,palette)
    workspace=build_editor(True)
    workspace.place(x=0,y=0,relwidth=1,relheight=1)
    workspace.lock(True)
    stage.bind("<Configure>",lambda e:win.after_idle(redraw_client),add="+")
    win.bindtags(("MainWindow",*win.bindtags()))
    win.bind_class("MainWindow","<Configure>",display_changed)
    win.bind("<Tab>",tab_focus)
    win.bind("<Shift-Tab>",tab_focus)
    win.bind("<MouseWheel>",wheel_scroll)
    win.bind("<Control-Shift-Z>",lambda e:undo_close() if exit_timer else None)
    win.bind("<Escape>",lambda e:escape())
    win.bind("<Control-Return>",lambda e:save_current())
    win.bind("<F6>",lambda e:keyboard_list())
    win.bind("<F5>",lambda e:refresh(True))
    win.bind("<Control-k>",lambda e:search_profiles())
    win.bind("<Control-n>",lambda e:edit_profile() if not sheet else None)
    win.bind("<Control-t>",lambda e:home.toggle(False))
    win.bind("<Shift-F10>",lambda e:more() if not overview else None)
    for key in ("Left","Up","Right","Down","Return"):
        win.bind("<"+key+">",keyboard)
    for index in range(3):
        win.bind(f"<Control-Key-{index+1}>",lambda e,n=index:tab_number(n))
    update_rows()
    status("正在加载实例和检查进程…")
    win.protocol("WM_DELETE_WINDOW",request_exit)
    # Materialize Tk's wrapper while withdrawn. No opaque rectangle can
    # appear on the desktop during shader compilation or texture upload.
    win.update_idletasks()
    # Before the first native Map Tk may still report a one-pixel stage.
    _,_,width,height=viewport(tuple(map(px,DEFAULT)))
    home.begin(width-px(44),height-px(75))
    shell=Shell(win,home,dict(pick=pick,step=step_card,defer=defer_dial,hint=slot_hint,
                              exit=request_exit,focus=win.focus_set,signals=signals),canvas,client)
    win.deiconify()
    win.update_idletasks()
    win.focus_set()
    refresh()
    scan()
    model_source()
    win.after(4000,tick)
    win.mainloop()


if __name__=="__main__":
    main()

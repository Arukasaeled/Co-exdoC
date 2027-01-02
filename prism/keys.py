"""Manage key aliases inside the workbench without reading stored secrets into Tk."""
import tkinter as tk
from tkinter import messagebox, ttk

from prism import controls as ui
from prism.controls import Button, font, px


class KeyPanel(tk.Frame):
    def __init__(self,parent,card,colors,state,permit,choose,write,back):
        super().__init__(parent,bg=ui.PAPER)
        self.card=card
        self.state_for,self.permit=state,permit
        self.choose,self.write,self.back=choose,write,back
        self.targets=list(card.targets())
        self.saving=False
        self.colors=colors
        self.place(x=px(22),y=px(10),relwidth=1,width=-px(44),relheight=1,height=-px(20))
        self.lift()
        def caption(parent,text,size=13,bold=False,color=None):
            return tk.Label(parent,text=text,anchor="w",font=font(size,bold),padx=0,pady=0,
                            bg=ui.PAPER,fg=color or ui.INK)
        header=tk.Frame(self,bg=ui.PAPER)
        header.pack(fill="x",padx=px(14),pady=(px(6),px(8)))
        caption(header,"多 Key",18,True,ui.ACCENT).pack(side="left")
        caption(header,ui.fit(card.name+"  /  "+card.host,font(13),px(480))).pack(side="left",padx=px(18))
        self.back_button=Button(header,"返回",self.dismiss,small=True)
        self.back_button.pack(side="right")
        self.add=Button(header,"新增 Key",lambda:self.edit(None),kind="tint",small=True)
        self.add.pack(side="right",padx=px(10))
        self.notice=caption(self,"",12,color=ui.MUTED)
        self.notice.pack(side="bottom",fill="x",padx=px(14),pady=px(6))
        body=tk.Frame(self,bg=ui.PAPER)
        body.pack(fill="both",expand=True,padx=px(14))
        left=tk.Frame(body,bg=ui.PAPER)
        left.place(relwidth=.54,relheight=1)
        right=tk.Frame(body,bg=ui.PAPER)
        right.place(relx=.57,relwidth=.43,relheight=1)
        controls=tk.Frame(left,bg=ui.PAPER)
        controls.pack(side="bottom",fill="x",pady=(px(8),0))
        self.use=Button(controls,"选用",lambda:self.act("use"),small=True)
        self.start=Button(controls,"启动直连",lambda:self.act("start"),kind="switch",small=True)
        self.stop=Button(controls,"关闭窗口",lambda:self.act("close"),small=True)
        self.start.pack(side="left")
        self.use.pack(side="left",padx=px(8))
        self.stop.pack(side="right")
        style=ttk.Style(self)
        style.configure("Keys.Treeview",background=colors["field"],fieldbackground=colors["field"],
                        foreground=ui.INK,borderwidth=0,font=font(13),rowheight=px(36))
        style.map("Keys.Treeview",background=[("selected",colors["on"])],foreground=[("selected",ui.ACCENT)])
        self.list=ttk.Treeview(left,show="",columns=("name","state","pid"),selectmode="browse",
                               style="Keys.Treeview",height=2)
        for column,width in (("name",194),("state",76),("pid",105)):
            self.list.column(column,width=px(width),stretch=column=="name",anchor="w")
        bar=ttk.Scrollbar(left,command=self.list.yview,style="Slim.Vertical.TScrollbar")
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right",fill="y")
        self.list.pack(fill="both",expand=True)
        for i in range(len(self.targets)):
            self.list.insert("","end",iid=str(i))
        self.name=tk.StringVar(self)
        self.secret=tk.StringVar(self)
        edit_bar=tk.Frame(right,bg=ui.PAPER)
        edit_bar.pack(side="bottom",fill="x")
        self.save_button=Button(edit_bar,"保存并选用",self.save,True,small=True)
        self.remove=Button(edit_bar,"移除 Key",lambda:self.save(True),small=True)
        self.save_button.pack(side="right")
        self.remove.pack(side="left")
        caption(right,"别名",13,True).pack(fill="x")
        self.alias=ttk.Entry(right,textvariable=self.name,font=font(),style="Settings.TEntry")
        self.alias.pack(fill="x",pady=(px(3),px(8)))
        self.prompt=caption(right,"",13,True)
        self.prompt.pack(fill="x")
        self.entry=ttk.Entry(right,textvariable=self.secret,font=font(),style="Settings.TEntry",
                             show="●",exportselection=False)
        self.entry.pack(fill="x",pady=px(3))
        self.edit(next(i for i,c in enumerate(self.targets) if c.key_id==card.key_id))
        self.list.bind("<<TreeviewSelect>>",self.select)
        self.list.bind("<Return>",lambda e:self.act("use"))
        self.list.bind("<Double-1>",lambda e:self.act("use"))
        for var in (self.name,self.secret):
            ui.watch(self,var,self.actions)
        # Keep global shortcuts and the main editor out of the modal tab order.
        self.order=(self.list,self.start,self.use,self.stop,self.add,self.alias,self.entry,
                    self.save_button,self.remove,self.back_button)
        top=str(self.winfo_toplevel())
        for widget in (*self.order,bar):
            widget.bindtags(tuple(tag for tag in widget.bindtags() if tag!=top))
            widget.bind("<Escape>",self.dismiss)
            widget.bind("<Alt-F4>",self.dismiss)
            widget.bind("<Control-Return>",lambda e:self.save())
            if widget is not bar:
                widget.bind("<Tab>",self.tab)
                widget.bind("<Shift-Tab>",self.tab)
        self.grab_set()
        self.list.focus_set()

    def tab(self,event):
        direction=-1 if event.state&1 else 1
        start=self.order.index(event.widget)
        for n in range(1,len(self.order)+1):
            widget=self.order[(start+n*direction)%len(self.order)]
            if widget is self.list or str(widget["state"]) not in ("disabled","readonly"):
                widget.focus_set()
                break
        return "break"

    def dirty(self):
        return bool(self.secret.get() or self.name.get()!=self.original)

    def leave(self):
        return not self.saving and (not self.dirty() or messagebox.askokcancel(
            "未保存的 Key","放弃当前别名或密钥的修改？",parent=self))

    def dismiss(self,event=None):
        if self.leave():
            self.back()
        return "break"

    def select(self,event):
        picked=self.list.selection()
        if picked and int(picked[0])!=self.index:
            self.edit(int(picked[0]))

    def mark(self):
        if self.index is None:
            self.list.selection_remove(*self.list.selection())
        else:
            key=str(self.index)
            self.list.selection_set(key)
            self.list.focus(key)
            self.list.see(key)

    def edit(self,index):
        if hasattr(self,"index") and not self.leave():
            self.mark()
            return
        self.index=index
        self.target=self.targets[index] if index is not None else None
        self.original=self.target.key_name if self.target else ""
        self.name.set(self.original)
        self.secret.set("")
        self.prompt.configure(text="API Key  ·  留空沿用已保存的密钥" if self.target else "API Key  ·  必填")
        self.report("共用接口、请求头和模型设置。每个 Key 使用独立窗口与会话，密钥由 Windows 加密保存。")
        self.mark()
        self.refresh()
        if index is None:
            self.alias.focus_set()

    def report(self,text,error=False):
        self.notice.configure(text=text,fg=self.colors["alert"] if error else ui.MUTED)

    def refresh(self):
        for i,c in enumerate(self.targets):
            pid,state=self.state_for(c)
            name=("●  " if c.key_id==self.card.key_id else "    ")+c.key_name
            self.list.item(str(i),values=(name,state,f"PID {pid}" if pid else ""))
        self.actions()

    def actions(self,*_):
        c=self.target
        pid,state=self.state_for(c) if c else (None,"")
        launch,quit_window=self.permit(c) if c else (False,False)
        blocked=self.saving or self.dirty()
        self.start.set_action("切回窗口" if pid else "启动直连",blocked or not launch)
        self.stop.set_action("关闭窗口",blocked or not quit_window)
        self.use.set_action("选用",blocked or not c)
        self.remove.set_action("移除 Key",blocked or not c or not c.key_id or state!="未启动")
        self.save_button.set_action("正在保存" if self.saving else "保存并选用",self.saving or not self.dirty())
        self.add.set_action("新增 Key",self.saving or not c)
        self.back_button.set_action("返回",self.saving)
        self.alias.configure(state="disabled" if self.saving else "readonly" if self.index==0 else "normal")
        self.entry.configure(state="disabled" if self.saving else "normal")

    def act(self,action):
        if self.target and not self.saving and not self.dirty():
            self.choose(self.target,action)
        return "break"

    def save(self,remove=False):
        if self.saving or (not remove and not self.dirty()):
            return "break"
        if remove and (not self.target or not self.target.key_id or self.dirty() or not messagebox.askokcancel(
                "移除 Key",f"移除「{self.target.key_name}」的密钥？本机会话目录会保留。重新添加将使用新目录。",parent=self)):
            return "break"
        name,secret=self.name.get().strip(),self.secret.get().strip()
        if not name or (not self.target and not secret):
            self.report("请填写别名和 API Key。",True)
            (self.alias if not name else self.entry).focus_set()
            return "break"
        self.saving=True
        self.actions()
        self.write(self.target.key_id if self.target else None,name,secret,remove)
        return "break"

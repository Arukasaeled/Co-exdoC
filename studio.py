"""Editor visuals shared by connection, model and instance settings."""
import time
import tkinter as tk
from tkinter import ttk

import controls as ui
from controls import px,font


def styles(win,c):
    style=ttk.Style(win)
    style.configure("TCombobox",bordercolor=c["field"],lightcolor=c["field"],darkcolor=c["field"])
    key=("Night" if ui.DARK else "Day")+str(px(96))
    def surface(name,*states):
        element=key+name
        if element not in style.element_names():
            # Ttk repeats the center of nine-slice images for every pixel of the field.
            # Keep a large opaque center so ordinary inputs need only one tile.
            w,h=(432,48) if name=="Field" else (112,40)
            images=[ui.svg(w,h,ui.rounded(w,h,7,fill,stroke)) for _,fill,stroke in states]
            setattr(win,element,images)
            variants=[(state,im) for (state,_,_),im in zip(states[1:],images[1:])]
            style.element_create(element,"image",images[0],*variants,border=px(8),width=px(20),height=px(20),sticky="nswe")
        return element
    field=surface("Field",("",c["field"],c["edge"]),("focus",c["field"],c["accent"]),("active",c["field"],c["muted"]))
    if key+"Chevron" not in style.element_names():
        arrow=ui.svg(16,14,f'<path d="M3 5L8 10L13 5" stroke="{ui.MUTED}" fill="none" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>')
        setattr(win,key+"Chevron",arrow)
        style.element_create(key+"Chevron","image",arrow)
    for name in ("Entry","Combobox"):
        s="Settings.T"+name
        children=[(name+".textarea",{"sticky":"nswe"})]
        if name=="Combobox":
            children.insert(0,(key+"Chevron",{"side":"right","sticky":""}))
        style.layout(s,[(field,{"sticky":"nswe","children":[(name+".padding",{"sticky":"nswe","children":children})]})])
        style.configure(s,padding=(px(3),0),background=c["field"],fieldbackground=c["field"],
                        foreground=c["ink"],insertcolor=c["accent"],arrowcolor=c["muted"],
                        arrowsize=px(14),borderwidth=0,relief="flat")
        style.map(s,fieldbackground=[("readonly",c["field"])],foreground=[("readonly",c["ink"])])
    chip=surface("Effort",("",c["field"],c["edge"]),("focus",c["on"],c["accent"]),
                 ("selected",c["on"],c["on"]),("active",c["hover"],c["edge"]))
    style.layout("Effort.TCheckbutton",[(chip,{"sticky":"nswe","children":[("Checkbutton.label",{"sticky":""})]})])
    style.configure("Effort.TCheckbutton",font=font(12,True,"Segoe UI"),anchor="center",foreground=c["muted"],background=ui.PAPER)
    style.map("Effort.TCheckbutton",foreground=[("selected",c["accent"])])
    style.layout("Settings.TNotebook",[("null",{"sticky":"nswe"})])
    style.layout("Settings.TNotebook.Tab",[("null",{"sticky":""})])
    style.configure("Settings.TNotebook",background=ui.PAPER,borderwidth=0,tabmargins=0)
    style.configure("Settings.TNotebook.Tab",padding=0,expand=0)
    style.layout("Models.Treeview",[("Treeview.treearea",{"sticky":"nswe"})])
    style.layout("Models.Treeview.Item",[("Treeitem.padding",{"sticky":"nswe","children":[
        ("Treeitem.image",{"side":"left","sticky":"ns"}),("Treeitem.text",{"sticky":"nswe"})]})])
    style.configure("Models.Treeview",background=ui.BG,fieldbackground=ui.BG,foreground=ui.INK,
                    font=font(13),rowheight=px(35),borderwidth=0,indent=0)
    style.map("Models.Treeview",background=[("selected",c["on"])],foreground=[("selected",ui.ACCENT)])
    style.layout("Slim.Vertical.TScrollbar",[("Vertical.Scrollbar.trough",{"sticky":"ns","children":[
        ("Vertical.Scrollbar.thumb",{"sticky":"nswe","expand":"1"})]})])
    style.configure("Slim.Vertical.TScrollbar",width=px(7),troughcolor=ui.PAPER,background=c["edge"],borderwidth=0,
                    lightcolor=c["edge"],darkcolor=c["edge"],bordercolor=ui.PAPER,arrowsize=px(7))


class TabRail(tk.Canvas):
    titles=("连接设置","模型参数","实例选项")
    def __init__(self,parent,book):
        super().__init__(parent,bg=ui.PAPER,height=px(41),highlightthickness=0,takefocus=True,width=1)
        self.book=book
        self.position=0.
        self.job=None
        self.labels=[]
        self.mouse=False
        self.bind("<Configure>",self.draw)
        self.bind("<Button-1>",self.click)
        self.bind("<Motion>",self.hover)
        self.bind("<Leave>",self.leave)
        self.bind("<Left>",lambda _:self.advance(-1))
        self.bind("<Right>",lambda _:self.advance(1))
        self.bind("<FocusIn>",lambda _:self.colors())
        self.bind("<FocusOut>",lambda _:self.colors())
        self.bind("<Unmap>",self.cancel)
        self.book.bind("<<NotebookTabChanged>>",self.changed,add="+")

    def draw(self,event=None):
        self.delete("all")
        self.configure(height=px(41),bg=ui.PAPER)
        self.create_line(0,px(40),self.winfo_width(),px(40),fill=ui.LINE)
        self.bar=self.create_line(0,0,1,0,width=px(3),fill=ui.ACCENT,capstyle="round")
        self.labels=[self.create_text(px(34+110*i),px(18),text=title,font=font(14,True))
                     for i,title in enumerate(self.titles)]
        self.move_bar(self.position)
        self.colors()

    def move_bar(self,x):
        self.position=x
        if self.labels:
            self.coords(self.bar,px(2+110*x),px(39),px(66+110*x),px(39))

    def colors(self,over=None):
        self.delete("kbd")
        for i,label in enumerate(self.labels):
            active=i==self.book.index("current")
            enabled=self.book.tab(i,"state")=="normal"
            self.itemconfigure(label,fill=ui.ACCENT if active else ui.LINE if not enabled else ui.INK if i==over else ui.MUTED)
            if active and self.focus_get()==self and not self.mouse:
                self.create_rectangle(px(110*i),px(3),px(110*i+68),px(33),outline=ui.ACCENT,dash=(2,2),tags="kbd")

    def hit(self,event):
        i=(event.x+px(16))//px(110)
        if 0<=i<3 and self.book.tab(i,"state")=="normal" and event.x<=px(86+110*i):
            return i

    def hover(self,event):
        over=self.hit(event)
        if over!=getattr(self,"over",None):
            self.over=over
            self.configure(cursor="hand2" if over is not None else "")
            self.colors(over)

    def leave(self,e):
        self.over=None
        self.colors()

    def advance(self,step):
        i=self.book.index("current")
        for _ in self.titles:
            i=(i+step)%3
            if self.book.tab(i,"state")=="normal":
                self.book.select(i)
                break
        return "break"

    def click(self,e):
        i=self.hit(e)
        if i is not None and i!=self.book.index("current"):
            self.mouse=True
            self.book.focus_set()
            self.book.select(i)

    def cancel(self,event=None):
        if self.job:
            self.after_cancel(self.job)
            self.job=None
        if event:
            self.move_bar(self.book.index("current"))

    def changed(self,event):
        self.cancel()
        self.colors()
        destination=self.book.index("current")
        start=self.position
        animated=ui.MOTION and self.mouse and self.winfo_ismapped()
        self.mouse=False
        when=time.perf_counter()
        def step():
            t=min(1,(time.perf_counter()-when)/.16) if animated and ui.MOTION else 1
            self.move_bar(destination+(start-destination)*(1-t)**3)
            self.job=self.after(12,step) if t<1 else None
        step()


class ModelList(ttk.Treeview):
    """Keep one native item per model. Filtering only changes the visible children."""
    def __init__(self,parent):
        super().__init__(parent,show="tree",selectmode="browse",style="Models.Treeview",cursor="hand2")
        self.column("#0",width=1,minwidth=0,stretch=True)
        self.items={}
        self.visible=[]
        self.icons=[]
        self.bind("<Motion>",self.hover)
        self.bind("<Leave>",lambda e:self.hover(None))
        self.over=""

    def reset(self):
        if self.items:
            self.delete(*self.items)
        self.items.clear()
        self.visible=[]
        self.over=""
        self.icons=[]

    def hover(self,e):
        row=self.identify_row(e.y) if e else ""
        if row!=self.over:
            if self.over:
                self.item(self.over,tags=())
            if row:
                self.item(row,tags=("over",))
            self.over=row

    def refresh(self,slugs,picked,default,changed,active,scroll,current):
        if not self.icons:
            self.tag_configure("over",background=ui.HOVER)
            for on in (False,True):
                fill="#5064e5" if on else ui.PAPER
                stroke=fill if on else ui.MUTED
                path='<path d="M10 12l3 3 6-7" fill="none" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' if on else ""
                self.icons.append(ui.svg(29,24,f'<rect x="7" y="5" width="14" height="14" rx="4" fill="{fill}" stroke="{stroke}"/>'+path))
        for i,slug in enumerate(slugs):
            state=(slug in picked,slug==default,slug in changed,slug==current and slug!=active)
            if self.items.get(slug)==state:
                continue
            text=slug+("  ★" if slug==default else "")+("  •" if slug in changed else "")+("   编辑中" if state[3] else "")
            options=dict(text=text,image=self.icons[int(state[0])])
            if slug in self.items:
                self.item(slug,**options)
            else:
                self.insert("","end",iid=slug,**options)
            self.items[slug]=state
        if self.visible!=slugs:
            self.set_children("",*slugs)
            self.visible=slugs
        if active:
            if self.focus()!=active:
                self.focus(active)
            if self.selection()!=(active,):
                self.selection_set(active)
            if scroll:
                self.see(active)

    def index(self,item):
        return super().index(self.focus() if item=="active" else item)

    def bbox(self,item,column=None):
        if isinstance(item,int):
            item=self.visible[item]
        return super().bbox(item,column)

def emblem():
    # Three panes, with a single shared edge.
    return ui.svg(38,38,ui.rounded(38,38,12,"#304370" if ui.DARK else "#e8edff")+
        '<path d="M6 22L19 15L32 22L19 30Z" fill="#4859dd"/>'
        '<path d="M6 18L19 11L32 18L19 26Z" fill="#7688fa" stroke="#dde6ff" stroke-width=".8"/>'
        '<path d="M6 14L19 7L32 14L19 22Z" fill="#a7caff" stroke="#f1f6ff" stroke-width="1"/>'
        '<path d="M19 7L32 14L19 22Z" fill="#6682f1"/>'
        '<path d="M25 10V16M22 13H28" stroke="white" stroke-width="1.5" stroke-linecap="round"/>')


class Route(tk.Canvas):
    """Local-only summary. A short pulse tracks edits, never connection status."""
    def __init__(self,parent,fields):
        super().__init__(parent,bg=ui.PAPER,width=1,height=px(86),highlightthickness=0)
        self.fields=fields
        self.job=self.pending=None
        self.previous=None
        for key in ("name","url","model"):
            fields[key].trace_add("write",self.schedule)
        self.bind("<Configure>",lambda _:self.draw())
        self.bind("<Map>",lambda _:self.draw())
        self.bind("<Unmap>",self.stop)

    def stop(self,event=None):
        for handle in (self.job,self.pending):
            if handle:
                self.after_cancel(handle)
        self.job=self.pending=None
        self.delete("pulse")

    def schedule(self,*args):
        if self.winfo_ismapped() and not self.pending:
            self.pending=self.after_idle(self.update_route)

    def update_route(self):
        self.pending=None
        if self.winfo_ismapped():
            self.draw(True)

    def draw(self,animate=False):
        from urllib.parse import urlsplit
        try:
            host=urlsplit(self.fields["url"].get().strip()).hostname
        except ValueError:
            host=None
        values=(self.fields["name"].get().strip() or "未命名实例",host or "待填写地址",
                self.fields["model"].get().strip() or "待选择模型")
        changed=self.previous!=values
        if animate and not changed:
            return
        self.previous=values
        self.stop()
        if animate:
            for i,value in enumerate(values):
                self.itemconfigure("value"+str(i),text=ui.fit(value,font(13,True),int(self.winfo_width()*.294)))
            if ui.MOTION and hasattr(self,"centers"):
                self.pulse()
            return
        self.delete("all")
        w=self.winfo_width()
        if w<100:
            return
        dark=ui.DARK
        self.configure(bg=ui.PAPER,height=px(86))
        fill="#202f4a" if dark else "#eef2ff"
        self.back=ui.svg(round(w/ui.SCALE),86,ui.rounded(round(w/ui.SCALE),86,12,fill))
        self.create_image(0,0,anchor="nw",image=self.back)
        self.centers=centers=[round(w*v) for v in (.16,.5,.84)]
        y=px(23)
        for a,b in zip(centers,centers[1:]):
            self.create_line(a+px(19),y,b-px(19),y,fill="#53698c" if dark else "#b8c5eb",dash=(px(4),px(4)))
        self.icons=[]
        for x,icon,title,value in zip(centers,("folder","link","layers"),("实例","接口域名","启动模型"),values):
            image=ui.icon(icon,17,ui.ACCENT)
            self.icons.append(image)
            self.create_image(x,y,image=image)
            self.create_text(x,px(46),text=ui.fit(value,font(13,True),int(w*.294)),fill=ui.INK,font=font(13,True),tags="value"+str(centers.index(x)))
            self.create_text(x,px(66),text=title,fill=ui.MUTED,font=font(11))

    def pulse(self):
        centers=self.centers
        y=px(23)
        dot=self.create_oval(0,0,0,0,tags="pulse",fill=ui.ACCENT,width=0)
        start=time.perf_counter()
        def frame():
            t=min(1,(time.perf_counter()-start)/.24)
            if t>=1 or not ui.MOTION:
                self.job=None
                self.delete(dot)
                return
            x=centers[0]+(centers[2]-centers[0])*(1-(1-t)**2)
            r=px(3) if min(abs(x-p) for p in centers)>px(15) else 0
            self.coords(dot,x-r,y-r,x+r,y+r)
            self.job=self.after(14,frame)
        frame()

class ScrollArea(tk.Canvas):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.job=None
        self.bind("<Unmap>",self.cancel)

    def cancel(self,event=None):
        if self.job:
            self.after_cancel(self.job)
            self.job=None

    def glide(self,ticks):
        first,last=self.yview()
        if last-first>=1:
            return
        delta=px(54)*ticks*(last-first)/self.winfo_height()
        start=self.target if self.job and (self.target-first)*delta>0 else first
        self.cancel()
        self.target=max(0,min(1-(last-first),start+delta))
        when=time.perf_counter()
        def frame():
            t=min(1,(time.perf_counter()-when)/.125) if ui.MOTION else 1
            self.yview_moveto(self.target+(first-self.target)*(1-t)**3)
            self.job=self.after(12,frame) if t<1 else None
        frame()

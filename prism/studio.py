"""Editor visuals shared by connection, model and instance settings."""
import time
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from prism import controls as ui
from prism.frost import enamel
from prism.scene import spring
from prism.scroll import RowGlide
from prism.board import Surface
from prism.controls import px,font


def styles(win,c):
    style=ttk.Style(win)
    style.configure("TCombobox",bordercolor=c["field"],lightcolor=c["field"],darkcolor=c["field"])
    key=("Night" if ui.DARK else "Day")+str(px(96))
    def surface(name,w,h,states,border):
        element=key+name
        if element not in style.element_names():
            images=[ImageTk.PhotoImage(enamel(name,w,h,ui.SCALE,ui.DARK,state),master=win)
                    for state in ("",*states)]
            setattr(win,element,images)
            variants=[(*state.split(),image) for state,image in zip(states,images[1:])]
            style.element_create(element,"image",images[0],*variants,border=tuple(map(px,border)),
                                 width=px(20),height=px(20),sticky="nswe")
        return element
    field=surface("Field",432,36,("focus","active"),(8,8,8,8))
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
        # The four live sockets have their recesses in the GPU pass. A solid
        # native field keeps selection, the caret and the whole text area live.
        gate="Gate."+s
        style.layout(gate,[("Entry.field",{"sticky":"nswe","children":[(name+".padding",{"sticky":"nswe","children":children})]})])
        style.configure(gate,bordercolor=c["field"],lightcolor=c["field"],darkcolor=c["field"])
        style.map(gate,**{k:[("focus",c["field"])] for k in ("bordercolor","lightcolor","darkcolor")})
    chip=surface("Effort",112,36,("pressed","selected","focus","active"),(8,9,8,9))
    style.layout("Effort.TCheckbutton",[(chip,{"sticky":"nswe","children":[("Checkbutton.label",{"sticky":""})]})])
    style.configure("Effort.TCheckbutton",font=font(12,True,"Segoe UI"),anchor="center",foreground=c["muted"],background=ui.CLEAR)
    style.map("Effort.TCheckbutton",foreground=[("selected",c["accent"])],
              background=[("active",ui.CLEAR),("selected",ui.CLEAR)])
    style.layout("Settings.TNotebook",[("null",{"sticky":"nswe"})])
    style.layout("Settings.TNotebook.Tab",[("null",{"sticky":""})])
    style.configure("Settings.TNotebook",background=ui.CLEAR,borderwidth=0,tabmargins=0)
    style.configure("Settings.TNotebook.Tab",padding=0,expand=0)
    style.layout("Models.Treeview",[("Treeview.padding",{"sticky":"nswe","children":[
        ("Treeview.treearea",{"sticky":"nswe"})]})])
    # D3D draws the key bed. Tk only repaints the text and two native targets.
    style.layout("Models.Treeview.Row",[("null",{"sticky":"nswe"})])
    style.layout("Models.Treeview.Item",[("Treeitem.padding",{"sticky":"nswe","children":[
        ("Treeitem.image",{"side":"left","sticky":"ns"}),("Treeitem.text",{"sticky":"nswe"})]})])
    style.configure("Models.Treeview",background=ui.CLEAR,fieldbackground=ui.CLEAR,foreground=ui.INK,
                    font=font(14),rowheight=px(ModelList.PITCH),borderwidth=0,indent=0)
    style.map("Models.Treeview",background=[("selected",ui.CLEAR)],foreground=[("selected",ui.INK)])
    style.layout("Slim.Vertical.TScrollbar",[("Vertical.Scrollbar.trough",{"sticky":"ns","children":[
        ("Vertical.Scrollbar.thumb",{"sticky":"nswe","expand":"1"})]})])
    style.configure("Slim.Vertical.TScrollbar",width=px(7),troughcolor=ui.PAPER,background=c["edge"],borderwidth=0,
                    lightcolor=c["edge"],darkcolor=c["edge"],bordercolor=ui.PAPER,arrowsize=px(7))


class TabRail(Surface):
    """Native legends and keyboard focus over the four moving GPU switches."""
    draggable=False
    titles=("请求头 JSON","模型参数","实例选项","其他模型")
    branch=-1
    def __init__(self,parent,book):
        super().__init__(parent,height=px(40),takefocus=True,width=1)
        self.book=book
        self.position=0.
        self.job=None
        self.labels=[]
        self.mouse=False
        self.over=self.pressed=self.size=None
        self.contact=-1
        self.lifted_at=-10.
        self.bind("<Configure>",self.draw,add="+")
        self.bind("<Button-1>",self.click)
        self.bind("<ButtonRelease-1>",self.release)
        self.bind("<Motion>",self.hover)
        self.bind("<Leave>",self.leave)
        self.bind("<Left>",lambda _:self.advance(-1))
        self.bind("<Right>",lambda _:self.advance(1))
        self.bind("<FocusIn>",lambda _:self.colors())
        self.bind("<FocusOut>",lambda _:self.colors())
        self.bind("<Unmap>",self.cancel)
        self.bind("<Return>",lambda e:self.activate())
        self.bind("<space>",lambda e:self.activate())
        self.bind("<Control-Return>",lambda e:None)

    def draw(self,event=None):
        size=self.winfo_width(),ui.SCALE,ui.DARK
        if size==self.size or size[0]<px(120):
            return
        self.size=size
        self.delete("tab")
        self.pitch=self.winfo_width()/4
        self.labels=[]
        for i,title in enumerate(self.titles):
            x=self.pitch*(i+.5)
            self.labels.append(self.create_text(x,px(18),text=title,font=font(13,True),tags="tab"))
        self.bar=self.create_line(0,0,1,0,width=px(2),fill=ui.ACCENT,capstyle="round",tags="tab")
        self.move_bar(self.position)
        self.colors()

    def move_bar(self,x):
        self.position=x
        if self.labels:
            self.coords(self.bar,self.pitch*(x+.27),px(31),self.pitch*(x+.73),px(31))
            self.itemconfigure(self.bar,state="hidden" if self.branch<0 else "normal")

    def colors(self):
        self.delete("kbd")
        for i,label in enumerate(self.labels):
            active=i==self.branch
            enabled=i==3 or self.book.tab(i,"state")=="normal"
            down=i==self.pressed and enabled
            self.coords(label,self.pitch*(i+.5),px(20 if down and ui.MOTION else 18))
            self.itemconfigure(label,fill=ui.ACCENT if active or down else ui.INK if enabled else ui.MUTED)
            if (active or self.branch<0 and i==0) and self.focus_get()==self and not self.mouse:
                self.create_rectangle(self.pitch*i+px(6),px(5),self.pitch*(i+1)-px(6),px(30),outline=ui.ACCENT,dash=(2,2),tags="kbd")
        self.event_generate("<<SwitchChanged>>")

    def hit(self,event):
        i=event.x*4//self.winfo_width()
        if 0<=i<4 and (i==3 or self.book.tab(i,"state")=="normal"):
            return i

    def hover(self,event):
        over=self.hit(event)
        if over!=getattr(self,"over",None):
            self.over=over
            self.configure(cursor="hand2" if over is not None else "")
            self.event_generate("<<SwitchChanged>>")

    def leave(self,e):
        if self.over is not None and (e is None or not (0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height())):
            self.over=None
            self.event_generate("<<SwitchChanged>>")

    def activate(self):
        self.toggle(max(0,self.branch))
        return "break"

    def advance(self,step):
        i=max(0,self.branch)
        for _ in self.titles:
            i=(i+step)%4
            if i==3 or self.book.tab(i,"state")=="normal":
                self.toggle(i,focus=False)
                self.focus_set()
                break
        return "break"

    def click(self,e):
        i=self.hit(e)
        if i is not None:
            self.mouse=True
            self.pressed=self.contact=i
            self.lifted_at=None
            self.toggle(i)

    def release(self,e):
        if self.pressed is None:
            return
        self.pressed=None
        self.lifted_at=time.monotonic()
        self.colors()
        return "break"

    def touch(self,now):
        travel=1. if self.pressed is not None else 1-spring(now-self.lifted_at) if ui.MOTION else 0.
        return self.over if self.over is not None else -1,self.contact,travel,self.position

    def cancel(self,event=None):
        if self.job:
            self.after_cancel(self.job)
            self.job=None
        if event:
            self.pressed=self.over=None
            self.lifted_at=-10.
            self.colors()
            self.move_bar(max(0,self.branch))

    def changed(self,event=None):
        self.cancel()
        self.colors()
        destination=max(0,self.branch)
        start=self.position
        animated=ui.MOTION and self.branch>=0 and self.winfo_ismapped()
        self.mouse=False
        when=time.perf_counter()
        def step():
            t=min(1,(time.perf_counter()-when)/.16) if animated and ui.MOTION else 1
            self.move_bar(start+(destination-start)*spring(t*.21))
            self.job=self.after(10,step) if t<1 else None
        step()


class ModelList(RowGlide,ttk.Treeview):
    """Keep one native item per model. Filtering only changes the visible children."""
    PITCH=41
    def __init__(self,parent):
        super().__init__(parent,show="tree",columns=("default",),selectmode="browse",style="Models.Treeview",cursor="hand2")
        self.column("default",width=px(33),minwidth=px(33),stretch=False,anchor="center")
        self.column("#0",width=1,minwidth=0,stretch=True)
        self.items={}
        self.widths={}
        self.visible=[]
        self.icons=[]
        self.bind("<Motion>",self.hover)
        self.bind("<Leave>",self.leave)
        self.bind("<ButtonRelease-1>",self.release)
        self.bind("<Unmap>",self.clear_pointer)
        self.bind("<FocusOut>",self.release)
        self.pressed_at=self.lifted_at=-10.
        self.press_x=0
        self.contact=self.over=""
        self.pointer_y=None
        self.row_shift=0
        self.shift_job=None
        self.bind("<MouseWheel>",self.glide,add="+")
        self.bind("<KeyPress>",self.stop_scroll,add="+")

    def clear_pointer(self,event=None):
        self.stop_scroll()
        if self.shift_job:
            self.after_cancel(self.shift_job)
            self.shift_job=None
        self.release()
        self.hover(None)

    def stop_scroll(self,event=None):
        self.cancel_glide()
        self.shift_rows(0)

    def yview(self,*args):
        if args:
            self.stop_scroll()
            return super().yview(*args)
        first,last=super().yview()
        offset=self.row_shift/(px(self.PITCH)*len(self.visible)) if self.visible else 0.
        return first+offset,last+offset

    def yview_moveto(self,fraction):
        self.stop_scroll()
        super().yview_moveto(fraction)

    def glide(self,event):
        count=len(self.visible)
        first,last=self.yview()
        return self.wheel_rows(-event.delta/120,first*count,count-round((last-first)*count),3)

    def show_rows(self,position):
        count=len(self.visible)
        if not count:
            return
        pitch=px(self.PITCH)
        row,shift=divmod(round(position*pitch),pitch)
        if row!=round(super().yview()[0]*count):
            super().yview_moveto(row/count)
        self.shift_rows(shift)

    def shift_rows(self,pixels):
        if self.row_shift==pixels:
            return
        # Treeview scrolls by whole rows. The padding element translates the
        # native glyphs, star, bbox() and hit testing together between detents.
        self.row_shift=pixels
        self.configure(padding=(0,-pixels,0,0))
        if not self.shift_job:
            self.shift_job=self.after_idle(self.report_shift)

    def report_shift(self):
        self.shift_job=None
        # A fractional shift alone doesn't fire the native yscrollcommand.
        # Let the board measure the pins after Tk has laid out the new rows.
        command=self["yscrollcommand"]
        if command and self.visible and self.winfo_ismapped():
            self.tk.call(*self.tk.splitlist(command),*self.yview())

    def reset(self):
        self.clear_pointer()
        if self.items:
            self.delete(*self.items)
        self.items.clear()
        self.widths.clear()
        self.visible=[]
        self.icons=[]

    def press(self,slug,x):
        self.cancel_glide()
        self.contact=slug
        self.press_x=x/ui.SCALE
        self.pressed_at=time.monotonic()
        self.lifted_at=None
        self.event_generate("<<PinStroke>>")

    def release(self,event=None):
        if not self.contact:
            return
        if event and event.type in (tk.EventType.ButtonRelease,tk.EventType.KeyRelease):
            if self.lifted_at is not None:
                return
            # Even a complete tap between two presents has a visible downstroke.
            self.lifted_at=max(self.pressed_at+.034,time.monotonic())
        else:
            self.pressed_at=self.lifted_at=-10.
            self.contact=""
        self.event_generate("<<PinStroke>>")
        if event and event.type==tk.EventType.ButtonRelease:
            return "break"

    def pressure(self,now):
        if self.lifted_at is None:
            return 1.
        return 1-spring(max(0,now-self.lifted_at)) if ui.MOTION else 0.

    def leave(self,e):
        # Moving between a glyph and the exposed GPU face stays on the same row.
        if not (0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height()):
            self.hover(None)

    def hover(self,e):
        self.pointer_y=e.y if e else None
        self.sync_hover()

    def sync_hover(self):
        y=self.pointer_y
        row=self.identify_row(y) if y is not None and 0<=y<self.winfo_height() else ""
        if row!=self.over:
            self.over=row
            self.event_generate("<<PinHover>>")

    def refresh(self,slugs,picked,default,changed,active,scroll,current):
        if not self.icons:
            # The contacts have the same three states as the GPU pins. Focus
            # moves separately, without making a browsed row look like a default.
            colors=("#84d7cd","#ffda8d") if ui.DARK else ("#216d69","#925318")
            for on,fill in enumerate((ui.PAPER,*colors)):
                stroke=fill if on else ui.MUTED
                check="#1b2843" if ui.DARK else "white"
                path=f'<path d="M12 12l3 3 6-7" fill="none" stroke="{check}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' if on else ""
                self.icons.append(ui.svg(34,24,f'''
                    <path d="M0 12H9" stroke="{stroke}" stroke-width="1.35"/>
                    <rect x="7" y="3" width="18" height="18" rx="5" fill="#061733" opacity=".4"/>
                    <rect x="9" y="5" width="14" height="14" rx="4" fill="{fill}" stroke="{stroke}"/>
                    <path d="M12 6H20" stroke="#fff5c6" opacity=".45"/>'''+path))
        for i,slug in enumerate(slugs):
            state=(slug in picked,slug==default,slug in changed,slug==current and slug!=active)
            if self.items.get(slug)==state:
                continue
            text=slug+("  •" if slug in changed else "")+("   编辑中" if state[3] else "")
            options=dict(text=text,image=self.icons[2 if state[1] else int(state[0])],values=("★" if state[1] else "☆",))
            if slug in self.items:
                self.item(slug,**options)
            else:
                self.insert("","end",iid=slug,**options)
            self.items[slug]=state
            self.widths.pop(slug,None)
        if self.visible!=slugs:
            self.stop_scroll()
            self.set_children("",*slugs)
            self.visible=slugs
            self.sync_hover()
        if active:
            if self.focus()!=active:
                self.focus(active)
            if self.selection()!=(active,):
                self.selection_set(active)
            if scroll and not self.bbox(active):
                self.see(active)

    def index(self,item):
        return super().index(self.focus() if item=="active" else item)

    def fit_row(self,slug,width):
        old,previous=self.widths.get(slug,(0,slug))
        if old==width:
            return
        _,_,changed,editing=self.items[slug]
        suffix=("  •" if changed else "")+("   编辑中" if editing else "")
        face=font(14)
        caption=ui.fit(slug,face,width-px(74)-ui.label_width(face,suffix))
        self.widths[slug]=width,caption
        if previous!=caption:
            self.item(slug,text=caption+suffix)

    def bbox(self,item,column=None):
        if isinstance(item,int):
            item=self.visible[item]
        return super().bbox(item,column)


def through_glass(box,e):
    """Route gaps in the native lettering to the control above that GPU face."""
    view,rail=box.choices,box.tuning.rail
    if e.type==tk.EventType.ButtonRelease:
        if rail.pressed is not None:
            return rail.release(e)
        if view.lifted_at is None:
            return view.release(e)
        return
    target=None
    for widget in (view,rail):
        dx,dy=e.x_root-widget.winfo_rootx(),e.y_root-widget.winfo_rooty()
        if 0<=dx<widget.winfo_width() and 0<=dy<widget.winfo_height():
            target,x,y=widget,dx,dy
        elif widget is view and view.pointer_y is not None:
            view.hover(None)
        elif widget is rail:
            rail.leave(None)
    if target is None or e.type==tk.EventType.Leave:
        return
    if not box.ready or target.tk.call("grab","current",target):
        return "break"
    if e.type==tk.EventType.Motion:
        target.event_generate("<Motion>",x=x,y=y,state=e.state)
        cursor=str(target["cursor"])
        if str(e.widget["cursor"])!=cursor:
            e.widget.configure(cursor=cursor)
    elif e.type==tk.EventType.MouseWheel:
        target.event_generate("<MouseWheel>",x=x,y=y,delta=e.delta,state=e.state)
    else:
        target.event_generate("<ButtonPress-1>",x=x,y=y,state=e.state)
    return "break"


class Route(tk.Canvas):
    """Local-only summary. A short pulse tracks edits, never connection status."""
    def __init__(self,parent,fields):
        super().__init__(parent,bg=ui.CLEAR,width=1,height=px(64),highlightthickness=0)
        self.fields=fields
        self.job=self.pending=None
        self.previous=None
        for key in ("name","url","model"):
            ui.watch(self,fields[key],self.schedule)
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
        if not self.pending:
            self.pending=self.after_idle(self.update_route)

    def update_route(self):
        self.pending=None
        self.draw(True)
        if self.winfo_ismapped():
            self.event_generate("<<RouteEdited>>")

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
            if self.winfo_ismapped():
                for i,value in enumerate(values):
                    self.itemconfigure("value"+str(i),text=ui.fit(value,font(13,True),int(self.winfo_width()*.294)))
            if ui.MOTION and self.winfo_ismapped() and hasattr(self,"centers"):
                self.pulse()
            return
        if not self.winfo_ismapped():
            return
        self.delete("all")
        w=self.winfo_width()
        if w<100:
            return
        dark=ui.DARK
        self.configure(height=px(64))
        fill="#1b3150" if dark else "#eeeae0"
        self.back=ui.svg(round(w/ui.SCALE),64,ui.rounded(round(w/ui.SCALE),64,12,fill))
        self.create_image(0,0,anchor="nw",image=self.back)
        self.centers=centers=[round(w*v) for v in (.16,.5,.84)]
        y=px(14)
        for a,b in zip(centers,centers[1:]):
            self.create_line(a+px(19),y,b-px(19),y,fill="#53698c" if dark else "#b8c5eb",dash=(px(4),px(4)))
        self.icons=[]
        for x,icon,title,value in zip(centers,("folder","link","layers"),("实例","接口域名","启动模型"),values):
            image=ui.icon(icon,15,ui.ACCENT)
            self.icons.append(image)
            self.create_image(x,y,image=image)
            self.create_text(x,px(33),text=ui.fit(value,font(13,True),int(w*.294)),fill=ui.INK,font=font(13,True),tags="value"+str(centers.index(x)))
            self.create_text(x,px(51),text=title,fill=ui.MUTED,font=font(11))

    def pulse(self):
        centers=self.centers
        y=px(14)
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

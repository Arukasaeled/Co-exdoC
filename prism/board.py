"""Physical layout and signal state shared by Tk controls and the pixel shader."""
import time
import tkinter as tk
from prism import controls as ui
from prism.controls import px,font
from prism.scene import dial_geometry,spring

ui.PATHS.update({
    "source":"M12 2L21 7V17L12 22L3 17V7ZM3 7L12 12L21 7M12 12V22",
    "gate":"M5 14L10 7M14 7L19 14M8 17H16M8 17A3 3 0 1 1 2 17A3 3 0 1 1 8 17M22 17A3 3 0 1 1 16 17A3 3 0 1 1 22 17M15 5A3 3 0 1 1 9 5A3 3 0 1 1 15 5",
})


def mount(box):
    box.board=Board(box)
    box.board.place(x=0,y=0,relwidth=1,relheight=1)
    box.drawer=tk.Frame(box,bg=ui.CLEAR)
    box.aside=tk.Frame(box,bg=ui.CLEAR)
    box.missing_templates=False
    return box,box.drawer


class Surface(tk.Canvas):
    """Silk and native controls. Clear pixels expose the D3D parent directly."""
    draggable=True

    def __init__(self,parent,**kw):
        super().__init__(parent,bd=0,highlightthickness=0,bg=ui.CLEAR,**kw)


class Board(Surface):
    dial=True

    def __init__(self,box):
        super().__init__(box)
        self.box=box
        self.last_layout=None
        self.drawer_time=-10.
        self.silk_size=self.model_count=None
        self.slide=self.pending=None
        self.opened=False
        self.has_keys=False
        self.key_name=""
        self.stage,self.pid="新建",None
        self.started=self.finished=-10.
        self.focused=-1
        self.pid_time=None
        self.pins=[]
        self.pin_y={}
        self.bed=(0,0,0,0)
        self.pin_clip=(0,0)
        self.bind("<Configure>",self.layout)
        self.bind("<Map>",self.layout)
        self.bind("<Unmap>",self.stop)

    def stop(self,e=None):
        if self.slide:
            self.after_cancel(self.slide)
            self.slide=None
            if self.opened:
                self.box.drawer.place_configure(y=px(14))

    def attach(self,groups,actions,redraw):
        box=self.box
        self.groups=groups
        self.actions=actions
        self.redraw=redraw
        self.rail=box.tuning.rail
        self.rail.toggle=self.branch
        self.rail.bind("<<SwitchChanged>>",lambda e:self.redraw(),add="+")
        for index,key in enumerate(("name","url","key","model")):
            field=box.fields[key]
            field.bind("<FocusIn>",lambda e,i=index:self.focus_ring(i),add="+")
            field.bind("<FocusOut>",lambda e:self.focus_ring(-1),add="+")
        self.resize()
        box.tuning.book.bind("<<NotebookTabChanged>>",self.changed,add="+")
        box.choices.bind("<Configure>",self.schedule,add="+")
        for event in ("<<PinHover>>","<<PinStroke>>","<<TreeviewSelect>>","<FocusIn>","<FocusOut>"):
            box.choices.bind(event,lambda e:self.redraw(),add="+")
        box.drawer.lift()
        box.route.bind("<<RouteEdited>>",self.schedule)
        self.layout()

    def focus_ring(self,index):
        self.focused=index
        self.redraw()

    def resize(self):
        self.rail.place(relx=.322,rely=1,y=-px(40),relwidth=.405,height=px(40))
        self.actions.place(relx=.982,rely=1,y=-px(12),anchor="se")
        self.box.aside.place(relx=.756,y=px(51),relwidth=.228,relheight=1,height=-px(106))
        if self.opened:
            self.open(instant=True)
        self.schedule()

    def branch(self,index,focus=True):
        book=self.box.tuning.book
        if self.opened and self.rail.branch==index:
            self.close()
            return
        self.rail.branch=index
        book.select(0 if index==3 else index)
        self.open()
        if focus:
            self.after_idle(self.focus_branch,index)

    def focus_branch(self,index):
        if self.opened and self.rail.branch==index and self.winfo_ismapped():
            tuning=self.box.tuning
            field=(self.box.fields["header"],tuning.target,tuning.inputs["context"],self.box.fields["extra"])[index]
            tuning.focus_field(field)

    def changed(self,e=None):
        index=self.box.tuning.book.index("current")
        if index and (not self.opened or self.rail.branch!=index):
            self.rail.branch=index
            self.open()
        elif not index and self.rail.branch not in (0,3,-1):
            self.close()

    def open(self,instant=False):
        self.stop()
        self.opened=True
        self.drawer_time=time.monotonic() if ui.MOTION and not instant else -10.
        self.rail.draw()
        self.rail.changed()
        self.schedule()
        self.redraw()
        self.box.drawer.lift()
        start=time.monotonic()
        def animate():
            age=time.monotonic()-start if ui.MOTION and not instant else 1
            shift=px(10*(1-spring(age)))
            self.box.drawer.place(relx=.031,y=px(14)+shift,relheight=1,height=-px(71),relwidth=.666)
            self.slide=self.after(14,animate) if age<.21 else None
        animate()

    def close(self):
        self.stop()
        self.opened=False
        self.box.drawer.place_forget()
        self.rail.branch=-1
        self.box.tuning.book.select(0)
        self.rail.draw()
        self.rail.changed()
        self.schedule()
        if self.winfo_ismapped():
            self.winfo_toplevel().focus_set()

    def schedule(self,*args):
        if not self.pending:
            self.pending=self.after_idle(self.layout)

    def state(self,stage,pid):
        if (stage,pid)==(self.stage,self.pid):
            return
        self.stage=stage
        if self.pid!=pid:
            self.pid_time=time.monotonic() if ui.MOTION else None
        self.pid=pid
        if self.silk_size:
            self.status_text()
            self.redraw()

    def status_text(self):
        # Only invalidate this small strip on detents. The visible model rows
        # and their GPU terminals still belong to the frozen editor.
        color="#f3cc86" if ui.DARK else "#593612"
        if self.stage=="运行中":
            color="#99e1d2" if ui.DARK else "#124e47"
        info=self.stage+(f"    PID {self.pid}" if self.pid else "")
        self.itemconfigure(self.pid_item,text=ui.fit(info,font(12,True),px(self.w*.165)),fill=color)

    def keys_visible(self,visible,name):
        if (self.has_keys,self.key_name)!=(visible,name):
            self.has_keys,self.key_name=visible,name
            self.silk_size=None
            self.schedule()

    def scan(self,complete=False):
        if complete:
            self.finished=time.monotonic()
        else:
            self.started=time.monotonic()
            self.finished=-10.
        self.schedule()

    def engrave(self,w,h):
        """Fixed artwork and native sockets only change with geometry or theme."""
        self.delete("silk")
        self.model_count=None
        self.icons=[]
        gold="#f3cc86" if ui.DARK else "#593612"
        def text(x,y,value,size=13,fg=None,bold=False,anchor="w",limit=0):
            face=font(size,bold)
            value=ui.fit(str(value),face,px(limit)) if limit else value
            return self.create_text(px(x),px(y),anchor=anchor,text=value,font=face,fill=fg or ui.INK,tags="silk")
        def title(x,y,icon,caption,color=gold,fg=None):
            image=ui.icon(icon,20,color)
            self.icons.append(image)
            self.create_image(px(x),px(y),anchor="w",image=image,tags="silk")
            text(x+28,y,caption,16,fg,True)
        cx,cy,r=dial_geometry(w,h)
        title(cx-39,cy-.55*r,"source","实例源","#f9d287","#fff4df")
        title(w*.376,32,"gate","接口光闸")
        title(w*.758,28,"layers","模型库")
        self.count_item=text(w*.982,28,"",12,gold,True,"e")
        self.status_x=.672*w
        self.pid_item=text(self.status_x,32,"",12,gold,True,"e")
        self.status_text()
        inline=h<324
        self.sy=65 if inline else 86
        self.gap=min(86,(h-self.sy-81)/3)
        for i,(key,caption) in enumerate((("name","实例名称"),("url","Base URL"),
                                           ("key","API Key"),("model","默认模型"))):
            center=self.sy+i*self.gap
            x=w*.376
            side=66 if inline else 0
            if key=="key" and self.key_name:
                caption=ui.fit("API Key  ·  "+self.key_name,font(13,True),px(.296*w-100))
            if key!="key" or not (inline and self.has_keys):
                text(x,center if inline else center-28,caption,13,ui.INK,True)
            if key=="key":
                if self.has_keys:
                    if inline:
                        self.box.key_button.place(x=px(x),y=px(center),width=px(62),height=px(30),anchor="w")
                    else:
                        self.box.key_button.place(x=px(w*.672),y=px(center-min(31,self.gap/2)),
                                                  height=px(min(30,self.gap-30)),anchor="e")
                else:
                    self.box.key_button.place_forget()
                    if not inline:
                        text(w*.672,center-27,"Windows 加密",11,ui.MUTED if ui.DARK else "#30435b",False,"e")
            self.groups[key].place(x=px(x+side+5),y=px(center-14),width=px(.296*w-side-10),height=px(28))

    def layout(self,e=None):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending=None
        if not hasattr(self,"groups") or not self.winfo_ismapped():
            return
        box=self.box
        w,h=self.winfo_width()/ui.SCALE,self.winfo_height()/ui.SCALE
        if w<100:
            return
        self.w,self.h=w,h
        size=(w,h,ui.SCALE,ui.DARK)
        if size!=self.silk_size:
            self.silk_size=size
            self.engrave(w,h)
        count=""
        if not box.missing_templates:
            suffix=f"匹配 {len(box.shown)}" if box.keyword.get() else f"共 {len(box.shown)}"
            count=f"已启用 {len(box.selection.enabled)} · {suffix}"
        if count!=self.model_count:
            self.itemconfigure(self.count_item,text=ui.fit(count,font(12,True),px(w*.13)))
            self.model_count=count
        self.pins=[]
        self.pin_y={}
        view=box.choices
        self.pin_clip=(0,0)
        if view.winfo_ismapped():
            x=view.winfo_rootx()-self.winfo_rootx()
            y=view.winfo_rooty()-self.winfo_rooty()
            # The chip bed ends on a complete row even with the batch strip up.
            header=view.winfo_rooty()-box.aside.winfo_rooty()
            room=self.winfo_height()-y-px(14)-self.actions.winfo_reqheight()
            pitch=px(view.PITCH)
            self.bed=tuple(v/ui.SCALE for v in (x,x+view.winfo_width(),pitch,view.column("default","width")))
            target=header+max(1,min(32,room//pitch))*pitch
            if box.aside.winfo_height()!=target:
                box.aside.place_configure(relheight=0,height=target)
            end=view.winfo_height()
            # During a glide both end rows can be partially visible. Let D3D
            # clip them at the very same pixels as the native Treeview.
            self.pin_clip=y/ui.SCALE,(y+end)/ui.SCALE
            slug=view.identify_row(0)
            while slug and len(self.pins)<32:
                bounds=view.bbox(slug)
                if not bounds:
                    break
                _,ty,_,height=bounds
                mid=ty+height*.5
                if ty>=end:
                    break
                if ty+height>0:
                    view.fit_row(slug,view.winfo_width())
                    mode=2 if slug==box.selection.default else int(slug in box.selection.enabled)
                    self.pin_y[slug]=(y+mid)/ui.SCALE
                    self.pins.append((self.pin_y[slug],mode))
                slug=view.next(slug)
        signature=(size,self.winfo_x(),self.winfo_y(),self.opened,self.bed,self.pin_clip,self.pins)
        if signature!=self.last_layout:
            self.last_layout=signature
            self.redraw()

    def signals(self,now):
        if not self.winfo_ismapped() or not hasattr(self,"sy"):
            return [0.]*12
        root=self.winfo_toplevel()
        x=self.winfo_rootx()-root.winfo_rootx()
        y=self.winfo_rooty()-root.winfo_rooty()
        if self.pid_time is not None:
            age=now-self.pid_time
            if not ui.MOTION or age>=.21:
                self.pid_time=None
            shift=8*(1-spring(age)) if self.pid_time is not None else 0
            self.coords(self.pid_item,px(self.status_x),px(32+shift))
        lamp=1 if self.stage=="运行中" else 2 if self.stage=="待重启" else 0
        scanning=now-self.started if self.started>self.finished and ui.MOTION else -1
        ready=now-self.finished if ui.MOTION else 10
        return [x/ui.SCALE,y/ui.SCALE,self.w,self.h,self.sy,self.gap,lamp,len(self.pins),
                scanning,ready,float(self.opened),1, *[v for p in self.pins for v in p]]

    def feedback(self,now):
        view=self.box.choices
        age=now-view.pressed_at if ui.MOTION else 10.
        return self.focused,self.pin_y.get(view.contact,-100),age,self.pin_y.get(view.over,-100)

    def chips(self,now):
        view=self.box.choices
        return (*self.bed,self.pin_y.get(view.focus(),-100),view.pressure(now),
                view.press_x,float(view.instate(("focus",))),*self.rail.touch(now),*self.pin_clip)

    def animating(self,now):
        # The last model pin receives its pulse after the preceding rows.
        view=self.box.choices
        return ui.MOTION and self.winfo_ismapped() and (
            self.pid_time is not None or self.started>self.finished or now-view.pressed_at<.46 or
            (view.lifted_at is not None and now-view.lifted_at<.21) or
            (self.rail.lifted_at is not None and now-self.rail.lifted_at<.21) or
            (self.opened and now-self.drawer_time<.34) or
            now-self.finished < .45+.053*len(self.pins))

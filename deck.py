"""The main screen is drawn as a single buffered Tk surface."""
from functools import lru_cache
from pathlib import Path
import time
import tkinter as tk

from PIL import Image, ImageTk
import controls as ui
from controls import px, font
import frost

PREFERENCE=Path.home()/".codex-direct"/"appearance.txt"
LIGHT=dict(ink="#122346",muted="#425b7d",accent="#354ccb",line="#d6e2f4",paper="#fbfcff",
           tab="#cbdcf3",text="#243d65",hover="#e1ecff",on="#e1eaff",edge="#cdd9ef",
           good="#046254",green="#d1f3ea",grey="#e6eef8",alert="#b23e27",field="#ffffff")
DARK=dict(ink="#f0f6ff",muted="#a5bbd9",accent="#a4c5ff",line="#30425c",paper="#1c273b",
          tab="#0d1c33",text="#e1ecff",hover="#314c70",on="#253f69",edge="#3c5579",
          good="#6ce3c1",green="#153e41",grey="#273953",alert="#ffab96",field="#131e31")


def initial_theme():
    return PREFERENCE.is_file() and PREFERENCE.read_text(encoding="utf-8").strip()=="dark"


@lru_cache(maxsize=34)
def switch_image(step):
    return ImageTk.PhotoImage(frost.porthole(ui.SCALE,step))


class Deck(tk.Canvas):
    def __init__(self,win,logo,commands,dark):
        super().__init__(win,highlightthickness=0,bd=0,takefocus=True,bg=ui.BG)
        self.logo,self.commands=logo,commands
        self.dark=self.target_dark=dark
        self.thumb_x=30
        self.frost_on=not PREFERENCE.with_name('no-frost').exists()
        self.progress=float(dark)
        self.wipe=None
        self.motion=None
        self.melt=None
        self.pointer=None
        self.hot=self.down=self.key=None
        self.row_id=None
        self.reveal_id=None
        self.runtimes={}
        self.permissions={}
        self.actions={}
        self.nodes={}
        self.data=[]
        self.visible=[]
        self.message=""
        self.bad=False
        self.index=self.offset=0
        self.layout_generation=0
        self.last_size=None
        self.layout_job=None
        self.drag=None
        self.scroll_drag=None
        self.drag_job=None
        self.switch_job=None
        self.tab_job=None
        self.scene_cache={}
        self.surface=self.create_image(0,0,anchor="nw")
        self.spot=self.create_image(0,0,anchor="nw",state="hidden")
        self.query=tk.StringVar()
        self.search=tk.Entry(self,textvariable=self.query,relief="flat",highlightthickness=0,bd=0,
                             font=font(13),exportselection=False,takefocus=False)
        self.query.trace_add('write',lambda *_:self.filter(True))
        self.search.bind("<FocusOut>",lambda _:self.after_idle(self.hide_input))
        self.search.bind("<Escape>",self.escape)
        self.search.bind("<Return>",lambda _:self.focus_set())
        self.bind("<Configure>",self.resize)
        self.bind("<Motion>",self.move)
        self.bind("<Leave>",self.leave)
        self.bind("<ButtonPress-1>",self.press)
        self.bind("<ButtonRelease-1>",self.release)
        self.bind("<B1-Motion>",self.move)
        self.bind("<Return>",self.enter)
        self.bind("<space>",self.enter)
        self.bind("<Left>",lambda _:self.choose((self.index-1)%3,False))
        self.bind("<Right>",lambda _:self.choose((self.index+1)%3,False))
        self.bind("<Up>",lambda _:self.move_row(-1))
        self.bind("<Down>",lambda _:self.move_row(1))
        self.bind("<Shift-F10>",self.more)
        self.bind("<App>",self.more)
        self.bind("<FocusOut>",lambda _:self.delete("ring"))
        self.bind("<FocusIn>",lambda _:self.focus_ring(self.key))
        self.bind("<Prior>",lambda _:self.scroll(-self.capacity))
        self.bind("<Next>",lambda _:self.scroll(self.capacity))

    def begin(self,w,h):
        if self.wipe:
            self.settle()
        if self.motion:
            self.after_cancel(self.motion)
            self.motion=None
        self.itemconfigure(self.spot,state="hidden")
        self.layout_generation+=1
        self.last_size=w,h
        self.w,self.h=w/ui.SCALE,h/ui.SCALE
        self.scene_cache={}
        self.sources={}
        self.melt=None
        self.pointer=None
        self.images=None
        self.configure(bg=(DARK if self.dark else LIGHT)["paper"])
        self.render()
        def keep(mode,layers):
            self.scene_cache[mode]=layers
            if mode==self.dark and not self.wipe:
                self.images=layers
                self.texture=ImageTk.PhotoImage(layers[1])
                self.itemconfigure(self.surface,image=self.texture)
            else:
                self.sources[mode]=ImageTk.PhotoImage(layers[1])
        for mode in (self.dark,not self.dark):
            self.commands["warm"](self.last_size,mode,lambda layers,m=mode:keep(m,layers))

    def layers(self,dark):

        return self.scene_cache[dark]

    def resize(self,event):
        size=event.width,event.height
        if self.layout_job:
            self.after_cancel(self.layout_job)
            self.layout_job=None
        if size!=self.last_size and min(size)>100:
            def finish():
                self.layout_job=None
                self.begin(*size)
            self.layout_job=self.after(75,finish)

    def node(self,kind,coords,**options):
        # Keep unchanged items alive. Tk otherwise repaints the entire frosted surface.
        key=(kind,coords)
        old=self.previous.pop(key,None)
        if old is None:
            draw={"image":self.create_image,"text":self.create_text,"line":self.create_line}[kind]
            item=draw(*coords,tags="content",**options)
        else:
            item,last=old
            if last!=options:
                self.itemconfigure(item,**{k:v for k,v in options.items() if v!=last[k]})
        self.nodes[key]=(item,options)
        return item

    def image(self,x,y,im,anchor="center"):
        return self.node("image",(px(x),px(y)),image=im,anchor=anchor)

    def text(self,x,y,value,size=13,color="ink",bold=False,anchor="w",limit=None,face="Microsoft YaHei UI"):
        style=font(size,bold,face)
        if limit:
            value=ui.fit(value,style,px(limit))
        return self.node("text",(px(x),px(y)),text=value,anchor=anchor,
                         fill=self.c.get(color,color),font=style)

    def target(self,key,x,y,w,h,callback):
        self.actions[key]=(x,y,w,h,callback)

    def button(self,key,x,y,w,title,action,kind="quiet",h=34,enabled=True):
        c=self.c
        fg,fill,line={
            'quiet':('text','none','none'),
            'exit':('alert','none','none'),
            'exit_all':('alert',c['paper'],c['edge']),
            'solid':('#ffffff','#465adb','#465adb'),
            'tint':('accent',c['on'],c['edge']),
            'neutral':('ink',c['paper'],c['edge'])
        }[kind]
        if not enabled:
            fg,fill,line="muted",c['grey'],'none'
        else:
            self.target(key,x,y-h/2,w,h,action)
        symbol=ui.ICONS[title]
        glyph_color=c.get(fg,fg)
        icon_x=(w-21-ui.label_width(font(13,True),title)/ui.SCALE)/2
        icon=ui.glyph(symbol,icon_x,(h-16)/2,16,glyph_color)
        normal=ui.svg(w,h,ui.rounded(w,h,10,fill,line)+icon)
        item=self.image(x+w/2,y,normal)
        if enabled:
            hover="#3147bf" if kind=="solid" else c["hover"]
            if kind in ("exit","exit_all"):
                hover="#4c2b3b" if self.dark else "#ffe6e1"
            self.buttons[key]=(item,normal,ui.svg(w,h,ui.rounded(w,h,10,hover,line)+icon),
                               ui.svg(w,h,ui.rounded(w,h,10,hover,c["accent"])+icon))
            if key==self.hot or key==self.down:
                self.highlight(key)
        self.text(x+w/2+11,y,title,13,fg,True,"center")

    def highlight(self,key):
        if key in self.buttons:
            item,normal,hover,pressed=self.buttons[key]
            im=pressed if key==self.down else hover if key==self.hot else normal
            self.itemconfigure(item,image=im)
            x,y,w,h,_=self.actions[key]
            self.nodes["image",(px(x+w/2),px(y+h/2))][1]["image"]=im

    def filter(self,reset=False):
        if reset:
            self.offset=0
        word=self.query.get().strip().casefold()
        self.matched={}
        results=[]
        for row in self.data:
            card=row[0]
            if word and word not in " ".join([card.name,card.model,card.host,card.id]).casefold():
                match=next((slug for slug in card.model_ids if word in slug.casefold()),None)
                if not match:
                    continue
                self.matched[card.id]=match
            results.append(row)
        self.counts=(len(results),sum(bool(r[2]) for r in results),sum(r[3]=="未启动" for r in results))
        self.visible=[r for r in results if self.index==0 or (bool(r[2]) if self.index==1 else r[3]=="未启动")]
        if self.last_size:
            self.render()

    def update_data(self,data,batch,available,exit_title,exit_enabled):
        self.data=data
        self.batch,self.available=batch,available
        self.exit_title,self.exit_enabled=("批量关闭" if exit_title=="全部关闭" else exit_title),exit_enabled
        self.filter()

    def notice(self,message,bad=False):
        self.message,self.bad=message,bad
        if not self.last_size:
            return
        if self.wipe or bool(self.reveal_id)!=("reveal" in self.actions):
            self.render()
            return
        item,options=self.nodes["text",(px(55),px(self.h-26))]
        options.update(text=ui.fit(self.footer(),font(12),px(self.w-405)),
                       fill=self.c["alert" if bad else "muted"])
        self.itemconfigure(item,text=options["text"],fill=options["fill"])

    def footer(self):
        return self.message or "凭据已加密   ·   ↑ ↓ 选行   Enter 启动或切回   Shift+F10 更多"

    def render(self):
        if self.wipe:
            self.settle()
            return
        c=self.c=DARK if self.dark else LIGHT
        w,h=self.w,self.h
        self.previous,self.nodes=self.nodes,{}
        self.actions.clear()
        self.buttons={}
        self.image(53,47,self.logo)
        self.text(87,46,"Co-exdoC",25,"ink",True)
        self.button("preview",w-606,46,110,"会话预览",self.commands["preview"])
        self.button("import",w-491,46,166,"从 CC Switch 导入",self.commands["import"])
        self.button("archive",w-322,46,80,"归档",lambda:self.commands["archives"]())
        self.button("new",w-232,46,115,"新建实例",self.commands["new"],"solid",38)
        self.text(w-62,91,"浅色 ↑" if self.dark else "深色 ↓",11,"muted",anchor="center")
        self.target("theme",w-93,8,62,78,self.toggle)
        self.shade=self.image(w-62,46,switch_image(round(32*self.progress)))
        self.image(26,121,ui.svg(281,39,ui.rounded(281,39,12,c["tab"],c["edge"])),"w")
        self.thumb=self.image(30,121,ui.svg(91,33,ui.rounded(91,33,10,c["field"],c["edge"])),"w")
        self.coords(self.thumb,px(self.thumb_x),px(121))
        for i,(title,num) in enumerate(zip(("全部","运行中","未启动"),self.counts)):
            self.text(75+91*i,121,f"{title}  {num}",13,"accent" if i==self.index else "muted",True,"center")
            self.target("tab"+str(i),30+91*i,103,91,36,lambda i=i:self.choose(i))
        focused=self.focus_get()==self.search
        search_x=max(418,w-511)
        search_width=w-269-search_x
        self.image(search_x,121,ui.svg(search_width,37,ui.rounded(search_width,37,11,c["field"],c["accent" if focused else "edge"])
                   +ui.glyph('search',12,10,17,c["muted"])),"w")
        self.target("search",search_x,102,search_width,38,self.focus_search)
        if focused:
            self.search.configure(fg=c['ink'],bg=c["field"],insertbackground=c['ink'],selectbackground="#445bd8",selectforeground="white")
            self.search.place(x=px(search_x+36),y=px(121),anchor='w',width=px(max(60,self.w-269-max(418,self.w-511)-67)))
        else:
            self.text(search_x+36,121,self.query.get() or "搜索实例、模型或域名    Ctrl K",12,
                      "ink" if self.query.get() else "muted",limit=search_width-68)
        if self.query.get():
            self.image(w-287,121,ui.icon("close",15,c["muted"]))
            self.target("clear",w-302,104,32,34,lambda:self.query.set(""))
        self.text(322,121,f"匹配 {len(self.visible)}/{len(self.data)}",12,"muted",limit=max(1,search_x-330))
        self.button("all",w-258,121,111,"取消队列" if self.batch else "批量启动",self.commands["all"],
                    "neutral",37,self.batch or self.available)
        self.button("quit_all",w-137,121,111,self.exit_title,self.commands["quit_all"],
                    "exit_all",37,self.exit_enabled)
        x3=w-308
        x2=x3-105
        x1=round(x2*.59)
        for x,title in [(47,"实例名称"),(x1,"启动默认模型"),(x2+5,"运行状态"),(x3+12,"操作")]:
            self.text(x,185,title,12,"muted",True)
        room=round(h)-268
        self.capacity=max(1,int(room//74))
        unit=self.row_height=74
        self.maximum=max(0,len(self.visible)-self.capacity)
        self.offset=max(0,min(self.offset,self.maximum))
        if self.maximum:
            self.track=room
            self.grip=max(24,self.track*self.capacity/len(self.visible))
            top=210+(self.track-self.grip)*self.offset/self.maximum
            self.image(w-34,top,ui.svg(5,round(self.grip),ui.rounded(5,round(self.grip),2,c["muted"])),"n")
            self.target("scroll",w-44,top,19,self.grip,None)
        for j,(card,index,pid,stage) in enumerate(self.visible[self.offset:self.offset+self.capacity]):
            y=208+unit*j
            self.node('line',(px(43),px(y),px(w-43),px(y)),fill=c['line'])
            mid=y+unit/2
            self.image(67,mid,ui.folder(int(card.root.name[-4:],16)))
            self.text(102,mid-11,card.name,15,"ink",True,limit=x1-119)
            self.text(102,mid+13,card.id[-6:]+" · "+card.host,12,"muted",limit=x1-119)
            info=self.runtimes.get(card.root)
            launched=info.model if info and info.model else "未核对" if pid else card.model
            secondary=f"下次 {card.model}" if pid and launched!=card.model else f"{card.count} 个模型"
            if card.id in self.matched:
                secondary="匹配 "+self.matched[card.id]
            self.text(x1,mid-11,launched or "配置异常",13,"ink",True,limit=x2-x1-10)
            self.text(x1,mid+13,secondary if not card.error else "请检查配置",12,"muted",limit=x2-x1-10)
            tone="good" if stage=="运行中" else "muted" if stage=="未启动" else "alert" if card.error else "accent"
            base="green" if stage=="运行中" else "grey"
            dot=("#26c89a" if self.dark else "#11a77b") if stage=="运行中" else c[tone]
            cy=mid-10 if pid else mid
            self.image(x2,cy,ui.svg(79,26,ui.rounded(79,26,13,c[base])+f'<circle cx="13" cy="13" r="3.2" fill="{dot}"/>'),"w")
            self.text(x2+46,cy,stage,12,tone,True,"center")
            if pid:
                self.text(x2+4,mid+15,f"PID {pid}",12,"muted",face="Consolas")
            if not card.error:
                self.button("edit"+card.id,x3+78,mid,72,"编辑",lambda a=card:self.commands["edit"](a))
            self.button("more"+card.id,x3,mid,74,"更多",lambda a=card:self.commands["more"](a))
            title={"等待中":"等待中","准备中":"启动中","运行中":"切回窗口","待重启":"切回窗口","关闭中":"关闭中","不可用":"查看原因"}.get(stage,"切回窗口" if pid else "启动直连")
            self.button("launch"+card.id,w-151,mid,104,title,lambda a=card:self.commands["open"](a),"tint",36,card.error or self.permissions.get(card.id,(True,True))[0])
        if not self.visible:
            msg="没有匹配的实例" if self.query.get() else "暂无符合条件的实例" if self.data else "新建实例或从 CC Switch 导入配置"
            self.text(w/2,209+room/2-15,msg,14,"muted",anchor="center")
            if not self.data:
                self.button("check",w/2-57,209+room/2+25,114,"环境检查",lambda:self.commands["check"](),"tint")
        self.image(38,h-26,ui.icon("lock",15,c["muted"]))
        self.text(55,h-26,self.footer(),12,"alert" if self.bad else "muted",limit=w-405)
        if self.reveal_id:
            self.button("reveal",w-335,h-26,120,"定位实例",self.reveal,"tint")
        self.button("options",w-207,h-26,95,"选项",lambda:self.commands["options"]())
        self.button("refresh",w-104,h-26,75,"刷新",self.commands['refresh'])
        if self.previous:
            self.delete(*(item for item,_ in self.previous.values()))
            self.previous.clear()
        self.focus_ring(self.key)

    def locate(self,ident):
        for i,(card,*_) in enumerate(self.visible):
            if card.id==ident:
                self.row_id=ident
                self.reveal_id=None
                self.offset=min(i,max(self.offset,i-self.capacity+1))
                self.render()
                self.focus_set()
                self.focus_ring(("launch" if "launch"+ident in self.actions else "more")+ident)
                return True
        return False

    def reveal(self):
        ident=self.reveal_id
        self.query.set("")
        self.choose(0,False)
        self.locate(ident)

    def move_row(self,direction):
        self.settle()
        ids=[r[0].id for r in self.visible]
        if ids:
            i=ids.index(self.row_id)+direction if self.row_id in ids else self.offset
            self.locate(ids[max(0,min(i,len(ids)-1))])
        return "break"

    def more(self,event):
        self.settle()
        if "more"+(self.row_id or "") not in self.actions:
            self.move_row(1)
        target=self.actions.get("more"+(self.row_id or ""))
        if target:
            target[-1]()
        return "break"

    def focus_ring(self,key):
        self.delete("ring")
        self.key=key if key in self.actions else None
        if self.key:
            for prefix in ("more","edit","launch"):
                if key.startswith(prefix):
                    self.row_id=key[len(prefix):]
            if self.focus_get()!=self:
                return
            x,y,w,h,_=self.actions[key]
            self.create_rectangle(px(x),px(y),px(x+w),px(y+h),outline=self.c["accent"],tags="ring")

    def tab(self,event):
        self.settle()
        items=[key for key,(_,_,_,_,command) in self.actions.items() if command]
        direction=-1 if event.state&1 else 1
        self.focus_set()
        i=items.index(self.key) if self.key in items else (-1 if direction>0 else 0)
        self.focus_ring(items[(i+direction)%len(items)])
        return "break"

    def enter(self,event):
        self.settle()
        if self.key in self.actions:
            self.actions[self.key][-1]()
        return "break"

    def focus_search(self):
        self.search.place(x=px(max(418,self.w-511)+36),y=px(121),anchor='w',width=px(max(60,self.w-269-max(418,self.w-511)-67)))
        self.search.focus_set()
        self.search.selection_range(0,"end")
        self.render()

    def escape(self,event):
        self.query.set("")
        self.focus_set()
        return "break"

    def hide_input(self):
        if self.focus_get()!=self.search:
            self.search.place_forget()
            self.render()

    def scroll(self,amount):
        pos=min(self.maximum,max(0,self.offset+amount))
        if pos!=self.offset:
            self.offset=pos
            self.render()

    def choose(self,i,animate=True):
        if self.index==i:
            return
        if self.tab_job:
            self.after_cancel(self.tab_job)
        old=self.thumb_x
        self.index=i
        self.filter(True)
        start=time.perf_counter()
        def run():
            t=min(1,(time.perf_counter()-start)/.16) if ui.MOTION and animate else 1
            dest=30+i*91
            self.thumb_x=dest+(old-dest)*(1-t)**3
            self.coords(self.thumb,px(self.thumb_x),px(121))
            self.tab_job=self.after(14,run) if t<1 else None
        run()

    def hit(self,e):
        for name,(x,y,w,h,_) in reversed(self.actions.items()):
            if px(x)<=e.x<px(x+w) and px(y)<=e.y<px(y+h):
                return name

    def move(self,e):
        if self.drag:
            _,y,p=self.drag
            self.destination=max(0,min(1,p+(e.y_root-y)/px(48)))
            if not self.drag_job:
                self.drag_job=self.after(5,self.drag_frame)
            return
        if self.scroll_drag:
            y,offset=self.scroll_drag
            self.scroll(round((e.y_root-y)/px(self.track-self.grip)*self.maximum)+offset-self.offset)
            return
        if self.wipe:
            return
        hit=self.hit(e)
        if hit!=self.hot:
            old=self.hot
            self.hot=hit
            self.configure(cursor="sb_v_double_arrow" if hit in ("theme","scroll") else "xterm" if hit=="search" else "hand2" if hit else "")
            self.highlight(old)
            self.highlight(hit)
        if hit or px(155)<=e.y<=px(self.h-48) or not self.frost_on:
            self.leave_spot()
        elif ui.MOTION and self.switch_job is None:
            self.pointer=(max(0,min(self.last_size[0],e.x)),max(0,min(self.last_size[1],e.y)))
            if self.motion is None:
                self.motion=self.after(14,self.thaw)

    def leave_spot(self):
        self.pointer=None
        if self.melt and not self.motion:
            self.motion=self.after(20,self.thaw)

    def leave(self,e):
        self.leave_spot()
        if self.hot:
            old=self.hot
            self.hot=None
            self.highlight(old)

    def drag_frame(self):
        self.drag_job=None
        if self.drag and self.destination!=self.progress:
            self.position(self.destination)

    def press(self,e):
        if self.hit(e)!="theme":
            self.settle()
        self.focus_set()
        self.focus_ring(None)
        self.down=self.hit(e)
        if self.down=="theme":
            self.cancel_motion()
            self.drag=(e.x_root,e.y_root,self.progress)
            self.grab_set()
        elif self.down=="scroll":
            self.scroll_drag=(e.y_root,self.offset)
        self.highlight(self.down)

    def release(self,e):
        down=self.down
        self.down=None
        self.scroll_drag=None
        if self.drag:
            _,y,start=self.drag
            if self.drag_job:
                self.after_cancel(self.drag_job)
                self.drag_frame()
            self.drag=None
            self.grab_release()
            target=not self.target_dark if abs(y-e.y_root)<px(4) else self.progress>=.5
            self.animate(target)
            return
        if down:
            self.highlight(down)
            if down==self.hit(e) and self.actions[down][-1]:
                self.focus_ring(down)
                self.actions[down][-1]()

    def thaw(self):
        if not self.images:
            self.motion=None
            return
        # Only update the small area touched by the cursor. A stationary pointer has no timer.
        self.motion=None
        radius=px(95)
        if self.pointer:
            x,y=self.pointer
            strength=1.
        elif self.melt:
            x,y,strength=self.melt
            strength-=.055
        else:
            return
        def region(x,y):
            return (max(0,x-radius),max(0,y-radius),min(self.last_size[0],x+radius),min(self.last_size[1],y+radius))
        clear,ice=self.images
        bounds=region(x,y)
        tile=ice.crop(bounds)
        if strength>0:
            r=max(1,round(radius*strength))
            mask=frost.aperture(radius)
            if r!=radius:
                mask=mask.resize((2*r,2*r),Image.Resampling.BILINEAR)
            tile.paste(clear.crop((x-r,y-r,x+r,y+r)),(x-r-bounds[0],y-r-bounds[1]),mask)
            self.patch=ImageTk.PhotoImage(tile)
            self.coords(self.spot,*bounds[:2])
            self.itemconfigure(self.spot,image=self.patch,state="normal")
        else:
            self.itemconfigure(self.spot,state="hidden")
        self.melt=(x,y,strength) if strength>0 else None
        if self.melt and not self.pointer:
            self.motion=self.after(23,self.thaw)

    def cancel_motion(self):
        for job in (self.motion,self.switch_job):
            if job:
                self.after_cancel(job)
        self.pointer=self.motion=self.melt=self.switch_job=None
        self.itemconfigure(self.spot,state="hidden")

    def settle(self):
        if not (self.switch_job or self.wipe or self.drag):
            return
        self.cancel_motion()
        if self.drag_job:
            self.after_cancel(self.drag_job)
            self.drag_job=None
        if self.drag:
            self.grab_release()
            self.down=self.drag=None
        self.animate(self.target_dark,False)

    def toggle(self,animate=True):
        if self.drag:
            return
        self.cancel_motion()
        self.animate(not self.target_dark,animate)

    def start_wipe(self):
        # Lay out the other theme once. While dragging, only the narrow strip
        # crossed by the shade and controls in that strip change.
        self.focus_set()
        self.search.place_forget()
        for mode in (False,True):
            if mode not in self.sources:
                self.sources[mode]=ImageTk.PhotoImage(self.layers(mode)[1])
        self.addtag_withtag("previous","content")
        self.dtag("previous","content")
        self.old_nodes,self.nodes=self.nodes,{}
        self.dark=not self.dark
        self.render()
        self.dark=not self.dark

        self.wipe=[]
        for tag,mode in (("previous",self.dark),("content",not self.dark)):
            for item in self.find_withtag(tag):
                if item==self.shade:
                    continue
                x,y,*_=self.coords(item)
                if px(208)<y<px(self.h-55):
                    step=px(self.row_height)
                    y=px(208)+((y-px(208))//step+.5)*step
                self.wipe.append((y,item,mode))
        self.itemconfigure("content",state="hidden")
        self.itemconfigure(self.shade,state="normal")
        self.tag_raise(self.shade)
        self.edge=self.create_line(0,0,0,0,fill="#9cb9df",width=px(1))

    def position(self,p):
        if len(self.scene_cache)<2 or p==self.progress:
            return
        if not self.wipe:
            self.start_wipe()
        width,height=self.last_size
        start,end=round(self.progress*height),round(p*height)
        lo,hi=sorted((start,end))
        closing=end>start
        if hi>lo:
            self.tk.call(str(self.texture),"copy",str(self.sources[closing]),
                         "-from",0,lo,width,hi,"-to",0,lo)
            for y,item,mode in self.wipe:
                if lo<=y<hi:
                    self.itemconfigure(item,state="normal" if mode==closing else "hidden")
            self.coords(self.edge,0,end,width,end)
        self.itemconfigure(self.shade,image=switch_image(round(p*32)))
        self.progress=p

    def finish_wipe(self):
        self.wipe=None
        self.delete("previous")
        self.old_nodes=None
        self.delete(self.edge)
        self.dark=self.progress>=.5
        self.images=self.layers(self.dark)
        self.itemconfigure("content",state="normal")
        self.render()

    def animate(self,target,animate=True):
        self.target_dark=target
        if self.switch_job:
            self.after_cancel(self.switch_job)
            self.switch_job=None
        if not self.wipe and (not animate or not ui.MOTION) and len(self.scene_cache)==2:
            self.dark=target
            self.progress=float(target)
            self.images=self.layers(target)
            if target not in self.sources:
                self.sources[target]=ImageTk.PhotoImage(self.images[1])
            self.tk.call(str(self.texture),"copy",str(self.sources[target]))
            self.render()
            self.commands["theme"](target)
            self.persist()
            return
        if len(self.scene_cache)<2:
            self.dark=target
            self.progress=float(target)
            self.render()
            self.commands["theme"](target)
            self.begin(*self.last_size)
            self.persist()
            return
        start=time.perf_counter()
        origin=self.progress
        def frame():
            self.switch_job=None
            u=min(1,(time.perf_counter()-start)/max(.01,.24*abs(target-origin))) if ui.MOTION and animate else 1
            self.position(float(target) if u>=1 else origin+(target-origin)*u*u*(3-2*u))
            if u<1:
                self.switch_job=self.after(5,frame)
            else:
                self.switch_job=None
                if self.wipe:
                    self.finish_wipe()
                self.commands["theme"](target)
                self.persist()
        frame()

    def toggle_frost(self):
        path=PREFERENCE.with_name("no-frost")
        try:
            if self.frost_on:
                path.parent.mkdir(parents=True,exist_ok=True)
                path.touch()
                self.leave_spot()
            else:
                path.unlink(missing_ok=True)
            self.frost_on=not self.frost_on
        except OSError:
            self.notice("无法保存霜纹偏好",True)

    def persist(self):
        try:
            PREFERENCE.parent.mkdir(parents=True,exist_ok=True)
            PREFERENCE.write_text("dark" if self.dark else "light",encoding="utf-8")
        except OSError:
            self.notice("外观已切换，但无法保存偏好",True)

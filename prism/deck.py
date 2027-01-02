"""Search, filter and batch operations on a buffered Tk surface."""
from functools import lru_cache
from pathlib import Path
import time
import tkinter as tk

from PIL import Image, ImageTk
from prism import controls as ui
from prism.controls import px, font
from prism import frost
from prism.frost import HEADER, ROWS, FOOT
from prism.scene import spring
from prism.scroll import RowGlide

PREFERENCE=Path.home()/".codex-direct"/"appearance.txt"
LIGHT=dict(ink="#112748",muted="#455468",accent="#81511f",line="#d5ccba",paper="#f9f2df",
           tab="#d9d3c5",text="#1e3b63",hover="#fff7df",on="#f7e1b5",edge="#9b8763",
           good="#09665a",grey="#e6e1d6",alert="#9b3325",field="#fffaf0",rim="#987033")
DARK=dict(ink="#fff6dd",muted="#b8cbe1",accent="#ffda96",line="#2d4362",paper="#0c1b38",
          tab="#07142d",text="#d5e6fa",hover="#344e73",on="#2d4463",edge="#597295",
          good="#8eebd7",grey="#1e304c",alert="#ffae96",field="#081631",rim="#c29a5c")
BAR=32
SEARCH_HINT="搜索实例、模型或域名"


def initial_theme():
    return not PREFERENCE.is_file() or PREFERENCE.read_text(encoding="utf-8").strip()=="dark"


@lru_cache(maxsize=34)
def switch_image(step):
    return ImageTk.PhotoImage(frost.porthole(ui.SCALE,step))


def cap(w,h,fill,rim,icon,depth=0):
    """The foot stays in its socket while the key top moves."""
    if fill=="none":
        return ui.svg(w,h,icon)
    top=h-3
    return ui.svg(w,h,f'''
        <rect x="0.5" y="3" width="{w-1}" height="{top-.5}" rx="8" fill="#030916" opacity=".65"/>
        <g transform="translate(0 {depth})">
        <rect x=".5" y=".5" width="{w-1}" height="{top}" rx="8" fill="{fill}" stroke="{rim}"/>
        <path d="M8 2H{w-8}" stroke="#fff4d4" opacity=".42"/>
        {icon}</g>''')


def socket(c,index,active):
    # A tiny compass and a copper lead replace the generic file glyph.
    metal=c["good" if active else "rim"]
    return ui.svg(52,38,f'''
        <path d="M4 19H18" stroke="{metal}" stroke-width="1.4"/>
        <circle cx="4" cy="19" r="3" fill="{c["tab"]}" stroke="{metal}"/>
        <circle cx="34" cy="19" r="15.5" fill="{c["field"]}" stroke="{c["edge"]}"/>
        <circle cx="34" cy="19" r="12.5" fill="none" stroke="{metal}" stroke-dasharray="1 3"/>
        <g transform="rotate({index%8*11.25} 34 19)">
        <path d="M34 7L37 16L46 19L37 22L34 31L31 22L22 19L31 16Z" fill="{metal}"/>
        <path d="M34 7L37 16L34 19L46 19L37 22L34 19L34 31L31 22L34 19L22 19L31 16L34 19Z"
              fill="{c["ink"]}" opacity=".66"/></g>''')


class Deck(RowGlide,tk.Canvas):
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
        self.rebound=self.rebound_job=None
        self.row_id=None
        self.reveal_id=None
        self.runtimes={}
        self.key_counts={}
        self.permissions={}
        self.actions={}
        self.nodes={}
        self.buttons={}
        self.data=[]
        self.visible=[]
        self.message=""
        self.bad=False
        self.index=self.offset=0
        self.row_shift=0
        self.drawing_rows=False
        self.hover_point=None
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
        self.search_hint=tk.Label(self.search,text=SEARCH_HINT,font=font(12),bd=0,padx=0,pady=0,cursor="xterm")
        self.search_hint.bind("<ButtonPress-1>",lambda _:self.search.focus_set())
        ui.watch(self,self.query,lambda *_:self.filter(True))
        self.search.bind("<Map>",lambda _:self.search.focus_set())
        self.search.bind("<FocusOut>",lambda _:self.after_idle(self.hide_input))
        self.search.bind("<FocusIn>",lambda _:self.render())
        self.search.bind("<Escape>",self.escape)
        self.search.bind("<Return>",lambda _:self.focus_set())
        self.bind("<Configure>",self.resize)
        self.bind("<Unmap>",self.hide)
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
        self.cancel_glide()
        self.offset=round(self.offset)
        self.delete("margins")
        self.margins=[]
        self.clip_source=None
        if self.layout_job:
            self.after_cancel(self.layout_job)
            self.layout_job=None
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
                if self.offset%1:
                    self.clip_rows()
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
        if self.drawing_rows:
            # Cache by position in the unscrolled row, independently of the
            # fixed labels a moving item may cross behind the clipping strips.
            key=("row",kind,tuple(v+self.row_shift if i%2 else v for i,v in enumerate(coords)))
        old=self.previous.pop(key,None)
        if old is None:
            draw={"image":self.create_image,"text":self.create_text,"line":self.create_line}[kind]
            item=draw(*coords,tags=("content","rows") if self.drawing_rows else "content",**options)
        else:
            item,last=old
            if last!=options:
                self.itemconfigure(item,**{k:v for k,v in options.items() if v!=last[k]})
        self.nodes[key]=(item,options)
        if kind=="image":
            self.image_options[item]=options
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
            'exit_all':('alert',c['paper'],c['edge']),
            'solid':('#312411','#f4ca83','#a17741'),
            'tint':('accent',c['on'],c['rim']),
            'neutral':('ink',c['paper'],c['edge'])
        }[kind]
        if not enabled:
            fg,fill,line="muted",c['grey'],'none'
        else:
            self.target(key,x,y-h/2,w,h,action)
        symbol=ui.ICONS[title]
        glyph_color=c.get(fg,fg)
        icon_x=(w-21-ui.label_width(font(13,True),title)/ui.SCALE)/2
        icon=ui.glyph(symbol,icon_x,(h-16)/2-1,16,glyph_color)
        normal=cap(w,h,fill,line,icon)
        item=self.image(x+w/2,y,normal)
        label=self.text(x+w/2+11,y-1,title,13,fg,True,"center")
        if self.down or self.rebound:
            # A scroll can reuse the pressed label for a different card.
            self.coords(label,px(x+w/2+11),px(y-1))
        if enabled:
            hover="#ffdda3" if kind=="solid" else c["hover"]
            if kind=="exit_all":
                hover="#4c2b3b" if self.dark else "#ffe6e1"
            press="#dcad69" if kind=="solid" else c["field"]
            self.buttons[key]=(item,label,normal,cap(w,h,hover,c["rim"],icon),
                               cap(w,h,press,c["accent"],icon,2 if ui.MOTION else 0))
            if key in (self.hot,self.down,self.rebound):
                self.highlight(key)

    def highlight(self,key):
        if key in self.buttons:
            item,label,normal,hover,pressed=self.buttons[key]
            held=key in (self.down,self.rebound)
            im=pressed if held else hover if key==self.hot else normal
            self.itemconfigure(item,image=im)
            x,y,w,h,_=self.actions[key]
            self.image_options[item]["image"]=im
            self.coords(label,px(x+w/2+11),px(y+h/2-1+(2 if held and ui.MOTION else 0)))

    def lift_key(self,key=None):
        if self.rebound_job:
            self.after_cancel(self.rebound_job)
            self.rebound_job=None
        old,self.rebound=self.rebound,None
        if old:
            self.highlight(old)
        # Even very quick taps get one visible downstroke. Never defer the command.
        if ui.MOTION and key in self.buttons:
            self.rebound=key
            self.rebound_job=self.after(42,self.lift_key)
        self.highlight(key)

    def filter(self,reset=False,*,paint=True):
        if reset:
            self.cancel_glide()
            self.offset=0
        word=self.query.get().strip().casefold()
        self.matched={}
        results=[]
        for row in self.data:
            card=row[0]
            if word and word not in " ".join([card.name,card.model,card.host,card.id,*(name for _,name in card.key_names)]).casefold():
                match=next((slug for slug in card.model_ids if word in slug.casefold()),None)
                if not match:
                    continue
                self.matched[card.id]=match
            results.append(row)
        def running(row):
            return bool(row[2] or self.key_counts.get(row[0].id))
        self.counts=(len(results),sum(running(r) for r in results),sum(r[3]=="未启动" and not running(r) for r in results))
        self.visible=[r for r in results if self.index==0 or (running(r) if self.index==1 else r[3]=="未启动" and not running(r))]
        if self.last_size:
            if paint:
                self.render()
            else:
                # Keyboard navigation and fractional wheel input also use
                # the overview while the workbench covers its canvas.
                self.maximum=max(0,len(self.visible)-self.capacity)
                self.offset=min(self.maximum,self.offset)

    def update_data(self,data,batch,available,exit_title,exit_enabled,*,paint=True):
        self.data=data
        self.batch,self.available=batch,available
        self.exit_title,self.exit_enabled=("批量关闭" if exit_title=="全部关闭" else exit_title),exit_enabled
        self.filter(paint=paint)

    def notice(self,message,bad=False):
        self.message,self.bad=message,bad
        if self.last_size and bool(self.reveal_id)!=("reveal" in self.actions):
            self.render()

    def place_search(self):
        c=DARK if self.dark else LIGHT
        self.search.configure(fg=c["ink"],bg=c["field"],insertbackground=c["accent"],selectbackground="#355482",selectforeground="white")
        self.search.place(x=px(357),y=px(BAR),anchor="w",width=px(self.w-696))
        if self.query.get():
            self.search_hint.place_forget()
        else:
            self.search_hint.configure(fg=c["muted"],bg=c["field"])
            self.search_hint.place(x=px(4),rely=.5,anchor="w")

    def render(self):
        if self.wipe:
            self.settle()
            return
        c=self.c=DARK if self.dark else LIGHT
        w,h=self.w,self.h
        self.previous,self.nodes=self.nodes,{}
        self.image_options={}
        self.actions.clear()
        self.buttons={}
        self.target("theme",w-80,3,54,58,self.toggle)
        self.shade=self.image(w-53,BAR,switch_image(round(32*self.progress)))
        self.button("new",w-216,BAR,114,"新建实例",self.commands["new"],"solid",37)
        self.text(w-229,BAR,f"{len(self.visible)} / {len(self.data)}",13,"ink",anchor="e",limit=74,face="Consolas")
        self.image(26,BAR,ui.svg(281,39,ui.rounded(281,39,11,c["tab"],c["edge"])),"w")
        self.thumb=self.image(30,BAR,cap(91,34,c["on"],c["rim"],""),"w")
        self.coords(self.thumb,px(self.thumb_x),px(BAR))
        for i,(title,num) in enumerate(zip(("全部","运行中","未启动"),self.counts)):
            self.text(75+91*i,BAR-1,f"{title}  {num}",13,"accent" if i==self.index else "muted",True,"center",limit=84)
            self.target("tab"+str(i),30+91*i,BAR-18,91,36,lambda i=i:self.choose(i))
        focused=self.focus_get()==self.search
        search_x=321
        search_width=w-629
        self.image(search_x,BAR,ui.svg(search_width,37,ui.rounded(search_width,37,9,c["field"],c["accent" if focused else "edge"])
                   +ui.glyph('search',12,10,17,c["muted"])),"w")
        self.target("search",search_x,BAR-19,search_width,38,self.focus_search)
        if focused:
            self.place_search()
        else:
            self.text(search_x+36,BAR,self.query.get() or SEARCH_HINT+"    Ctrl+K",12,
                      "ink" if self.query.get() else "muted",limit=search_width-68)
        if self.query.get():
            self.image(w-326,BAR,ui.icon("close",15,c["muted"]))
            self.target("clear",w-341,BAR-17,32,34,lambda:self.query.set(""))
        x3=w-308
        x2=x3-105
        x1=round(x2*.59)
        for x,title in [(48,"实例名称"),(x1,"启动默认模型"),(x2+5,"运行状态"),(x3+12,"操作")]:
            self.text(x,(HEADER+ROWS)/2,title,12,"accent",True)
        room=round(h)-ROWS-FOOT
        self.capacity=max(1,room//46)
        unit=self.row_height=min(72,room/self.capacity)
        self.maximum=max(0,len(self.visible)-self.capacity)
        self.offset=max(0,min(self.offset,self.maximum))
        if self.maximum:
            self.track=room
            self.grip=max(24,self.track*self.capacity/len(self.visible))
            self.scroll_thumb=self.image(w-34,ROWS,ui.svg(5,round(self.grip),ui.rounded(5,round(self.grip),2,c["rim"])),"n")
            self.move_thumb()
        first=int(self.offset)
        fraction=self.offset-first
        shift=px(fraction*unit)
        if shift!=self.row_shift:
            tk.Canvas.move(self,"rows",0,self.row_shift-shift)
            self.row_shift=shift
        self.drawing_rows=True
        for j,(card,index,pid,stage) in enumerate(self.visible[first:first+self.capacity+bool(fraction)]):
            y=ROWS+unit*j-shift/ui.SCALE
            if j:
                self.node('line',(px(85),px(y),px(w-47),px(y)),fill=c['line'])
            mid=y+unit/2
            self.image(26,mid,socket(c,int(card.root.name[-4:],16),bool(pid)),"w")
            self.text(88,mid-10,card.display_name,14,"ink",True,limit=x1-103)
            lead=f"{self.key_counts.get(card.id,0)}/{1+len(card.key_names)} 运行" if card.key_names else card.id[-6:]
            self.text(88,mid+11,lead+" · "+card.host,12,"muted",limit=x1-103)
            info=self.runtimes.get(card.root)
            launched=info.model if info and info.model else "未核对" if pid else card.model
            secondary=f"下次 {card.model}" if pid and launched!=card.model else f"{card.count} 个模型"
            if card.id in self.matched:
                secondary="匹配 "+self.matched[card.id]
            self.text(x1,mid-10,launched or "配置异常",13,"ink",True,limit=x2-x1-10)
            self.text(x1,mid+11,secondary if not card.error else "请检查配置",12,"muted",limit=x2-x1-10)
            tone="good" if stage=="运行中" else "muted" if stage=="未启动" else "alert" if card.error else "accent"
            dot=c[tone]
            cy=mid-10 if pid else mid
            self.image(x2+10,cy,ui.svg(18,18,f'''
                 <circle cx="9" cy="9" r="8" fill="{dot}" opacity=".13"/>
                 <circle cx="9" cy="9" r="4.5" fill="{dot if pid else c["field"]}" stroke="{dot}"/>
                 <circle cx="8" cy="8" r="1.4" fill="{c["field"]}"/>'''))
            self.text(x2+24,cy,stage,12,tone,True)
            if pid:
                self.text(x2+4,mid+11,f"PID {pid}",12,"muted",face="Consolas")
            if not card.error:
                self.button("edit"+card.id,x3+78,mid,72,"编辑",lambda a=card:self.commands["edit"](a))
            self.button("more"+card.id,x3,mid,74,"更多",lambda a=card:self.commands["more"](a))
            title={"等待中":"等待中","准备中":"启动中","运行中":"切回窗口","待重启":"切回窗口","关闭中":"关闭中","不可用":"查看原因"}.get(stage,"切回窗口" if pid else "启动直连")
            self.button("launch"+card.id,w-151,mid,104,title,lambda a=card:self.commands["open"](a),"tint",36,card.error or self.permissions.get(card.id,(True,True))[0])
        self.drawing_rows=False
        if not self.visible:
            msg="没有匹配的实例" if self.query.get() else "暂无符合条件的实例" if self.data else "新建实例或从 CC Switch 导入配置"
            self.text(w/2,ROWS+room/2-(18 if not self.data else 0),msg,14,"muted",anchor="center")
            if not self.data:
                self.button("check",w/2-57,ROWS+room/2+22,114,"环境检查",lambda:self.commands["check"](),"tint")
        if "back" in self.commands:
            self.button("back",23,h-26,112,"返回工作台",self.commands["back"],"neutral")
        self.text(152,h-26,"↑ ↓ 选行    Enter 启动或切回    Shift+F10 更多",12,"text",limit=w-565)
        if self.reveal_id:
            self.button("reveal",w-390,h-26,120,"定位实例",self.reveal,"tint")
        self.button("all",w-258,h-26,111,"取消队列" if self.batch else "批量启动",self.commands["all"],
                    "neutral",36,self.batch or self.available)
        self.button("quit_all",w-137,h-26,111,self.exit_title,self.commands["quit_all"],
                    "exit_all",36,self.exit_enabled)
        if self.previous:
            self.delete(*(item for item,_ in self.previous.values()))
            self.previous.clear()
        self.focus_ring(self.key)
        if fraction:
            self.clip_rows()
        else:
            self.itemconfigure("margins",state="hidden")

    def clip_rows(self):
        # Tk canvas has no item clip. Two strips of the existing background
        # cover partial rows, underneath the fixed header and footer controls.
        if self.clip_source is not self.images or not self.find_withtag("margins"):
            self.delete("margins")
            self.clip_source=self.images
            self.margins=[]
            w,h=self.last_size
            for y,end in ((0,px(ROWS)),(h-px(FOOT),h)):
                if self.images:
                    strip=ImageTk.PhotoImage(self.images[1].crop((0,y,w,end)))
                    self.margins.append(strip)
                    self.create_image(0,y,image=strip,anchor="nw",tags="margins")
                else:
                    self.create_rectangle(0,y,w,end,outline="",fill=self["bg"],tags="margins")
        self.itemconfigure("margins",state="normal")
        self.tag_raise("rows",self.spot)
        self.tag_raise("margins","rows")

    def locate(self,ident):
        self.cancel_glide()
        for i,(card,*_) in enumerate(self.visible):
            if card.id==ident:
                self.row_id=ident
                self.reveal_id=None
                self.offset=min(i,max(round(self.offset),i-self.capacity+1))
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
            i=ids.index(self.row_id)+direction if self.row_id in ids else round(self.offset)
            self.locate(ids[max(0,min(i,len(ids)-1))])
        return "break"

    def more(self,event):
        self.cancel_glide()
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
            x,y,w,h,_=self.actions[key]
            tags="ring"
            for prefix in ("more","edit","launch"):
                if key.startswith(prefix):
                    if not ROWS<=y+h/2<self.h-FOOT:
                        self.key=None
                        return
                    self.row_id=key[len(prefix):]
                    tags=("rows","ring")
            if self.focus_get()!=self:
                return
            # Open corners leave the bevel visible and locate the selected row.
            for a,s in ((x,1),(x+w,-1)):
                for b,t in ((y,1),(y+h,-1)):
                    self.create_line(px(a+s*7),px(b),px(a),px(b),px(a),px(b+t*6),
                                     width=px(2),fill=self.c["accent"],tags=tags)

    def tab(self,event):
        self.settle()
        self.scroll(0)
        items=[key for key,(_,_,_,_,command) in self.actions.items() if command]
        direction=-1 if event.state&1 else 1
        self.focus_set()
        i=items.index(self.key) if self.key in items else (-1 if direction>0 else 0)
        self.focus_ring(items[(i+direction)%len(items)])
        return "break"

    def enter(self,event):
        self.cancel_glide()
        self.settle()
        if self.key in self.actions and self.actions[self.key][-1]:
            self.lift_key(self.key)
            self.actions[self.key][-1]()
        return "break"

    def focus_search(self):
        self.place_search()
        # Ctrl+K can place both the canvas and the entry in the same tick.
        # Windows only accepts focus after the entry has a mapped parent.
        if self.search.winfo_ismapped():
            self.search.focus_set()
        self.search.selection_range(0,"end")
        self.render()

    def escape(self,event):
        if self.query.get():
            self.query.set("")
        elif "back" in self.commands:
            self.commands["back"]()
        return "break"

    def hide_input(self):
        if self.focus_get()!=self.search:
            self.search.place_forget()
            self.render()

    def scroll(self,amount):
        self.cancel_glide()
        self.show_rows(round(self.offset+amount))

    def move_thumb(self):
        top=ROWS+(self.track-self.grip)*self.offset/self.maximum
        self.coords(self.scroll_thumb,px(self.w-34),px(top))
        self.target("scroll",self.w-44,top,19,self.grip,None)

    def show_rows(self,position):
        pos=min(self.maximum,max(0,position))
        if pos!=self.offset:
            # Between two row boundaries the exact same items stay visible.
            # Move their paint and click targets in lockstep. A crossing, a
            # new filter or a settled list still receives a full layout.
            moving=pos%1 and self.offset%1 and int(pos)==int(self.offset) and not self.wipe
            self.offset=pos
            if moving:
                shift=px((pos%1)*self.row_height)
                dy=self.row_shift-shift
                if not dy:
                    return
                self.row_shift=shift
                tk.Canvas.move(self,"rows",0,dy)
                for key,(x,y,w,h,action) in self.actions.items():
                    if key.startswith(("edit","more","launch")):
                        self.actions[key]=(x,y+dy/ui.SCALE,w,h,action)
                self.move_thumb()
            else:
                self.render()
            if self.hover_point and not self.scroll_drag:
                self.update_hover(self.hover_point)

    def glide(self,ticks):
        if self.down or self.drag or self.scroll_drag:
            return "break"
        self.settle()
        return self.wheel_rows(ticks,self.offset,self.maximum,2)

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
            age=time.perf_counter()-start if ui.MOTION and animate else 1
            dest=30+i*91
            self.thumb_x=old+(dest-old)*spring(age)
            self.coords(self.thumb,px(self.thumb_x),px(BAR))
            self.tab_job=self.after(14,run) if age<.21 else None
        run()

    def hit(self,e):
        for name,(x,y,w,h,_) in reversed(self.actions.items()):
            if name.startswith(("edit","more","launch")) and not px(ROWS)<=e.y<self.last_size[1]-px(FOOT):
                continue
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
        self.hover_point=e
        hit=self.update_hover(e)
        if hit or px(HEADER)<=e.y<=px(self.h-FOOT) or not self.frost_on:
            self.leave_spot()
        elif ui.MOTION and self.switch_job is None:
            self.pointer=(max(0,min(self.last_size[0],e.x)),max(0,min(self.last_size[1],e.y)))
            if self.motion is None:
                self.motion=self.after(14,self.thaw)

    def update_hover(self,e):
        hit=self.hit(e)
        if hit!=self.hot:
            old=self.hot
            self.hot=hit
            self.configure(cursor="sb_v_double_arrow" if hit in ("theme","scroll") else "xterm" if hit=="search" else "hand2" if hit else "")
            self.highlight(old)
            self.highlight(hit)
        return hit

    def leave_spot(self):
        self.pointer=None
        if not ui.MOTION:
            if self.motion:
                self.after_cancel(self.motion)
            self.motion=self.melt=None
            self.itemconfigure(self.spot,state="hidden")
            return
        if self.melt and not self.motion:
            self.motion=self.after(20,self.thaw)

    def leave(self,e):
        self.hover_point=None
        self.leave_spot()
        if self.hot:
            old=self.hot
            self.hot=None
            self.highlight(old)

    def hide(self,e):
        self.cancel_glide()
        self.settle()
        self.scroll(0)
        self.cancel_motion()
        down=self.down
        self.down=self.scroll_drag=None
        self.highlight(down)
        self.lift_key()
        self.leave(e)
        if self.tab_job:
            self.after_cancel(self.tab_job)
            self.tab_job=None
            self.thumb_x=30+91*self.index
            self.coords(self.thumb,px(self.thumb_x),px(BAR))

    def drag_frame(self):
        self.drag_job=None
        if self.drag and self.destination!=self.progress:
            self.position(self.destination)

    def press(self,e):
        self.cancel_glide()
        if self.hit(e)!="theme":
            self.settle()
        self.lift_key()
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
            if down==self.hit(e) and self.actions[down][-1]:
                self.lift_key(down)
                self.focus_ring(down)
                self.actions[down][-1]()
            else:
                self.highlight(down)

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
        self.scroll(0)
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
                if px(ROWS)<y<px(self.h-FOOT):
                    step=self.row_height*ui.SCALE
                    y=px(ROWS)+((y-px(ROWS))//step+.5)*step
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

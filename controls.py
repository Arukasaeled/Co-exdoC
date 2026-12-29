"""Lightweight Tk 9 controls. All artwork is local and scaled to the display."""
import ctypes
import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont

PAPER = "#ffffff"
BG = "#f4f6fb"
INK = "#18213b"
MUTED = "#626e86"
LINE = "#e5e9f2"
ACCENT = "#5056d9"
SCALE = 1
MOTION = True
DARK = False

def setup(win):
    global SCALE
    SCALE = ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(win.winfo_id())) / 96
    motion_preference()


def motion_preference():
    global MOTION
    flag = ctypes.c_int()
    if ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(flag),0):
        MOTION = bool(flag.value)

def rescale_widgets(parent,old):
    def scaled(value):
        return round(int(value)*SCALE/old)
    for child in parent.winfo_children():
        if isinstance(child,(tk.Menu,tk.Toplevel)):
            continue
        if isinstance(child,Button):
            child.render()
            continue
        if "font" in child.keys():
            style=child.tk.splitlist(child["font"])
            if len(style)>=2 and str(style[1]).startswith("-"):
                child.configure(font=(style[0],scaled(style[1]),*style[2:]))
        if "wraplength" in child.keys() and int(child["wraplength"]):
            child.configure(wraplength=scaled(child["wraplength"]))
        manager=child.winfo_manager()
        if manager in ("grid","pack"):
            info=getattr(child,manager+"_info")()
            margins={}
            for key in ("padx","pady","ipadx","ipady"):
                values=info[key]
                margins[key]=tuple(map(scaled,values)) if isinstance(values,tuple) else scaled(values)
            getattr(child,manager+"_configure")(**margins)
        rescale_widgets(child,old)


def px(n):
    return round(n*SCALE)

def font(size=13,bold=False,face="Microsoft YaHei UI"):
    return (face,-px(size),"bold" if bold else "normal")

@lru_cache(maxsize=32)
def metrics(style):
    return tkfont.Font(font=style)

@lru_cache(maxsize=128)
def label_width(style,text):
    return metrics(style).measure(text)

@lru_cache(maxsize=1024)
def fit(text,style,width):
    f=metrics(style)
    if f.measure(text)<=width:
        return text
    lo,hi=0,len(text)
    while lo<hi:
        mid=(lo+hi+1)//2
        if f.measure(text[:mid]+"…")<=width:
            lo=mid
        else:
            hi=mid-1
    return text[:lo]+"…"

PATHS={
 "layers":'M2 8L12 2L22 8L12 14Z M2 12L12 18L22 12M2 16L12 22L22 16',
 "more":'M5 12h.5M12 12h.5M19 12h.5',
 "add":'M12 4V20M4 12H20',
 "back":'M20 12H4M11 5L4 12L11 19',
 "play":'M6 4Q6 2.8 7.3 3.6L20 11Q21.6 12 20 13L7.3 20.4Q6 21.2 6 20Z',
 "all":'M3 5L13 12L3 19ZM13 5L22 12L13 19',
 "focus":'M9 4H5Q3 4 3 6V18Q3 20 5 20H18Q20 20 20 18V14M12 3H21V12M21 3L10 14',
 "copy":'M6 15H5Q3 15 3 13V5Q3 3 5 3H13Q15 3 15 5V6M11 9H19Q21 9 21 11V19Q21 21 19 21H11Q9 21 9 19V11Q9 9 11 9Z',
 "edit":'M4 16L16 4Q18 2 20 4Q22 6 20 8L8 20L3 21ZM14 6L18 10M13 21H21',
 "sync":'M4 10A8.3 8.3 0 0 1 18.5 6.5L21 9M21 4V9H16M20 14A8.3 8.3 0 0 1 5.5 17.5L3 15M3 20V15H8',
 "link":'M10 13A4.5 4.5 0 0 0 16.5 13L20 9.5A4.5 4.5 0 0 0 13.5 3L11.5 5M14 11A4.5 4.5 0 0 0 7.5 11L4 14.5A4.5 4.5 0 0 0 10.5 21L12.5 19',
 "import":'M12 3V15M7 10L12 15L17 10M3 15V19Q3 21 5 21H19Q21 21 21 19V15',
 "search":'M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10M15 15L21 21',
 "lock":'M7 10V7A5 5 0 0 1 17 7V10M6 10H18Q20 10 20 12V19Q20 21 18 21H6Q4 21 4 19V12Q4 10 6 10ZM12 14V17',
 "close":'M6 6L18 18M18 6L6 18',
 "power":'M12 2V11M6.3 5.5A9 9 0 1 0 17.7 5.5',
 "undo":'M9 5L3 11L9 17M3 11H14Q21 11 21 19',
 "查看原因":'M12 8V12M12 16V17',
 "save":'M4 12L10 18L21 6',
 "folder":'M2 7Q2 5 4 5H10L13 8H20Q22 8 22 10V18Q22 20 20 20H4Q2 20 2 18Z',
 "clock":'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 7V12L16 14',
}

def glyph(name,x,y,size,color):
    fill=color if name=="play" else "none"
    return (f'<path transform="translate({x} {y}) scale({size/24})" d="{PATHS[name]}" '
            f'stroke="{color}" fill="{fill}" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round"/>')

@lru_cache(maxsize=220)
def svg(w,h,body):
    return tk.PhotoImage(format="svg",data=f'<svg xmlns="http://www.w3.org/2000/svg" width="{px(w)}" height="{px(h)}" viewBox="0 0 {w} {h}">{body}</svg>')

def rounded(w,h,r,fill,line="none"):
    return f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{r}" fill="{fill}" stroke="{line}"/>'

def icon(name, size=16, color=MUTED):
    return svg(size,size,glyph(name,0,0,size,color))

def folder(index):
    # Offset sheets inside a translucent folder, inspired by LeiBox's folder interaction.
    a,b,c=[("#554ac9","#9799ff","#6555da"),("#156d91","#6ccee1","#1994b9"),
           ("#aa541e","#ffbf7b","#ef8253"),("#296d5c","#7bdbc0","#2fa88c"),
           ("#943d76","#f6a5d5","#d35f9e")][index%5]
    return svg(46,44,f'''
    <defs><linearGradient id="f" x1="0" y1="0" x2="0.2" y2="1">
    <stop offset="0" stop-color="{b}"/><stop offset="1" stop-color="{c}"/></linearGradient></defs>
    <ellipse cx="23" cy="38" rx="17" ry="3.5" fill="{a}" opacity=".12"/>
    <path d="M4 10Q4 6 8 6H17L22 10H38Q42 10 42 14V34Q42 38 38 38H8Q4 38 4 34Z" fill="{a}"/>
    <rect x="7" y="11" width="30" height="20" rx="3" fill="{b}" transform="rotate(-9 22 20)"/>
    <rect x="9" y="12" width="30" height="20" rx="3" fill="#fff" transform="rotate(4 22 22)"/>
    <path d="M3 19Q2.5 15 7 15H39Q43.5 15 43 19L41 34Q40.5 38 36 38H10Q5.5 38 5 34Z" fill="url(#f)" stroke="{b}" stroke-width=".8"/>
    <path d="M7 16H39" stroke="#fff" opacity=".55"/>
    <path d="M17 23L21 26.5L17 30M24 30H29" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.1"/>''')

def picture(parent,image):
    obj=tk.Label(parent,image=image,bg=parent["bg"],bd=0,padx=0,pady=0)
    obj.image=image
    return obj

ICONS={"会话预览":"link","归档":"folder","更多":"more","环境检查":"sync","选项":"edit","定位实例":"search","批量关闭":"power","批量启动":"all","关闭":"power","全部关闭":"power","撤销关闭":"undo","关闭中":"clock",
       "获取模型":"sync","获取中":"clock","添加供应商":"add",
       "查看原因":"clock","新建实例":"add","读取会话链接":"link","返回实例":"back","从 CC Switch 导入":"import",
       "全部启动":"all","刷新":"sync","复制":"copy","编辑":"edit","启动直连":"play",
       "切回窗口":"focus","保存配置":"save","创建实例":"add","读取":"link",
       "复制选中文字":"copy","取消队列":"close","启动中":"clock","等待中":"clock"}

class Button(tk.Button):
    def __init__(self,parent,text,action,primary=False,*,kind=None,small=False):
        self.kind=kind or ("primary" if primary else "normal")
        self.small=small
        self.hover=self.down=self.focused=False
        self.base=parent["bg"]
        super().__init__(parent,text=text,command=action,cursor="hand2",bg=self.base,activebackground=self.base,
                         font=font(13,True),bd=0,highlightthickness=0,relief="flat",takefocus=True,
                         padx=0,pady=0,overrelief="flat",compound="none")
        for ev,flag,on in (("Enter","hover",True),("Leave","hover",False),("ButtonPress-1","down",True),
                           ("ButtonRelease-1","down",False),("FocusIn","focused",True),("FocusOut","focused",False)):
            self.bind("<"+ev+">",lambda e,k=flag,v=on:self.mark(k,v))
        self.bind("<Return>",lambda e:self.invoke())
        self.render()

    def mark(self,k,v):
        if getattr(self,k)==v:
            return
        setattr(self,k,v)
        self.render()

    def set_action(self,text,disabled=False):
        state="disabled" if disabled else "normal"
        if text!=self["text"] or (self["state"]=="disabled")!=disabled:
            self.configure(text=text,state=state)
            self.render()

    def render(self):
        text=self["text"]
        key=ICONS.get(text)
        disabled=self["state"]=="disabled"
        fg,fill,border,hover,press={
            "primary":("#ffffff","#465adb","#465adb","#424ac3","#33399e"),
            "normal":("#39425e",PAPER,"#dce1ed","#f5f6ff","#e6e9fc"),
            "quiet":("#52607b",self.base,self.base,"#edf0fa","#e4e7f7"),
            "tint":("#484cc8","#eff0ff","#e7e9ff","#e1e3ff","#d5d9fc")
        }[self.kind]
        if DARK and self.kind!="primary":
            fg,fill,border,hover,press=INK,self.base,self.base,"#3c506d","#2d4164"
        if disabled:
            fg,fill,border="#7e889d","#edf0f5","#edf0f5"
        elif self.hover:
            fill=press if self.down else hover
        elif DARK and self.kind=="tint":
            fill,border,fg="#283f67","#334e7c","#c2d9ff"
        if self.focused:
            border="#737bff"
        h=32 if self.small else 36
        size=16
        w=round(label_width(font(13,True),text)/SCALE)+(20 if key else 0)+(20 if self.small else 26)
        img=rounded(w,h,9,fill,border)
        if key:
            img+=glyph(key,10 if self.small else 13,(h-size)/2,size,fg)
        # A separate text child keeps the native Tk button keyboard bindings.
        self.image=svg(w,h,img)
        self.configure(image=self.image,disabledforeground=fg)
        if not hasattr(self,'caption'):
            self.caption=tk.Label(self,bd=0,padx=0,pady=0,font=font(13,True),cursor="hand2")
            for event in ("<ButtonPress-1>","<ButtonRelease-1>"):
                self.caption.bind(event,lambda e,ev=event:self.event_generate(ev,x=e.x+self.caption.winfo_x(),y=e.y+self.caption.winfo_y()))
        self.caption.configure(text=text,bg=fill,fg=fg)
        self.caption.place(relx=.5,rely=.5,x=px(11 if key else 0),y=int(self.down),anchor="center")

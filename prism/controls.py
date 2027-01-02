"""Lightweight Tk 9 controls. All artwork is local and scaled to the display."""
import ctypes
import time
from prism.scene import MINIMUM, spring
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
# Only this exact colour is clear in the layered child. Keep it close to the
# ink under the silk-screen so antialiased glyphs retain their dark edges.
CLEAR = "#13284b"

def watch(owner,variable,callback):
    # Tcl retains the callback, which can in turn own the entire form.
    # Remove it with the widget, even when the Python objects form a cycle.
    token=variable.trace_add("write",callback)
    owner.bind("<Destroy>",lambda e:variable.trace_remove("write",token),add="+")

def display_scale(win):
    # Fit the entire painted silhouette on a small high-DPI display.
    import win32api
    hwnd=win.winfo_id()
    dpi=ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(hwnd)) or 96
    x,y,r,b=win32api.GetMonitorInfo(win32api.MonitorFromWindow(hwnd,2))["Work"]
    return min(dpi/96,(r-x)/(MINIMUM[0]+8),(b-y)/(MINIMUM[1]+8))


def setup(win):
    global SCALE
    SCALE = display_scale(win)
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
    tint=("#deb674","#9ebce1","#88beb3","#c1afde","#ebb58a")[index%5] if DARK else (
          "#946132","#315690","#1d6559","#664793","#934f39")[index%5]
    return svg(42,42,f'''
    <path d="M21 2L37 11V31L21 40L5 31V11Z" fill="{tint}" fill-opacity=".09" stroke="{tint}" stroke-width="1.15"/>
    <path d="M21 10L30 15V26L21 31L12 26V15ZM12 15L21 20L30 15M21 20V31"
          stroke="{tint}" stroke-width="1.6" fill="none" stroke-linejoin="round"/>''')

def picture(parent,image):
    obj=tk.Label(parent,image=image,bg=parent["bg"],bd=0,padx=0,pady=0)
    obj.image=image
    return obj

ICONS={"返回工作台":"back","会话预览":"link","归档":"folder","更多":"more","环境检查":"sync","选项":"edit","定位实例":"search","批量关闭":"power","批量启动":"all","关闭":"power","全部关闭":"power","撤销关闭":"undo","关闭中":"clock",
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
        self.depth=0.0
        self.press_job=None
        self.base=parent["bg"]
        super().__init__(parent,text=text,command=action,cursor="hand2",bg=self.base,activebackground=self.base,
                         font=font(13,True),bd=0,highlightthickness=0,relief="flat",takefocus=True,
                         padx=0,pady=0,overrelief="flat",compound="center")
        for ev,flag,on in (("Enter","hover",True),("Leave","hover",False),("ButtonPress-1","down",True),
                           ("ButtonRelease-1","down",False),("FocusIn","focused",True),("FocusOut","focused",False)):
            self.bind("<"+ev+">",lambda e,k=flag,v=on:self.mark(k,v))
        self.bind("<Return>",lambda e:(self.invoke(),"break")[1])
        self.bind("<Control-Return>",lambda e:None)
        self.bind("<Destroy>",lambda e:self.after_cancel(self.press_job) if self.press_job else None)
        self.render()

    def mark(self,k,v):
        if getattr(self,k)==v:
            return
        setattr(self,k,v)
        if k=="down":
            self.press_to(float(v))
        else:
            self.render()

    def press_to(self,target):
        if self.press_job:
            self.after_cancel(self.press_job)
        start=time.perf_counter()
        origin=max(.8,self.depth) if target else self.depth
        def frame():
            age=(time.perf_counter()-start)*(2.1 if target else 1.3)
            self.depth=origin+(target-origin)*spring(age) if MOTION else 0
            self.render()
            self.press_job=self.after(12,frame) if MOTION and age<.21 else None
        frame()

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
            "switch":("#201c23","#ffcd78","#e89f39","#ffe7a1","#e6aa5a"),
            "primary":("#ffffff","#224f9f","#224f9f","#143e87","#132f67"),
            "normal":("#39425e",PAPER,"#dce1ed","#f5f6ff","#e6e9fc"),
            "quiet":("#52607b",self.base,self.base,"#edf0fa","#e4e7f7"),
            "tint":("#204787","#e6ecf7","#cbd6e8","#d5e2f7","#bfd1ee")
        }[self.kind]
        if DARK and self.kind not in ("primary","switch"):
            base="#172d50" if self.base==CLEAR else self.base
            fg,fill,border,hover,press=INK,base,("#516b8e" if self.kind=="normal" else base),"#3c506d","#2d4164"
        elif self.base==CLEAR and self.kind=="quiet":
            fill,border=PAPER,"#ccb894"
        if disabled:
            fg,fill,border=("#a7b3ca","#283957","#283957") if DARK else ("#68748b","#e7eaf0","#e7eaf0")
        elif self.hover:
            fill=press if self.down else hover
        elif DARK and self.kind=="tint":
            fill,border,fg="#283f67","#334e7c","#c2d9ff"
        if self.focused:
            border="#d29541"
        h=32 if self.small else 36
        size=14 if self.small else 16
        w=round(label_width(font(13,True),text)/SCALE)+(26 if key else 0)+(20 if self.small else 26)
        press=round(self.depth*4)*.5 if MOTION else 0
        switch=self.kind=="switch"
        if switch:
            h,w=36,w+14
        img=rounded(w-2*press,h-2*press,9,fill,border)
        if switch and not disabled:
            ww,hh=w-2*press,h-2*press
            dark="#be8648" if self.down else "#e5b76e"
            rim="#ffffff" if self.focused else "#bc8849"
            img=f'''<defs><linearGradient id="amber" x1="0" y1="0" x2="0" y2="1">
            <stop stop-color="#fff1c2"/><stop offset=".35" stop-color="{fill}"/>
            <stop offset="1" stop-color="{dark}"/></linearGradient></defs>
            <rect x=".5" y=".5" width="{ww-1}" height="{hh-2}" rx="11" fill="url(#amber)" stroke="{rim}"/>
            <path d="M9 2H{ww-9}" stroke="#fff7d4" opacity=".65"/>'''
            img+=glyph(key or "clock",9,9,16,"#503415")
        elif key:
            img+=glyph(key,6 if self.small else 7,(h-size)/2,size,fg)
        if press:
            img=f'<g transform="translate({press} {press})">{img}</g>'
        # One native hit target: moving between the caption and icon must not
        # generate a leave on the button or require synthetic click forwarding.
        self.image=svg(w,h,img)
        self.configure(image=self.image,fg=fg,activeforeground=fg,disabledforeground=fg)

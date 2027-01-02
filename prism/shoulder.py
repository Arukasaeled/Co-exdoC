"""Keyboard-accessible shoulder keys and bottom silk-screen legends."""
import tkinter as tk
from pathlib import Path
from PIL import Image, ImageTk

from prism import controls as ui
from prism.controls import px,font
from prism.board import Surface

ui.PATHS.update({
    "preview":"M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z M7 8h10 M7 12h6",
    "archive":"M3 4H21V9H3Z M5 9V20H19V9M10 13H14",
    "options":"M3 7H7M11 7H21M3 17H13M17 17H21M7 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M13 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
    "min":"M5 12H19",
    "moon":"M20.6 14.5A9 9 0 1 1 9.5 3.4A8 8 0 0 0 20.6 14.5Z",
    "sun":"M7 12a5 5 0 1 0 10 0a5 5 0 1 0-10 0M12 1V3M12 21V23M1 12H3M21 12H23M4 4L5.5 5.5M18.5 18.5L20 20M4 20L5.5 18.5M18.5 5.5L20 4",
})
TOOLS = [
    ("search","搜索实例  Ctrl+K"), ("preview","会话预览"), ("import","从 CC Switch 导入"),
    ("all","批量启动"), ("power","批量关闭"),
    ("moon","切换主题  Ctrl+T"), ("options","归档、刷新与设置"),
    ("min","最小化"), ("close","退出管理器  Alt+F4"),
]


class Key(Surface):
    """Small native canvas key on the same surface as the painted shoulder."""
    draggable=False

    def __init__(self,parent,key,title,action,hint):
        super().__init__(parent,takefocus=True,cursor="hand2")
        self.key,self.title,self.invoke=key,title,action
        self.hover=self.pressed=self.focused=False
        self.bind("<Enter>",lambda e:(self.mark("hover",True),hint(self.title)))
        self.bind("<Leave>",lambda e:(self.mark("hover",False),hint("")))
        self.bind("<ButtonPress-1>",lambda e:self.mark("pressed",True))
        self.bind("<ButtonRelease-1>",self.release)
        self.bind("<FocusIn>",lambda e:(self.mark("focused",True),hint(self.title)))
        self.bind("<FocusOut>",lambda e:(self.mark("focused",False),hint("")))
        self.bind("<Return>",lambda e:(self.invoke(),"break")[1])
        self.bind("<space>",lambda e:(self.invoke(),"break")[1])
        self.bind("<Control-Return>",lambda e:None)
        self.draw()

    def release(self,e):
        active=self.pressed and 0<=e.x<self.winfo_width() and 0<=e.y<self.winfo_height()
        self.mark("pressed",False)
        if active:
            self.invoke()

    def mark(self,attr,value):
        setattr(self,attr,value)
        self.draw()

    def draw(self):
        self.delete("cap")
        name="sun" if self.key=="moon" and ui.DARK else self.key
        lit=self.hover or self.focused
        fg="#ffda91" if lit else "#e5ebf7"
        if lit and name in ("close","power"):
            fg="#ffb694"
        dy=2 if self.pressed and ui.MOTION else 0
        # A solid cap is also the hit target in the keyed child window.
        fill="#09152e" if self.pressed else "#293e62" if lit else "#14294a"
        edge="#deb572" if lit else "#55678a" if self.key in ("min","close") else "#2e4569"
        body=ui.rounded(30,30,11,fill,edge)
        if not self.pressed:
            body+='<path d="M8 2Q15 .6 22 2" fill="none" stroke="#a0bade" opacity=".35"/>'
        self.cap=ui.svg(30,30,body+ui.glyph(name,6.5,6.5+dy,17,fg))
        self.create_image(px(15),px(15),image=self.cap,tags="cap")


class Shoulder(Surface):
    def __init__(self,parent,commands,hint):
        super().__init__(parent,height=px(51))
        self.tools = {}
        self.pid = self.record = None
        self.mark=None
        self.appearance=None
        self.bind("<Configure>",lambda e:self.draw(),add="+")
        self.bind("<Double-Button-1>",lambda e:commands["more"]())
        for key,title in [("more","实例详情、复制、关闭或归档"),*TOOLS]:
            self.tools[key]=Key(self,key,title,commands[key],hint)

    def draw(self,record=None):
        appearance=(ui.SCALE,ui.DARK,self.winfo_width())
        if record is not None:
            self.record=record
        if not self.record:
            return
        name,stage,self.pid,key_name=self.record
        caption=name if stage in ("草稿","只读") else "管理  /  "+stage if stage.endswith("项") else "多开管理器"
        if key_name:
            room=self.winfo_width()*.23-px(145)
            caption=ui.fit(key_name,font(13),max(px(48),room))
        if self.appearance==(appearance,caption):
            return
        self.appearance=appearance,caption
        self.delete("silk")
        self.configure(height=px(51))
        x=-112
        for key,btn in reversed(self.tools.items()):
            btn.place(relx=1,x=px(x),y=px(25),anchor="e",width=px(30),height=px(30))
            btn.draw()
            x-=45 if key in ("all","min","search","moon") else 34
        if not self.mark or self.mark.width()!=px(34):
            with Image.open(Path(__file__).parent.parent/"assets"/"FloorMirror.ico") as icon:
                self.mark=ImageTk.PhotoImage(icon.convert("RGBA").resize((px(34),)*2,Image.Resampling.LANCZOS),master=self)
        left=self.winfo_width()*.105
        self.create_image(left,px(25),image=self.mark,tags="silk")
        self.create_text(left+px(23),px(24),anchor="w",text="Co-exdoC",font=font(21,True,"Segoe UI"),
                         fill="#fff3da",tags="silk")
        self.create_text(left+px(133),px(26),anchor="w",text=caption,font=font(13),
                         fill="#c2d2ef",tags="silk")

class Legend(Surface):
    def __init__(self,parent):
        super().__init__(parent,height=px(34))
        self.message=""
        self.bad=False
        self.bind("<Configure>",lambda e:self.draw(),add="+")

    def show(self,message,bad):
        if (self.message,self.bad)==(message,bad):
            return
        self.message,self.bad=message,bad
        self.draw()

    def draw(self):
        self.delete("silk")
        w=self.winfo_width()
        if w<24:
            return
        face=font(12)
        value=self.message or ("滚轮切换    ·    Ctrl+Enter 保存" if w>px(210) else "Ctrl+Enter 保存")
        fg="#ffb39b" if self.bad else "#b7c7e2"
        limit=w-px(16)
        if ui.label_width(face,value)>limit:
            first=ui.fit(value,face,limit)[:-1]
            value=first+"\n"+ui.fit(value[len(first):].strip(),face,limit)
        self.create_text(w//2,px(25),anchor="center",text=value,fill=fg,font=face,justify="center",tags="silk")

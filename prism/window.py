"""A single top-level Tk HWND, its native children and per-pixel alpha compositing."""
import ctypes as C
from ctypes import wintypes as W
import struct
import time
import tkinter as tk

import win32api
import win32con as wc
import win32gui as gui

from prism import controls as ui
from prism.d3d import Painter
from prism.scene import DEFAULT, DIAL_MIN_READ_DELAY_MS, DIAL_READ_DELAY_MS, MINIMUM, Scene, primary_key, viewport

gdi = C.WinDLL("gdi32",use_last_error=True)
gdi.CreateCompatibleDC.restype=W.HDC
gdi.CreateDIBSection.restype=W.HBITMAP
gdi.SelectObject.restype=W.HANDLE
gdi.DeleteObject.argtypes=(W.HANDLE,)
gdi.DeleteDC.argtypes=(W.HDC,)
user=C.WinDLL("user32",use_last_error=True)
winmm=C.WinDLL("winmm")
user.UpdateLayeredWindow.argtypes=(W.HWND,W.HDC,C.c_void_p,C.POINTER(W.SIZE),W.HDC,
                                   C.POINTER(W.POINT),W.DWORD,C.c_void_p,W.DWORD)


class FrameBuffer:
    """One top-down DIB for D3D readback and desktop composition."""
    def __init__(self,width,height):
        self.extent=W.SIZE(width,height)
        self.origin=W.POINT()
        self.blend=(C.c_ubyte*4)(0,0,255,wc.AC_SRC_ALPHA)
        self.dc=W.HDC(gdi.CreateCompatibleDC(None))
        if not self.dc:
            raise C.WinError(C.get_last_error())
        info=struct.pack("IiiHHIIiiII",40,width,-height,1,32,0,0,0,0,0,0)
        ptr=C.c_void_p()
        self.bitmap=W.HBITMAP(gdi.CreateDIBSection(self.dc,info,0,C.byref(ptr),None,0))
        if not self.bitmap:
            gdi.DeleteDC(self.dc)
            raise C.WinError(C.get_last_error())
        self.before=W.HANDLE(gdi.SelectObject(self.dc,self.bitmap))
        if not self.before:
            gdi.DeleteObject(self.bitmap)
            gdi.DeleteDC(self.dc)
            raise C.WinError(C.get_last_error())
        self.pixels=(C.c_ubyte*(4*width*height)).from_address(ptr.value)

    def present(self,owner):
        # ULW_ALPHA uses the premultiplied alpha both for compositing and for
        # desktop hit testing. Zero-alpha runs pass through across processes.
        if not user.UpdateLayeredWindow(owner,None,None,C.byref(self.extent),self.dc,
                                        C.byref(self.origin),0,C.byref(self.blend),wc.ULW_ALPHA):
            raise C.WinError(C.get_last_error())

    def close(self):
        gdi.SelectObject(self.dc,self.before)
        gdi.DeleteObject(self.bitmap)
        gdi.DeleteDC(self.dc)


def minimum():
    return tuple(map(ui.px,MINIMUM))


def fit_window(win):
    x,y,right,bottom = win32api.GetMonitorInfo(win32api.MonitorFromPoint((0,0)))["Work"]
    width = min(ui.px(DEFAULT[0]),right-x)
    height = min(ui.px(DEFAULT[1]),bottom-y-ui.px(6))
    w,h=minimum()
    width,height=max(w,width),max(h,height)
    win.geometry(f"{width}x{height}+{x+(right-x-width)//2}+{y+(bottom-y-height)//2}")
    win.minsize(w,h)
    win.overrideredirect(True)


class Shell:
    def __init__(self,win,home,actions,canvas,client):
        self.win,self.home,self.actions = win,home,actions
        self.canvas,self.client=canvas,client
        self.scene = Scene()
        self.painter = Painter()
        self.buffer = self.job = self.drag = None
        self.drag_job = self.drag_point = None
        self.due = self.next_frame = 0.
        self.submitted = self.readback_job = self.repaint_at = None
        self.interval = None
        self.precise = False
        self.size = None
        self.wheel = 0
        self.last_scroll=-1.
        self.turn = None
        self.dial_widget = None
        self.resize = self.dead = False
        self.owner = gui.GetParent(win.winfo_id())
        self.hwnd = canvas.winfo_id()
        self.frame=None
        # Windows 8+ lets a WS_CHILD keep native Tk painting inside the
        # layered root. The client never gets its own desktop Z-order slot.
        child=client.winfo_id()
        ex=gui.GetWindowLong(child,wc.GWL_EXSTYLE)
        gui.SetWindowLong(child,wc.GWL_EXSTYLE,ex|wc.WS_EX_LAYERED)
        # Only the child is keyed. The parent retains continuous alpha and
        # owns all desktop hit testing, including holes outside the artwork.
        key=win32api.RGB(*bytes.fromhex(ui.CLEAR[1:]))
        gui.SetLayeredWindowAttributes(child,key,255,wc.LWA_COLORKEY|wc.LWA_ALPHA)
        ex = gui.GetWindowLong(self.owner,wc.GWL_EXSTYLE)
        gui.SetWindowLong(self.owner,wc.GWL_EXSTYLE,(ex|wc.WS_EX_APPWINDOW|wc.WS_EX_LAYERED)&~wc.WS_EX_TOOLWINDOW)
        style = gui.GetWindowLong(self.owner,wc.GWL_STYLE)
        gui.SetWindowLong(self.owner,wc.GWL_STYLE,style|wc.WS_MINIMIZEBOX)
        win.bind("<Configure>",self.configure,add="+")
        win.bind("<Map>",self.configure,add="+")
        win.bind("<Motion>",self.track_client,add="+")
        win.bind("<Leave>",self.leave,add="+")
        win.bind("<ButtonPress-1>",self.client_press,add="+")
        win.bind("<B1-Motion>",self.client_move,add="+")
        win.bind("<ButtonRelease-1>",self.end_drag,add="+")
        win.bind("<FocusOut>",self.cancel_press,add="+")
        win.bind("<Unmap>",self.cancel_press,add="+")
        win.bind("<Alt-F4>",lambda e: (actions["exit"](),"break")[1])
        self.draw()

    def configure(self,e):
        if e.widget is self.win and (e.type==tk.EventType.Map or self.size!=((e.width,e.height),ui.SCALE)):
            self.redraw()

    def leave(self,e):
        if (e.widget in (self.win,self.canvas) or getattr(e.widget,"dial",False)) and self.scene.pointer:
            self.redraw(paced=True)

    def press(self,e):
        self.track((e.x_root,e.y_root),True)
        self.win.focus_set()
        self.scene.down=self.scene.hover
        self.scene.strike(self.scene.mouse,.76)
        if self.scene.on_dial(*self.scene.mouse):
            self.turn=e.x_root,e.y_root
            self.scene.grip()
            self.actions["defer"](None)
            self.wheel=0
        elif self.scene.down is None:
            self.start_drag((e.x_root,e.y_root))
        self.redraw()

    def release(self,e=None):
        if e:
            self.track((e.x_root,e.y_root),True)
        key=self.scene.down
        pulled=self.scene.pull is not None
        gripped=self.scene.gripped
        self.scene.lift()
        self.finish_drag()
        self.turn=None
        if not pulled and e and key is not None and key==self.scene.hover:
            self.actions["pick"](key)
        if gripped:
            self.actions["defer"](0)
        self.redraw()

    def cancel_press(self,e):
        # Alt+Tab or minimize can take capture away before WM_LBUTTONUP.
        if e.widget is self.win and (self.scene.down is not None or self.turn is not None or self.drag):
            self.release()

    def roll(self,e):
        point=(e.x_root,e.y_root)
        if self.scene.on_dial(*self.logical(point)):
            if not self.win.tk.call("grab","current",self.win):
                if self.turn is None and not self.drag:
                    self.track(point,True)
                self.scroll(e.delta)
            return True
        return False

    def update(self,data,current,step=0,*,action=None):
        self.scene.select(data,current,step)
        if self.size and action is not None:
            (w,h),scale=self.size
            self.scene.action_target(w/scale,h/scale,action)
        if step and self.scene.dial[2]:
            self.scene.strike(self.scene.dial[:2],.66)
        self.redraw(paced=not step)

    def fire(self):
        scene=self.scene
        scene.fired=time.monotonic()
        w,h=self.win.winfo_width()/ui.SCALE,self.win.winfo_height()/ui.SCALE
        scene.strike(primary_key(w,h)[:2],.88)
        self.redraw()

    def arrive(self):
        self.scene.arrived=time.monotonic()
        self.redraw(paced=True)

    def schedule(self,delay):
        self.due=time.perf_counter()+delay/1000
        self.job=self.win.after(delay,self.draw)

    def redraw(self,*,paced=False):
        if self.dead:
            return
        # A high-rate mouse must not queue a full GPU readback per sample.
        # Keep the latest position, but let a press, release or detent preempt it.
        now=time.perf_counter()
        due=max(now,self.next_frame) if paced else now
        if self.submitted is not None:
            # A press or a detent can request a new frame while D3D is still
            # finishing one. Keep only the latest scene and the earliest due time.
            self.repaint_at=due if self.repaint_at is None else min(self.repaint_at,due)
            return
        if self.job:
            if self.due<=due+.0005:
                return
            self.win.after_cancel(self.job)
        self.schedule(round(1000*(due-now)))

    def precision(self,active):
        # Tk's millisecond timers otherwise round up to a Windows clock tick.
        # Scope higher resolution to visible hardware animation.
        if active and not self.precise:
            self.precise=winmm.timeBeginPeriod(1)==0
        elif self.precise and not active:
            winmm.timeEndPeriod(1)
            self.precise=False

    def draw(self):
        started=time.perf_counter()
        self.job = None
        if self.dead:
            return
        if self.submitted is not None:
            due=time.perf_counter()
            self.repaint_at=due if self.repaint_at is None else min(self.repaint_at,due)
            return
        if gui.IsIconic(self.owner) or not gui.IsWindowVisible(self.owner):
            self.precision(False)
            self.schedule(250)
            return
        size=self.win.winfo_width(),self.win.winfo_height()
        left,top,width,height=viewport(size)
        if min(width,height)<100:
            self.precision(False)
            return
        changed=self.size!=(size,ui.SCALE)
        if changed:
            frame=FrameBuffer(*size)
            if self.frame:
                self.frame.close()
            self.frame=frame
            self.buffer=frame.pixels
            self.size=size,ui.SCALE
        scene=self.scene
        # Sample at most once per rendered frame, even when the mouse is over
        # another app. The desktop may be inaccessible while Windows is locked.
        spot=W.POINT()
        follow=ui.MOTION and self.home.frost_on
        cursor=None
        if (scene.pointer or follow) and not self.drag and user.GetCursorPos(C.byref(spot)):
            cursor=spot.x,spot.y
        if scene.pointer and cursor:
            target=gui.WindowFromPoint(cursor)
            if target!=self.owner and not gui.IsChild(self.owner,target):
                scene.pointer=False
                scene.hover=None
                self.actions["hint"](None)
        previous=scene.hover
        signals,animating,action,contact=self.actions["signals"](time.monotonic())
        outside=self.logical(cursor) if follow and cursor and not scene.pointer else None
        args = scene.frame(size,ui.SCALE,ui.PAPER,ui.DARK,self.home.frost_on,ui.MOTION,signals,action,contact,
                           outside=outside)
        if previous!=scene.hover:
            self.actions["hint"](scene.hover)
            self.cursor()
        active=scene.animating or animating
        foreground=gui.GetForegroundWindow()==self.owner
        if not ui.MOTION:
            self.interval=None
        elif self.painter.software:
            # Keep the slow liquid surface alive without a pointer. WARP gets
            # a lower idle rate so the fallback stays responsive on CPU.
            self.interval=1/24 if active else 1/8 if foreground else 1/5
        else:
            # The flame must still move smoothly when another app owns focus.
            self.interval=1/60 if active else 1/40 if foreground else 1/30
        self.next_frame=started+(self.interval or 1/60)
        self.precision(ui.MOTION and not self.painter.software)
        self.submitted=size,args
        try:
            # Resize presents the new hit mask immediately. Animated frames
            # never wait on Map while Tk is handling input, including on WARP.
            if changed or not ui.MOTION:
                self.painter.render(size,*args,C.addressof(self.buffer))
            else:
                self.painter.submit(size,*args,flush=True)
                delay=8 if self.painter.software else 2 if active else 4
                self.readback_job=self.win.after(delay,self.poll_frame)
                return
        except OSError:
            self.recover_device()
        self.present_frame()

    def recover_device(self):
        if self.painter.software:
            raise
        # A hybrid laptop may lose its adapter on unplug or resume.
        self.painter.close()
        self.painter=Painter(software=True)
        size,args=self.submitted
        self.painter.render(size,*args,C.addressof(self.buffer))

    def poll_frame(self):
        self.readback_job=None
        if self.dead:
            return
        try:
            if not self.painter.readback(C.addressof(self.buffer),wait=False):
                self.readback_job=self.win.after(8 if self.painter.software else 2,self.poll_frame)
                return
        except OSError:
            self.recover_device()
        self.present_frame()

    def present_frame(self):
        self.submitted=None
        if gui.IsIconic(self.owner) or not gui.IsWindowVisible(self.owner):
            self.precision(False)
            self.repaint_at=None
            self.schedule(250)
            return
        if self.size==((self.win.winfo_width(),self.win.winfo_height()),ui.SCALE):
            self.frame.present(self.owner)
        if self.repaint_at is not None:
            due,self.repaint_at=self.repaint_at,None
            self.schedule(max(0,round(1000*(due-time.perf_counter()))))
        elif self.interval is not None:
            self.schedule(max(1,round(1000*(self.next_frame-time.perf_counter()))))

    def minimize(self):
        gui.PostMessage(self.owner,wc.WM_SYSCOMMAND,wc.SC_MINIMIZE,0)

    def start_drag(self,point):
        self.drag = point,gui.GetWindowRect(self.owner),self.resize
        self.drag_point=None

    def queue_drag(self,point):
        # Keep tremor during a click from moving the whole HWND. Once moving,
        # coalesce high-rate mouse packets, including expensive DIB resizes.
        if self.drag_point is None:
            x,y=self.drag[0]
            if max(abs(point[0]-x),abs(point[1]-y))<ui.px(3):
                return
        if point!=self.drag_point:
            self.drag_point=point
            if not self.drag_job:
                self.drag_job=self.win.after(14 if self.drag[2] else 8,self.apply_drag)

    def apply_drag(self):
        self.drag_job=None
        self.move(self.drag_point)

    def finish_drag(self,commit=False):
        if self.drag_job:
            self.win.after_cancel(self.drag_job)
            self.drag_job=None
            if commit:
                self.move(self.drag_point)
        self.drag=self.drag_point=None

    def move(self,point):
        (sx,sy),(x,y,r,b),resize = self.drag
        if resize:
            w,h=minimum()
            width=max(w,r-x+point[0]-sx)
            height=max(h,b-y+point[1]-sy)
            # Keep the wheel circular and the painted shoulders in proportion.
            height=max(height,round(width/1.93))
            width=max(width,round(height*1.60))
            self.win.geometry(f"{width}x{height}")
            return
        nx,ny = x+point[0]-sx,y+point[1]-sy
        monitor = win32api.GetMonitorInfo(win32api.MonitorFromPoint(point,2))["Work"]
        ny = max(monitor[1],min(ny,monitor[3]-ui.px(48)))
        self.win.geometry(f"+{nx}+{ny}")

    def client_press(self,e):
        if e.widget is self.canvas or getattr(e.widget,"dial",False):
            self.press(e)
            return
        self.scene.strike(self.logical((e.x_root,e.y_root)),.65)
        self.redraw()
        if (getattr(e.widget,"draggable",False) or isinstance(e.widget,(tk.Frame,tk.Label))) and e.widget["cursor"] not in ("hand2","xterm"):
            self.resize=False
            self.start_drag((e.x_root,e.y_root))
            self.actions["focus"]()

    def client_move(self,e):
        if self.turn is not None:
            scene=self.scene
            x,y=self.turn
            if scene.pull is None:
                if max(abs(x-e.x_root),abs(y-e.y_root))<ui.px(4):
                    return
                scene.down=None
                scene.pull=scene.displacement(time.monotonic()) if ui.MOTION else 0.
            stride=max(1,.285*scene.dial[2]*ui.SCALE)
            self.turn=e.x_root,e.y_root
            scene.mouse=self.logical(self.turn)
            scene.move_by((e.y_root-y)/stride)
            # Hysteresis around the half-step prevents jitter toggling two profiles.
            steps=-round(scene.pull) if abs(scene.pull)>.56 else 0
            if steps and len(scene.data)>1:
                before=scene.current
                self.actions["step"](steps)
                # A draft prompt may have taken focus and released the dial
                # inside step(). Never re-arm a drag that has already ended.
                if self.turn is not None and scene.current==before:
                    scene.pull=0.
            elif len(scene.data)<2:
                scene.pull=max(-.18,min(.18,scene.pull))
            self.redraw(paced=True)
        elif self.drag:
            self.queue_drag((e.x_root,e.y_root))

    def end_drag(self,e=None):
        if e and (self.scene.down is not None or self.turn is not None):
            self.release(e)
        self.finish_drag(commit=True)

    def track_client(self,e):
        if not self.drag and self.turn is None:
            self.dial_widget=e.widget if getattr(e.widget,"dial",False) else None
            self.track((e.x_root,e.y_root),e.widget is self.canvas or getattr(e.widget,"dial",False))

    def cursor(self):
        scene=self.scene
        hand="hand2" if scene.hover is not None else "sb_v_double_arrow" if scene.on_dial(*scene.mouse) else ""
        cursor="size_nw_se" if self.resize else hand or "fleur"
        if str(self.canvas["cursor"])!=cursor:
            self.canvas.configure(cursor=cursor)
        if self.dial_widget and str(self.dial_widget["cursor"])!=hand:
            self.dial_widget.configure(cursor=hand)

    def logical(self,point):
        x,y,r,b = gui.GetWindowRect(self.owner)
        return (point[0]-x)/ui.SCALE,(point[1]-y)/ui.SCALE

    def track(self,point,shell):
        scene = self.scene
        before = scene.hover
        x,y = scene.mouse = self.logical(point)
        scene.pointer = True
        scene.on_surface = shell
        w,h=self.win.winfo_width()/ui.SCALE,self.win.winfo_height()/ui.SCALE
        self.resize = shell and x>.895*w and .56*h<y<.74*h
        key = scene.hit(x,y) if shell else None
        if key!=scene.hover:
            scene.hover = key
            self.actions["hint"](key)
        if shell:
            self.cursor()
        if (ui.MOTION and self.home.frost_on) or before!=scene.hover:
            self.redraw(paced=True)

    def scroll(self,delta):
        if self.turn is not None or not delta:
            return
        now=time.monotonic()
        gap=round((now-self.last_scroll)*1000)
        self.last_scroll=now
        # Keep a short quiet window so a burst of wheel ticks reads only its
        # final profile. A single detent should still feel immediate while the
        # mechanical spring is visible, instead of waiting for the whole arc.
        delay=min(DIAL_READ_DELAY_MS,max(DIAL_MIN_READ_DELAY_MS,gap+18))
        if self.wheel*delta<0:
            self.wheel=0
        self.wheel += delta
        steps = int(self.wheel/120)
        if steps:
            self.wheel -= steps*120
            self.actions["step"](-steps,delay)
        elif len(self.scene.data)>1:
            self.actions["defer"](delay)
            if ui.MOTION:
                self.scene.nudge(delta)
                self.redraw(paced=True)

    def close(self):
        self.dead=True
        self.finish_drag()
        self.precision(False)
        if self.job:
            self.win.after_cancel(self.job)
        if self.readback_job:
            self.win.after_cancel(self.readback_job)
        self.painter.close()
        if self.frame:
            self.frame.close()
            self.frame=self.buffer=None

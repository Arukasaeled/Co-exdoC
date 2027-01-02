"""Mechanical dial, physical layout and time-dependent GPU parameters."""
from functools import lru_cache
from math import copysign, cos, exp, pi, sin
import os
from pathlib import Path
import time

from PIL import Image, ImageDraw, ImageFont


# The native screen fits inside the uninterrupted enamel of Nocturne.png.
# All positions outside this rectangle retain the painted cutout's alpha.
SCREEN = (.090, .204, .892, .715)
DEFAULT = (1450, 816)
MINIMUM = (1220, 714)
NEW, SEARCH, ACTION, OPTIONS = object(), object(), object(), object()
LABEL_SIZE = (576, 112)
SLOTS = 6
# Coalesce input bursts independently of the spring duration.
DIAL_READ_DELAY_MS = 84
DIAL_MIN_READ_DELAY_MS = 24


def viewport(size):
    width,height=size
    x,y,r,b=SCREEN
    # Tk's place rounds positive half-pixels up, unlike Python's round().
    left,top=int(x*width+.5),int(y*height+.5)
    return left,top,int(r*width+.5)-left,int(b*height+.5)-top


def dial_geometry(w,h):
    return .16*w,.50*h,min(.154*w,.502*h)


def primary_key(w,h):
    return .50*w,.863*h,min(.045*w,.079*h)


def rgb(hex_code):
    return tuple(v/255 for v in bytes.fromhex(hex_code.lstrip("#")))


def spring(seconds):
    """Unit step response of a slightly underdamped spring."""
    if seconds >= .208:
        return 1
    a = 25 * seconds
    return 1 - exp(-a)*(cos(a)+sin(a))


@lru_cache(maxsize=1)
def typeface():
    fonts = Path(os.environ["WINDIR"])/"Fonts"
    face = "msyh.ttc" if (fonts/"msyh.ttc").is_file() else "segoeui.ttf"
    return ImageFont.truetype(str(fonts/face), 52)


@lru_cache(maxsize=96)
def lettering(label):
    w,h=LABEL_SIZE
    tile=Image.new("L",(w,h))
    draw=ImageDraw.Draw(tile)
    font=typeface()
    label=" ".join(label.split())
    if font.getlength(label)>420:
        lo,hi=0,len(label)
        while lo<hi:
            mid=(lo+hi+1)//2
            if font.getlength(label[:mid]+"…")<=420:
                lo=mid
            else:
                hi=mid-1
        label=label[:lo]+"…"
    x,y,r,b=draw.textbbox((0,0),label,font=font)
    draw.text(((w-r-x)/2,(h-y-b)/2),label,font=font,fill=255)
    return tile.tobytes()


@lru_cache(maxsize=5)
def glyphs(labels):
    w,h=LABEL_SIZE
    return labels,b"".join(map(lettering,labels)).ljust(w*h*SLOTS,b"\0")


def detents(data, current):
    n = len(data)
    if not n:
        return []
    index = next((i for i,row in enumerate(data) if row[0].id==current),0)
    return [(j, data[(index+j)%n]) for j in range(-min(3,(n-1)//2), min(3,n//2)+1)]


class Scene:
    def __init__(self):
        self.data=[]
        self.current=self.hover=self.down=None
        self.released=None
        self.lifted=self.settling=-10.
        self.pull=None
        self.gripped=False
        self.ungripped=self.moved=-10.
        self.swipe=0.
        self.mouse=(0,0)
        self.aim=(0.,0.)
        self.lean=(0.,0.)
        self.intensity=self.offset=self.rotation=0.
        self.velocity=0.
        self.pointer=self.on_surface=False
        self.phase=self.fired=-10.
        self.arrived=self.touched=-10.
        self.touch_point=(0.,0.)
        self.touch_strength=0.
        self.start=self.last=time.monotonic()
        self.levels={}
        self.hits=[]
        self.dial=(0,0,0)
        self.animating=False

    def select(self,data,current,step=0):
        rebuild=not step and (current!=self.current or data is not self.data)
        if current!=self.current:
            now=time.monotonic()
            if self.pull is not None and step:
                # Moving the origin by one detent keeps the disk under the finger.
                self.pull+=step
            else:
                self.pull=None
                # Keep momentum on consecutive ticks. Reversing the encoder
                # immediately cancels travel in the old direction.
                travel=self.displacement(now)
                speed=self.speed(now)
                # The first frame can arrive before the clock advances. Give
                # the wheel a small mechanical kick even on that frame.
                offset=step+travel-copysign(.06,step) if step else 0
                self.settle(offset,-8*step+(.52*speed if step*speed<0 else 0))
            self.rotation=(self.rotation+step*pi/6)%(2*pi)
            self.phase=now if step else -10.
            self.current=current
        self.data=data
        # A click can arrive after an async refresh but before the next frame.
        # In particular NEW moves off the hub when the first profile loads.
        if rebuild and self.dial[2]:
            self.hits=[hit for hit in self.hits if hit[0] in (ACTION,OPTIONS,SEARCH)]
            self.hits.extend((key,x,y,half,self.dial[2]*.116)
                             for key,_,x,y,half,_,alpha,_ in self.slots(self.displacement(time.monotonic()))
                             if alpha>.35)

    def slots(self,shift):
        cx,cy,r=self.dial
        if r:
            cells=dict(detents(self.data,self.current))
            count=len(self.data)
            for j in range(-4,5):
                pos=j+shift
                if abs(pos)>=1.45 or not cells:
                    continue
                # With two profiles the spare label wraps behind the bezel.
                # Keep the seam away from +/-1 so spring overshoot never flips
                # a fully visible neighbour from below the hub to above it.
                if count==1 and j:
                    continue
                alpha=min(1,(1.45-abs(pos))/.45)
                if count==2:
                    alpha=min(1,(pos+.82)/.24,(1.18-pos)/.14)
                    if alpha<=0:
                        continue
                row=cells.get(j) or cells.get(j-count) or cells.get(j+count)
                if not row:
                    continue
                card,_,pid,stage=row
                kind=2 if stage=="待重启" else 1 if pid else 0
                focus=max(0,1-abs(pos))
                # The labels travel on the wheel's arc but remain upright.
                yield (card.id,card.name,cx+r*(.034-.055*pos*pos),
                      cy+r*.285*pos,r*(.55+.072*focus),kind,alpha,focus)
            yield (NEW,"新建实例",cx,cy+(r*.556 if cells else 0),r*.398,3,1,0)

    def displacement(self,now):
        if self.pull is not None:
            return self.pull
        elapsed=now-self.settling
        if elapsed>=.208:
            return 0.
        a=25*elapsed
        return self.offset*(1-spring(elapsed))+self.velocity*exp(-a)*sin(a)/25

    def speed(self,now):
        a=25*(now-self.settling)
        return exp(-a)*(self.velocity*(cos(a)-sin(a))-50*self.offset*sin(a)) if a<5.2 else 0.

    def settle(self,value,velocity=0.):
        self.pull=None
        self.offset=max(-2.4,min(2.4,value))
        self.velocity=max(-32.,min(32.,velocity))
        self.settling=time.monotonic() if value or velocity else -10.

    def nudge(self,delta):
        # Fractional wheel samples add travel to the moving disk. Replacing
        # its offset would snap a full detent to centre on the next sample.
        now=time.monotonic()
        speed=self.speed(now)
        self.settle(self.displacement(now)+delta/480,
                    (speed if delta*speed>0 else 0.)+delta/60)

    def grip(self):
        self.gripped=True
        self.moved=time.monotonic()
        self.swipe=0.

    def strike(self,point,strength=1.):
        self.touched=time.monotonic()
        self.touch_point=point
        self.touch_strength=strength

    def move_by(self,delta):
        now=time.monotonic()
        elapsed=max(1/240,now-self.moved)
        speed=max(-12.,min(12.,delta/elapsed))
        # Retain only recent motion in the same direction. A paused finger
        # should release without a kick, and a reversal should feel immediate.
        keep=exp(-elapsed*38) if speed*self.swipe>0 else 0.
        self.swipe=keep*self.swipe+(1-keep)*speed
        self.moved=now
        self.pull+=delta

    def lift(self):
        self.released,self.down=self.down,None
        self.lifted=time.monotonic()
        if self.gripped:
            self.gripped=False
            self.ungripped=self.lifted
        if self.pull is not None:
            speed=self.swipe*exp(-32*(self.lifted-self.moved)) if len(self.data)>1 else 0.
            self.settle(self.pull,speed)

    def on_dial(self,x,y):
        cx,cy,r=self.dial
        return (cx-x)**2+(cy-y)**2 < r*r

    def action_target(self,width,height,action):
        # The async editor can unlock between frames. Keep its central start
        # button in sync with the native controls even while a frame is pending.
        if self.hits and self.hits[0][0] is ACTION:
            if action==4:
                self.hits.pop(0)
        elif action!=4:
            x,y,r=primary_key(width,height)
            self.hits.insert(0,(ACTION,x,y,r,r))

    def hit(self,x,y):
        for key,cx,cy,rx,ry in self.hits:
            if abs(y-cy)<ry and abs(x-cx)<rx:
                if key not in (ACTION,OPTIONS,SEARCH) or (x-cx)**2+(y-cy)**2<rx*rx:
                    return key
        return None

    def frame(self,size,scale,paper,dark,texture,animate,signals,action,contact=(-1,-100,10,-100,-1,-1),
              *,outside=None):
        now=time.monotonic()
        dt=min(.12,now-self.last)
        self.last=now
        width,height=size[0]/scale,size[1]/scale
        age=now-self.phase if animate else 10
        fire=now-self.fired if animate else 10
        arrived=now-self.arrived if animate else 10
        touched=now-self.touched if animate else 10
        release=now-self.lifted if animate else 10
        off=now-self.ungripped if animate else 10
        grip=1. if self.gripped else 1-spring(off)
        self.animating=(fire<.46 or age<.59 or arrived<.38 or touched<1.15 or off<.21
                        or (self.released is not None and release<.21)
                        or (animate and self.pull is None and now-self.settling<.21))
        # A quick spot follows contact, and the whole lens leans more slowly.
        # Desktop positions only drive the lens. They never enter hit testing.
        if texture and animate:
            if self.pointer:
                if sum((a-b)**2 for a,b in zip(self.aim,self.mouse))>.42**2:
                    decay=exp(-dt*34)
                    self.aim=tuple(b+(a-b)*decay for a,b in zip(self.aim,self.mouse))
                    self.animating=True
                else:
                    self.aim=self.mouse
            point=self.mouse if self.pointer else outside
            target=(0.,0.)
            if point:
                target=tuple(max(-1.,min(1.,2*p/span-1.)) for p,span in zip(point,(width,height)))
            if max(abs(a-b) for a,b in zip(self.lean,target))>.002:
                decay=exp(-dt*11)
                self.lean=tuple(b+(a-b)*decay for a,b in zip(self.lean,target))
                self.animating|=self.pointer
            else:
                self.lean=target
        else:
            self.aim=self.mouse
            self.lean=(0.,0.)
        def damp(old,target):
            if not animate or abs(target-old)<.012:
                return float(target)
            self.animating=True
            return target+(old-target)*exp(-dt*26)
        self.intensity=damp(self.intensity,self.pointer and texture and animate)
        shift=self.displacement(now) if animate or self.pull is not None else 0.
        angle=self.rotation-shift*pi/6
        geometry,cells_feedback,labels=[],[],[]
        old,self.levels=self.levels,{}
        self.hits=[]
        def feedback(key):
            hover=old.get(key,(0,0))[0]
            # Even a click completed between two frames leaves a short return stroke.
            pressed=1. if key==self.down else 1-spring(release) if key==self.released else 0.
            pair=damp(hover,key==self.hover),pressed
            if key is not None:
                self.levels[key]=pair
            return pair
        kx,ky,kr=primary_key(width,height)
        self.action_target(width,height,action)
        # Auxiliary switch mode is -1 locked, 0 available or 1 latched.
        caps=[]
        for key,x,y,mode in ((OPTIONS,.387,.814,contact[4]),(SEARCH,.616,.803,contact[5])):
            geometry_key=x*width,y*height,.516*kr
            if mode>=0:
                self.hits.append((key,*geometry_key,geometry_key[2]))
            caps.extend((*geometry_key,mode))
        px,py,w,h=signals[:4]
        dx,dy,r=dial_geometry(w,h)
        cx,cy=px+dx,py+dy
        visible=signals[11] and not signals[10]
        self.dial=(cx,cy,r if visible else 0)
        for key,label,x,y,half,kind,alpha,focus in self.slots(shift):
            if key is not None and alpha>.35:
                self.hits.append((key,x,y,half,r*.116))
            geometry.extend((x,y,half,kind))
            cells_feedback.append((key,alpha,focus))
            labels.append(label)
        # The artwork can move underneath a stationary pointer. Resolve its
        # target from this frame before applying light to the individual keys.
        if self.pointer and self.on_surface and self.pull is None:
            self.hover=self.hit(*self.mouse)
        masks=[]
        for key,alpha,focus in cells_feedback:
            masks.extend((alpha,focus,*feedback(key)))
        values=[width,height,scale,(now-self.start) if animate else 0,
                *self.aim,self.intensity,angle,
                age,fire,*feedback(ACTION),*rgb(paper),float(dark),
                cx,cy,r if visible else 0,len(labels),
                kx,ky,kr,action,
                *geometry,*([0.]*(4*SLOTS-len(geometry))),
                *masks,*([0.]*(4*SLOTS-len(masks))),*signals,
                *([0.]*(12+64-len(signals))),*contact[:4],*caps,
                *feedback(OPTIONS),*feedback(SEARCH),*(contact[6:9] or (-1,10,0)),grip,
                *(contact[9:21] or (0.,)*12),
                shift,arrived,float(animate),float(texture),
                *self.touch_point,touched,self.touch_strength,*self.lean,*(contact[21:23] or (0.,height))]
        return values,glyphs(tuple(labels))

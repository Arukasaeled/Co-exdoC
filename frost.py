"""Procedural ice and window shade surfaces. No network or continuous render loop."""
from functools import lru_cache
from math import cos, sin, pi
from pathlib import Path
from random import Random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ASSETS = Path(__file__).parent / "assets"


@lru_cache(maxsize=1)
def crystals():
    # Branched ice needles grow inward from the edges of the pane.
    rng = Random(376)
    field = Image.new("L", (1200,720))
    pen = ImageDraw.Draw(field)
    def branch(x,y,angle,size,level):
        dx,dy = size*cos(angle), size*sin(angle)
        pen.line((x,y,x+dx,y+dy),rng.randint(95,235),1+int(size>95))
        for side in (-1,1):
            for n in range(1,10):
                t = (n+rng.random())*.095
                a = angle + side*rng.uniform(.46,.96)
                length = size*(1-t)*rng.uniform(.3,.63)
                xx,yy = x+dx*t,y+dy*t
                if level and length>6:
                    branch(xx,yy,a,length,level-1)
                else:
                    pen.line((xx,yy,xx+cos(a)*length,yy+sin(a)*length),rng.randint(45,210))
    for x,y,a in [(0,8,.38),(1160,0,2.45),(412,0,1.22),(20,710,-1.2),
                  (1160,720,-2.35),(780,720,-1.63),(1197,380,3),(8,290,0)]:
        for _ in range(6):
            branch(x,y,a+rng.uniform(-1.1,1.1),rng.uniform(72,202),2)
    for _ in range(4400):
        x,y=rng.randrange(1200),rng.randrange(720)
        if min(y,720-y,x,1200-x)<rng.randrange(170):
            pen.point((x,y),rng.randint(30,190))
    haze=field.filter(ImageFilter.GaussianBlur(3))
    return ImageChops.add(field,haze)


def gradient(colors,size):
    img=Image.new("RGB",(4,3))
    img.putdata([tuple(bytes.fromhex(c)) for c in colors.split()])
    return img.resize(size,Image.Resampling.BICUBIC)


@lru_cache(maxsize=2)
def scene(dark):
    # Two layers let the cursor remove the frost without obscuring type.
    w,h=1200,720
    colors=("223e67 385f8d 101d3d 263867 111e39 19496a 182752 0b1b35 264975 112444 142e4a 314071"
            if dark else "9bc9ff b5e5ff c3d3ff 8cbbff c9e9ff d6f6ff e4e4ff bedbfa 9bcaf9 c8e1ff aedcec adbff7")
    sky=gradient(colors,(w,h))
    rng=Random(72)
    vapor=Image.new('L',(w,h))
    pen=ImageDraw.Draw(vapor)
    for _ in range(80):
        x=rng.randrange(-130,1200)
        y=150+sin(x/150)*36+rng.randrange(-40,65)
        r=rng.randrange(15,90)
        pen.ellipse((x-r,y-r*.72,x+r,y+r*.72),rng.randrange(20,60) if dark else rng.randrange(70,218))
    sky.paste("#7cb4df" if dark else "#ffffff",(0,0,w,h),vapor.filter(ImageFilter.GaussianBlur(15)))
    if dark:
        pen=ImageDraw.Draw(sky)
        for _ in range(230):
            x,y=rng.randrange(w),rng.randrange(h)
            pen.point((x,y),"#a3d3ff")
    fog=Image.blend(sky,Image.new("RGB",(w,h),"#0c1529" if dark else "#f2f9ff"),.52 if dark else .49)
    fog.paste("#b9e1ff" if dark else "white",(0,0,w,h),crystals().point(lambda x:x*(.32 if dark else .76)))
    return sky,fog


def surfaces(width,height,scale,dark):
    result=[]
    for frozen,layer in enumerate(scene(dark)):
        base=layer.resize((width,height),Image.Resampling.BILINEAR)
        paint=ImageDraw.Draw(base,"RGBA")
        def rect(x,y,x2,y2,r,fill,border):
            paint.rounded_rectangle((int(x*scale),int(y*scale),int(x2*scale),int(y2*scale)),
                                    round(r*scale),fill,outline=border,width=max(1,int(scale)))
        right,bottom=width/scale-26,height/scale-52
        rect(26,164,right,bottom+3,19,(4,27,69,24),None)
        alpha=223 if frozen else 176
        rect(26,161,right,bottom,19,(18,33,55,alpha) if dark else (255,255,255,alpha),
             (187,221,255,52) if dark else (255,255,255,235))
        result.append(base)
    return result


@lru_cache(maxsize=5)
def aperture(radius):
    size=radius*2
    mask=Image.new("L",(size,size))
    draw=ImageDraw.Draw(mask)
    for i in range(50):
        x=i*radius/58
        draw.ellipse((x,x,size-x,size-x),round(255*min(1,(i/38)**1.55)))
    return mask


@lru_cache(maxsize=3)
def button_logo(size):
    with Image.open(ASSETS/"codex.ico") as src:
        return src.ico.getimage((128,128)).convert("RGBA").resize((size,size),Image.Resampling.LANCZOS)


@lru_cache(maxsize=90)
def porthole(scale,step):
    # The icon is a foreground control. Its silhouette stays fixed as the shade descends.
    p=step/32
    big=3
    w,h=56*big,74*big
    im=Image.new("RGBA",(w,h))
    draw=ImageDraw.Draw(im)
    def rim(box,c):
        draw.rounded_rectangle(tuple(v*big for v in box),radius=(box[2]-box[0])*big/2,fill=c)
    rim((1,2,55,74),"#7f96ba" if p<.5 else "#101c30")
    rim((1,0,55,72),"#f7fcff" if p<.5 else "#566981")
    rim((4,3,52,69),"#a0b4d0" if p<.5 else "#0a1122")
    rim((6,5,50,67),"#4e6687")
    inside=gradient("86c7ff 82c9ff 8dccff 97d4ff cbeaff e8f7ff e1f5ff bce4ff d9f4ff ffffff e4f6ff a7dbff",(w,h))
    pane=ImageDraw.Draw(inside)
    for x,y,r in [(4,53,12),(13,53,8),(22,58,11),(37,57,11),(48,50,13)]:
        pane.ellipse(((x-r)*big,(y-r)*big,(x+r)*big,(y+r)*big),"#faffff")
    y=round((16+50*p)*big)
    pane.rectangle((0,0,w,y),"#8a9bb4")
    pane.rectangle((0,0,w,y-5),"#bfcde1")
    pane.rounded_rectangle((20*big,y-16,36*big,y-10),3,fill="#5a6b84")
    mask=Image.new("L",(w,h))
    ImageDraw.Draw(mask).rounded_rectangle((7*big,6*big,49*big,66*big),21*big,fill=255)
    im.paste(inside,(0,0),mask)
    mark=button_logo(38*big)
    tone=Image.blend(mark,Image.new("RGBA",mark.size,"#080b12"),p)
    im.paste(tone,(9*big,20*big),mark.getchannel("A"))
    return im.resize((round(56*scale),round(74*scale)),Image.Resampling.LANCZOS)

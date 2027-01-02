"""Painted backplate and sliding theme key for the instance console."""
from functools import lru_cache
from math import cos, sin, pi
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

HEADER,ROWS,FOOT=64,96,52


@lru_cache(maxsize=1)
def pigment():
    # Use the fine paint ridges, leaving the large sweeping strokes to D3D.
    # Repeating an entire gilded curl on every key competes with the text.
    with Image.open(Path(__file__).resolve().parents[1]/"assets"/"Inlay.png") as art:
        grain=art.crop((288,285,1584,717)).convert("L")
    grain=grain.filter(ImageFilter.UnsharpMask(radius=2,percent=135,threshold=3))
    return ImageOps.colorize(grain,"#0e2141","#7691b4")


def enamel(kind,width,height,scale,dark,state):
    """Nine-slice glass for native fields and effort checkboxes."""
    field=kind=="Field"
    selected=state in ("selected","pressed","focus")
    down=state.startswith("pressed")
    s=3
    w,h=width*s,height*s
    top=(0 if field else 3 if down else 1)*s
    bottom=h-(0 if field else 2 if down else 4)*s
    radius=(8 if field else 9)*s
    if dark:
        colors=("#08152f","#152b50") if field else ("#304565","#13294b")
        if selected and not field:
            colors=("#302e3e","#403953") if down else ("#5c4b3d","#2c3251")
        rim="#ffcf7c" if selected else "#91b1d8" if state=="active" else "#5b789d"
        foot="#030c23"
    else:
        colors=("#efe9db","#fffcf6") if field else ("#fffdf3","#d5e0f1")
        if selected and not field:
            colors=("#dfb970","#edd2a4") if down else ("#ffedc1","#e6c795")
        rim="#905315" if selected else "#3c618b" if state=="active" else "#968668"
        foot="#7a8599"
    brush=pigment()
    grain=ImageOps.fit(brush,(w,h),method=Image.Resampling.BILINEAR,centering=(.56,.74))
    ramp=ImageOps.colorize(Image.linear_gradient("L").resize((1,h)),*colors).resize((w,h))
    tile=Image.blend(ramp,grain,(.1 if field else .22) if dark else (.032 if field else .058))
    stroke=ImageDraw.Draw(tile,"RGBA")
    if field:
        stroke.rounded_rectangle((s,s,w-s,h+3*s),radius,outline=(0,9,28,91),width=2*s)
    else:
        stroke.polygon([(0,0),(w*.62,0),(w*.37,h),(0,h)],fill=(255,246,205,8))
    mask=Image.new("L",(w,h))
    ImageDraw.Draw(mask).rounded_rectangle((0,top,w-1,bottom-1),radius,fill=255)
    stroke.rounded_rectangle((1,top+1,w-2,bottom-2),radius,outline=rim,width=4 if selected else 3)
    gold=(255,224,152,170) if selected else (222,235,255,86)
    y=bottom-2*s if field or down else top+2*s
    stroke.line((radius,y,w-radius,y),fill=gold,width=2)
    result=Image.new("RGBA",(w,h))
    if not field:
        ImageDraw.Draw(result).rounded_rectangle((0,3*s,w-1,h-s),radius,fill=foot)
    result.paste(tile,mask=mask)
    result=result.resize((round(width*scale),round(height*scale)),Image.Resampling.LANCZOS)
    if not dark:
        # Only exact key-colour pixels disappear in a layered child. Blend the
        # antialiasing against daylight glass to avoid a dark fringe at every lip.
        mask=result.getchannel("A")
        backing=Image.new("RGB",result.size,"#d6e2ef")
        backing.paste(result,mask=mask)
        backing.putalpha(mask.point(lambda a:255 if a>32 else 0))
        return backing
    return result


@lru_cache(maxsize=1)
def inlay(size):
    # The paint worker prepares both themes in succession at the same size.
    with Image.open(Path(__file__).resolve().parents[1]/"assets"/"Inlay.png") as art:
        return ImageOps.fit(art,size,method=Image.Resampling.BILINEAR)


def surfaces(width,height,scale,dark):
    art=inlay((width,height))
    ground=Image.new("RGB",art.size,"#061633" if dark else "#fff8e7")
    gold="#dfb472" if dark else "#8b6135"
    edge="#546687" if dark else "#aa997b"
    recess="#040e23" if dark else "#fdf7e9"
    seam="#345477" if dark else "#b5aea0"
    w,h=width/scale,height/scale
    end=h-FOOT
    def pts(*values):
        return tuple(round(v*scale) for v in values)
    stroke=max(1,round(scale))
    result=[]
    for weight in ((.79,.43) if dark else (.32,.16)):
        base=Image.blend(ground,art,weight)
        pen=ImageDraw.Draw(base,"RGBA")
        # One continuous sheet of sky. Keep the artwork faint under small type.
        pen.rectangle(pts(17,HEADER,w-17,end),fill=(7,21,47,177) if dark else (255,251,239,185))
        pen.rectangle(pts(17,HEADER,w-17,ROWS),fill=(51,77,116,90) if dark else (196,164,103,47))
        pen.line(pts(17,end,17,HEADER+9,26,HEADER,w-26,HEADER,w-17,HEADER+9,w-17,end),
                 fill=edge,width=stroke)
        pen.line(pts(17,end,w-17,end),fill=seam,width=stroke)
        pen.line(pts(30,ROWS,w-30,ROWS),fill=seam,width=stroke)
        # A shared copper trace meets the socket on each row.
        pen.line(pts(46,HEADER,39,HEADER,30,HEADER+9,30,end-6,36,end,59,end),
                 fill=gold,width=stroke)
        for x,y in ((46,HEADER),(59,end),(w-30,ROWS)):
            pen.ellipse(pts(x-2.5,y-2.5,x+2.5,y+2.5),fill=recess,outline=gold,width=stroke)
        for i in range(6):
            x=w-45-i*6
            pen.line(pts(x,HEADER+13,x-4,HEADER+20),fill=edge,width=stroke)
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


@lru_cache(maxsize=90)
def porthole(scale,step):
    """A thumb-sized brass sun/moon slider. The handle follows the pointer."""
    p=step/32
    s=4
    im=Image.new("RGBA",(56*s,74*s))
    pen=ImageDraw.Draw(im)
    def box(*values):
        return tuple(round(v*s) for v in values)
    pen.rounded_rectangle(box(10,3,46,71),18*s,fill="#081936",outline="#b9935c",width=s)
    y=21+32*p
    pen.ellipse(box(13,y-15,43,y+15),fill="#304675" if p>.5 else "#fae2ae",outline="#ecc67c",width=s)
    if p>.5:
        pen.ellipse(box(20,y-8,36,y+8),fill="#ffdda2")
        pen.ellipse(box(25,y-11,39,y+3),fill="#304675")
    else:
        pen.ellipse(box(23,y-5,33,y+5),fill="#a26424")
        for j in range(8):
            x,z=cos(pi*j/4),sin(pi*j/4)
            pen.line(box(28+7*x,y+7*z,28+10*x,y+10*z),fill="#a26424",width=s)
    return im.resize((round(43*scale),round(57*scale)),Image.Resampling.LANCZOS)

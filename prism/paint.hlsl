// Co-exdoC • Nocturne. Logical coordinates are shared with the native controls.
cbuffer Frame : register(b0) {
    float4 size;       // logical window width, height, pixels per unit, elapsed
    float4 light;      // pointer xy, light strength, wheel angle
    float4 motion;     // seconds since switch and launch, key hover and pressure
    float4 paper;      // theme RGB, night
    float4 dial;       // center, radius, number of visible detents
    float4 keycap;     // center, radius, command
    float4 slots[6];   // absolute center, half width, state
    float4 masks[6];   // coverage, selection, hover, pressure
    float4 layout;     // actual Tk board origin and extent
    float4 nodes;      // first input center, pitch, runtime, number of pins
    float4 sensor;     // request age, response age, drawer, board visible
    float4 pins[16];   // two pairs of visible row centers and states per vector
    float4 contact;    // focused input, pressed pin y, seconds from press, hover y
    float4 optionsKey; // center, radius, latch state (-1 is locked)
    float4 folderKey;
    float4 switches;   // two pairs of key hover and pressure
    float4 panel;      // latched branch, age, editor changing, dial pressure
    float4 chipBed;    // actual left, right, row pitch, star column width
    float4 chipState;  // current row y, pressure, local press x, keyboard focus
    float4 rail;       // hover, last switch, pressure, moving contact position
    float4 flow;       // wheel displacement, age of the loaded profile, motion, lighting
    float4 impact;     // point of contact, age, force
    float4 attitude;   // filtered lens tilt, top and bottom of the model viewport
};
Texture2D<float> lettering : register(t0);
Texture2D<float4> chassis : register(t1);
Texture2D<float4> rotor : register(t2);
Texture2D<float4> gate : register(t3);
Texture2D<float4> inlay : register(t4);
Texture2D<float4> buttonPaint : register(t5);
Texture2D<float4> currents : register(t6);
Texture2D<float4> pencilPigment : register(t7);
Texture2D<float> contour : register(t8);
SamplerState brush : register(s0);

float4 vs(uint id:SV_VertexID):SV_Position {
    return float4(id==2?3:-1,id==1?3:-1,0,1);
}

static const float3 ink=float3(.016,.041,.112);
static const float3 blue=float3(.075,.15,.307);
static const float3 ivory=float3(1,.955,.826);
static const float3 gold=float3(1,.765,.394);
static const float3 bronze=float3(.59,.344,.102);
static const float3 aqua=float3(.50,.84,.79);

float lineDistance(float2 p,float2 a,float2 b) {
    float2 d=b-a;
    return length(p-a-d*saturate(dot(p-a,d)/max(.001,dot(d,d))));
}
float roundBox(float2 p,float2 b,float r) {
    float2 d=abs(p)-b+r;
    return length(max(d,0))+min(max(d.x,d.y),0)-r;
}
float cover(float d) {
    return 1-smoothstep(-.76,.76,d*size.z);
}
float stroke(float d,float width) {
    return cover(abs(d)-width);
}
float gleam(float d,float width) {
    float x=d/width;
    return exp(-x*x);
}
float3 brass(float value) {
    float l=saturate(value);
    return lerp(lerp(float3(.35,.176,.068),gold,saturate(l*1.45)),ivory,smoothstep(.65,1,l));
}
float2 tilt() {
    float2 rest=float2(sin(size.w*.93),cos(size.w*1.17))*.19;
    return attitude.xy+rest*flow.z;
}
float pointerLight(float2 p) {
    float2 delta=(p-light.xy)/144;
    return light.z*exp(-dot(delta,delta));
}

// Shared motion in logical pixels. The painted hull, deep pigment and inner
// lens refract the same wave at different depths. Only the art moves.
struct Drift {
    float2 paint;
    float2 undertow;
    float crest;
    float pulse;
};

Drift currentField(float2 uv,float2 p) {
    float t=size.w;
    float2 k=uv*float2(10.6,7.4);
    float2 swell=float2(sin(k.y+t*1.57+1.17*sin(k.x*.69-t*.72)),
                        cos(k.x*.73-t*1.41+.92*sin(k.y*.88+t*1.13)));
    float2 q=k+swell*.61;
    float2 curl=float2(sin(q.y*1.83-q.x*.62-t*2.24),
                       cos(q.x*1.45+q.y*.83+t*2.01));
    // The slow eddy is visible even if there has never been a pointer event.
    float2 hub=(uv-float2(.20,.43))*float2(1.76,1);
    float r=length(hub);
    float2 radial=hub/max(.05,r);
    float wave=r*39-t*4.3+curl.x*.7;
    float tide=sin(wave)*gleam(r-.22,.34);
    float2 eddy=(radial*tide+float2(-radial.y,radial.x)*cos(r*14-t*1.94)*gleam(r,.40));
    Drift field;
    float2 lean=tilt();
    float2 center=uv-.5;
    // Perspective grows away from the optical centre. The cutout and all
    // of the sockets keep the same desktop coordinates.
    float perspective=dot(center,lean*float2(.083,.064));
    field.paint=swell*float2(25,17)+curl*float2(8,6)+eddy*11;
    field.paint+=lean*float2(19,14)-center*size.xy*perspective;
    field.undertow=float2(-swell.y,swell.x)*float2(34,23)+curl*13+eddy*16;
    field.crest=saturate(.5+.5*sin(q.x*1.72+q.y*1.26+curl.x*.81-t*2.79));
    field.pulse=0;
    [branch] if(impact.w>.025 && impact.z<1.15){
        float2 delta=p-impact.xy;
        float radius=length(delta);
        float front=radius-690*impact.z;
        float envelope=impact.w*(1-smoothstep(.15,1.15,impact.z));
        float2 ray=delta/max(7,radius);
        float echo=gleam(front+45,76)*cos(front*.097);
        field.pulse=(gleam(front,19)+.46*gleam(front+63,15))*envelope;
        field.paint+=ray*(echo*14*envelope+field.pulse*10);
        field.undertow-=ray*(echo*18*envelope);
    }
    return field;
}

float3 pencil(float2 p,float2 drift) {
    float2 uv=(p/size.xy)*float2(.91,.88)+float2(.045,.06);
    return pencilPigment.SampleLevel(brush,uv+drift,0).rgb;
}

float3 ground(float2 p,float2 drift) {
    float2 uv=(p/size.xy)*float2(.92,.90)+float2(.04,.05);
    float3 canvas=inlay.SampleLevel(brush,uv+drift/size.xy,0).rgb;
    float tooth=1-smoothstep(.16,.55,dot(canvas,float3(.25,.63,.12)));
    return lerp(canvas,pencil(p,drift/size.xy*.45),.12+tooth*.45);
}

struct Foil {
    float2 bend;
    float3 light;
    float body;
};

// Contour stores the distance from the original alpha cut, including its
// inner gaps. Four taps give a continuous inward normal even on an oblique lip.
Foil flameRim(float2 uv,Drift field) {
    Foil rim=(Foil)0;
    float depth=max(0,contour.SampleLevel(brush,uv,0)*127.5-12);
    [branch] if(depth<102){
        float2 stepUV=4./float2(1672,941);
        float2 grad=float2(
            contour.SampleLevel(brush,uv+float2(stepUV.x,0),0)-
            contour.SampleLevel(brush,uv-float2(stepUV.x,0),0),
            contour.SampleLevel(brush,uv+float2(0,stepUV.y),0)-
            contour.SampleLevel(brush,uv-float2(0,stepUV.y),0));
        float2 normal=grad/max(.027,length(grad));
        float2 tangent=float2(-normal.y,normal.x);
        float t=size.w;
        // Integer angular harmonics meet across the polar seam. The streaks
        // curl as they climb inward, then narrow and break into finer tips.
        float2 center=uv-.5;
        float a=atan2(center.y*.82,center.x);
        float bend=sin(a*8-t*1.86+depth*.045)+.56*sin(a*15+t*1.63-depth*.071);
        float path=21*a-t*4.86+1.68*bend+.039*depth+.63*field.crest;
        float core=.5+.5*cos(path);
        float lick=.5+.5*sin(a*47-t*8.7+2.4*bend+depth*.066);
        float flame=saturate(.76*core+.32*lick);
        float width=14+flame*flame*59+10*field.pulse;
        float edge=1-smoothstep(0,10,depth);
        float haze=1-smoothstep(0,99,depth);
        float plume=1-smoothstep(.33*width,width+12,depth);
        float filament=gleam(depth-width*.68,2.3+.06*width);
        float strand=gleam(sin(.271*depth+1.72*bend+sin(path)-t*2.05),.29);
        float spark=pow(saturate(.5+.5*cos(a*6-t*3.92+.61*bend)),6);
        float heat=saturate(.28+.54*flame+.28*spark+.25*field.pulse);
        float3 cobalt=float3(.028,.19,.65);
        float3 aquaBlue=float3(.19,.78,.98);
        float3 tint=lerp(cobalt,aquaBlue,heat);
        rim.body=haze*.09+plume*(.16+.33*flame)+edge*.31;
        rim.light=tint*(.10*haze+plume*(.18+.24*flame)+.29*filament*flame);
        rim.light+=float3(.46,.86,1)*(edge*(.30+.51*spark)+plume*strand*(.13+.22*lick)
                                      +spark*(.20*filament+.18*plume));
        // Leave room for the raised brushwork under the luminous band.
        rim.bend=normal*((flame-.42)*29*plume+sin(path)*7*haze)
                +tangent*((19*sin(path)+8*bend)*haze);
        float2 pull=field.paint+rim.bend;
        rim.bend+=normal*max(0,2-depth*.73-dot(pull,normal))*haze;
    }
    return rim;
}

struct Glass {
    float3 pigment;
    float3 light;
    float strength;
};

// One continuous pigment layer lies under the controls. The wind bends the
// sample slowly. The faster light travels across the raised brush ridges.
Glass currentGlass(float2 p,Drift field) {
    Glass layer;
    float2 uv=(p-layout.xy)/layout.zw;
    float t=size.w;
    float age=motion.x;
    float enter=flow.y;
    float tide=uv.x*9.4+uv.y*3.1-t*2.05;
    float crosswind=uv.x*4.9-uv.y*7.2+t*1.58;
    float2 wind=float2(sin(crosswind),cos(tide));
    float shock=field.pulse;
    float start=gleam((keycap.y-p.y)-motion.y*960,35)*saturate(1-motion.y*2.2);
    float switchWave=gleam(uv.x-(.13+age*2.35),.094)*saturate(1-age*1.7);
    float reconnect=gleam(uv.x-(.50+enter*1.68),.13)*saturate(1-enter*2.62);
    float scan=sensor.x>=0 ? gleam(uv.y-frac(sensor.x*.72),.14)*smoothstep(.38,.84,uv.x) : 0;
    float live=nodes.z>0 ? .63+.37*cos(t*.88+uv.x*3-uv.y*2) : 0;
    float2 samplePoint=uv*float2(.89,.80)+float2(.055,.10);
    samplePoint+=wind*float2(.020,.039)+field.undertow*float2(.00031,.00061);
    samplePoint+=float2(-.012*flow.x,.028*flow.x)*gleam(uv.x-.17,.36);
    samplePoint+=field.paint*float2(.00049,.00101)-tilt()*float2(.022,.032);
    layer.pigment=currents.SampleLevel(brush,samplePoint,0).rgb;
    float tooth=1-smoothstep(.15,.46,dot(layer.pigment,float3(.21,.72,.07)));
    layer.pigment=lerp(layer.pigment,pencil(p,field.paint/size.xy*.41),.09+tooth*.33);

    float luminance=dot(layer.pigment,float3(.21,.72,.07));
    float ridge=smoothstep(.135,.56,luminance);
    float3 tone=lerp(float3(.205,.57,.945),float3(.47,.81,1),ridge);
    float crest=gleam(sin(tide+1.15*sin(crosswind*.68)),.31);
    float breeze=.45+.55*cos(crosswind+.7*sin(tide));
    float burn=smoothstep(.035,.33,layer.pigment.r-layer.pigment.b*.46);
    float ambient=ridge*(.086+.22*crest*breeze)+.03*crest+.038*field.crest;
    float3 state=nodes.z==2?gold:aqua;
    layer.strength=saturate(switchWave*.59+reconnect*.62+start*.89+shock*.7);
    layer.light=tone*(ambient + switchWave*(.035+.27*ridge));
    layer.light+=state*(.032+.22*ridge)*(live*.43+scan*.96);
    layer.light+=aqua*(.027+.31*ridge)*reconnect;
    layer.light+=gold*(.029+.42*ridge+.13*burn)*(shock*.9+start*.8);
    return layer;
}

float3 paintedGlass(Glass layer,float nightDepth) {
    float luminance=dot(layer.pigment,float3(.25,.61,.14));
    float3 midnight=ink*.75 + layer.pigment*nightDepth + layer.light;
    float3 porcelain=float3(.824,.874,.957)+.14*luminance;
    porcelain-=float3(.084,.061,.036)*(1-smoothstep(.1,.54,luminance));
    porcelain=lerp(porcelain,float3(.965,.929,.833),smoothstep(.07,.34,layer.pigment.r-layer.pigment.b*.38)*.56);
    porcelain+=layer.light*.39;
    return lerp(porcelain,midnight,paper.a);
}

// The painted ridges hold their geometry. A low, moving wash of light travels
// along their tangent. The matte pigment and the gold leaf respond differently.
float3 oil(float2 uv,float3 original,float2 p) {
    float shine=pointerLight(p);
    float t=size.w*1.65;
    float lum=dot(original,float3(.32,.55,.13));
    float pigment=smoothstep(.12,.42,lum);
    float leaf=smoothstep(.05,.39,original.r-original.b);
    float2 slope=float2(ddx(lum),ddy(lum))*size.z;
    float3 normal=normalize(float3(-slope*2.6,1));
    float flow=uv.x*17+sin(uv.y*12+uv.x*5)*1.65-t;
    float wash=.5+.5*cos(flow+.34*sin(flow*2.4+uv.y*23));
    float ribbon=gleam(sin(flow*.7+uv.y*9+.4*t),.42)*pigment;
    float3 sun=normalize(float3(-.48+tilt().x*.35,-.6+tilt().y*.32,1));
    float diffuse=dot(normal,sun);
    float spec=pow(saturate(dot(normal,normalize(sun+float3(0,0,1)))),32);
    float3 color=original*(.965+pigment*(.1*(wash-.5)+.17*(diffuse-.72)));
    color+=pigment*(.025*wash+.055*shine)*float3(.75,.88,1);
    color+=ribbon*lerp(float3(.001,.035,.068),float3(.056,.035,.008),leaf);
    color+=leaf*spec*(.04+.14*shine)*ivory;
    return color+(1-pigment)*float3(.022,.024,.038)*(.74+shine+(1-paper.a)*1.15);
}

// Move the original painted marks, then light the ridges in their new
// positions. A second, counter-flowing layer shows through the dark washes.
float3 outerFlow(float4 shell,float2 uv,float2 p,Drift field) {
    Foil rim=flameRim(uv,field);
    float2 drift=field.paint+rim.bend;
    float4 sampleHull=chassis.SampleLevel(brush,uv+drift/size.xy,0);
    float3 artwork=lerp(shell.rgb,sampleHull.rgb,.92*smoothstep(.28,.93,sampleHull.a));
    float shade=1-smoothstep(.10,.36,dot(artwork,float3(.28,.57,.15)));
    float2 underUV=uv*float2(.87,.84)+float2(.063,.08)+field.undertow/size.xy;
    float3 under=currents.SampleLevel(brush,underUV,0).rgb;
    float3 canvas=ground(p,field.paint*.61+field.undertow*.51);
    float3 background=lerp(canvas,under,.17+.38*field.crest);
    float3 paint=lerp(artwork,background,shade*(.43+.15*(1-paper.a)));
    float3 painted=oil(uv+drift/size.xy,paint,p);
    float ridge=smoothstep(.07,.55,dot(under,float3(.21,.64,.15)));
    float beam=field.crest*field.crest;
    painted+=float3(.046,.18,.38)*(ridge*.52+beam*.32)*(.45+.55*shade);
    painted+=float3(.31,.70,.94)*field.pulse*(.18+.43*ridge);
    // Tint the oil without bleaching gold highlights or the pencil grain.
    painted*=1-rim.body*float3(.64,.45,.21);
    return painted+rim.light*(1-saturate(painted)*.74);
}

float3 compass(float3 base,float2 p,float r) {
    // Four folds of a hand-cut north star. A single tip marks the selected row.
    float2 z=p/r;
    float d=abs(z.x)+abs(z.y)+2.7*min(abs(z.x),abs(z.y))-1;
    float fold=(abs(z.y)>abs(z.x)) ? z.x : -z.y;
    base=lerp(base,ink,.42*cover(d*r-1));
    float shine=.55+.29*sign(fold)+.16*(1-z.y);
    return lerp(base,brass(shine),cover(d*r));
}

float3 label(float3 base,float2 p,int i) {
    float4 slot=slots[i], state=masks[i];
    bool add=slot.w==3;
    float2 q=p-slot.xy;
    float r=dial.z;
    float pressure=state.w;
    q.y-=2.6*pressure;
    float halfH=min(21.5,r*.114)*(add?.82:1);
    float focus=state.y;
    float d=roundBox(q,float2(slot.z,halfH)*(1-.03*pressure),halfH*.9);
    if(d>17)return base;
    float3 body=lerp(base,ink,.58+.14*state.z);
    float top=saturate(.5-q.y/(halfH*2));
    float side=q.x/slot.z;
    float beam=gleam(side-.95,.25);
    float3 face=lerp(float3(.08,.15,.32),float3(.23,.35,.56),top);
    face=lerp(face,base,.31)+gleam(q.y+halfH*.73,3.6)*.095;
    face=lerp(face,brass(.82+.14*top),beam*.65);
    float3 rim=lerp(float3(.29,.40,.58),brass(.43+.45*top+.4*beam),focus);
    body=lerp(body,face,focus)+state.z*.065-pressure*.1;
    float power=focus*(.6+.35*beam+.3*state.z+.42*pressure);
    float3 result=base+gold*gleam(d,9)*power*.51;
    result=lerp(result,ink,.64*cover(d-2+pressure*2+q.y*.09));
    result=lerp(result,body,cover(d));
    result=lerp(result,rim,stroke(d+.75,.56+focus*.34)*(.48+.52*focus));
    result+=gold*power*(.21*gleam(d+2,3.6)+.48*beam*gleam(q.y,3));
    if(add){
        float2 s=q+float2(slot.z*.64,0);
        float crossbar=min(roundBox(s,float2(5.5,.8),.7),roundBox(s,float2(.8,5.5),.7));
        result=lerp(result,gold,cover(crossbar));
    }else{
        float2 pin=q+float2(slot.z-17,0);
        float dist=length(pin);
        float3 led=slot.w==1?aqua:slot.w==2?gold:float3(.665,.738,.86);
        result+=led*gleam(dist,8)*.29*(slot.w>0);
        result=lerp(result,led,slot.w==0?stroke(dist-3.6,.8):cover(dist-4));
        if(slot.w==2)result=lerp(result,ink,cover(dist-1.75));
        if(focus>0)
            result=lerp(result,ivory,focus*cover(abs(q.y)*.7+abs(q.x-slot.z+9)-3));
    }
    float span=min(add?154:184,r*(add?.87:.98));
    float2 uv=(q-float2(add?5:2,0))/float2(span,span*112/576)+.5;
    if(all(uv>0)&&all(uv<1)){
        float text=lettering.SampleLevel(brush,float2(uv.x,(uv.y+i)/6),0);
        result=lerp(result,lerp(float3(.80,.865,.985),ivory,focus),text);
    }
    return lerp(base,result,state.x);
}

float3 wheel(float3 base,float2 p,Drift field) {
    if(dial.z<=0)return base;
    float2 q=p-dial.xy;
    float grip=panel.w;
    float r=dial.z*(1-.008*grip);
    float d=length(q)-r;
    if(d>22)return base;
    float2 off=tilt();
    float shadow=length(q-float2(1,7-4*grip)+off*3)-r;
    base=lerp(base,ink,.57*(1-smoothstep(-4,15,shadow)));
    float s,c;
    sincos(light.w,s,c);
    float2 lens=q/r;
    float2 local=q+(off*7+field.paint*.23)*saturate(1.0-dot(lens,lens));
    float2 v=float2(c*local.x-s*local.y,s*local.x+c*local.y)/r;
    float radius=length(v);
    float4 disk=rotor.SampleLevel(brush,float2(.495,.497)+v*(.45+.031*radius),0);
    float rim=smoothstep(.803,.866,radius);
    float2 glass=q/r;
    float3 sky=ground(p+(off*7+glass*16)*(1-radius*radius),field.undertow*.58);
    float3 paint=lerp(disk.rgb,sky,.39*(1-rim));
    paint*=1-.30*gleam(radius-.752,.107);
    float arc=gleam(glass.x+.5*glass.y+.48-off.x*.19,.17);
    paint+=float3(.07,.13,.185)*(1-rim)*arc*(.5+.55*pointerLight(p));
    float angle=atan2(q.y,q.x);
    float reflection=gleam(sin(angle+.68-off.x*.18),.24);
    // Light catches the cut edge closest to the thumb. The ring compresses
    // inside its fixed seat without moving the text or changing desktop alpha.
    float2 thumb=(light.xy-dial.xy)/r;
    float facing=saturate(dot(glass,thumb)/max(.27,length(thumb)));
    float hold=grip*(.23+.77*pow(facing,5));
    paint=paint*(1-.08*grip)+gold*hold*(.65*gleam(radius-.852,.032)+.32*rim);
    base=lerp(base,ink,.63*saturate(grip)*stroke(d-1,1.5));
    float chase=gleam(sin(angle-size.w*1.08),.28);
    paint+=rim*(.095*reflection+.12*pointerLight(p)+.15*chase)*ivory;
    paint+=float3(.12,.43,.69)*(.32*field.pulse+.17*chase*gleam(radius-.865,.044));
    paint+=float3(.025,.05,.10)*(1-rim)*saturate(1-.75*length(v));
    float index=gleam(q.y,6)*smoothstep(.52,.87,glass.x);
    float energize=gleam(motion.x-.105,.082);
    float tick=abs(frac((angle+light.w)*7.639437+.5)-.5);
    paint=lerp(paint,brass(.61+reflection*.27),
               (1-smoothstep(.006,.053,tick))*gleam(radius-.837,.023)*.86);
    paint+=gold*(index*(.51+energize)+.19*gleam(radius-.86,.045)*energize);
    base=lerp(base,paint,smoothstep(.05,.9,disk.a)*cover(d-.45));
    float2 star=q+float2(.919*r,0);
    base=compass(base,star,r*.119);
    [loop]for(int i=0;i<(int)dial.w;i++)base=label(base,p,i);
    return base;
}

float3 pushButton(float3 base,float2 p,float4 key,float2 touch,int kind) {
    float2 q=p-key.xy;
    float r=key.z;
    float d=length(q);
    if(d>r+19)return base;
    bool locked=kind==0?key.w==4:key.w<0;
    float latch=kind>0 && key.w>0;
    float recoil=kind==0?.69*sin(31*motion.y)*exp(-11*motion.y):0;
    float press=touch.y+recoil+.26*latch;
    float angle=atan2(q.y,q.x);
    float lightAngle=angle+.87-.24*tilt().x;
    float power=touch.x*.51+touch.y*.8+latch*.47+(kind==0?gleam(motion.y-.09,.123):0);
    float3 pigment=buttonPaint.SampleLevel(brush,.5+.495*q/r,0).rgb;
    float spec=gleam(sin(lightAngle-.11*tilt().y),.24);
    float3 metal=pigment*(.95+.22*spec)+ivory*(.13+.24*power)*spec;
    float3 lightColor=latch>0?aqua:gold;
    base=lerp(base,ink,.7*(1-smoothstep(r-2,r+10,length(q-float2(0,5)))));
    base+=lightColor*.38*gleam(d-r,10)*power;
    base=lerp(base,metal*(locked?.65:1),cover(d-r));
    base=lerp(base,ink,cover(d-r*.775));
    // The fixed brass collar remains concentric as the enamel cap sinks.
    float2 a=(q+float2(0,(.029-.088*press)*r)-tilt()*r*.035)/(r*(1-.039*press));
    float dist=length(a)*r;
    float3 face=buttonPaint.SampleLevel(brush,.5+.492*a,0).rgb;
    float reflection=gleam(a.x+.63*a.y+.38-.13*tilt().x,.14);
    face+=float3(.048,.079,.135)*reflection*(.5+touch.x)+touch.x*.06;
    face=face*(1-.21*press)+lightColor*.24*power*gleam(dist-r*.64,5);
    base=lerp(base,face,cover(dist-r*.749));
    base=lerp(base,lightColor,(.44+power*.29)*stroke(dist-r*.71,.55));
    float shape;
    if(kind==1){
        float2 b=a*float2(1,1.04);
        float rails=max(abs(b.x)-.42,abs(abs(b.y)-.207)-.04);
        float2 center=float2(b.x-.155*sign(b.y),abs(b.y)-.207);
        float knob=length(center);
        shape=min(max(rails,.114-knob),abs(knob-.114)-.042);
    }else if(kind==2){
        float body=roundBox(a-float2(0,.062),float2(.411,.259),.072);
        float tab=roundBox(a+float2(.244,.207),float2(.167,.119),.064);
        shape=abs(min(body,tab))-.041;
    }else if(keycap.w==0){
        shape=max(-a.x-.19,(abs(a.y)+.61*a.x-.239)*.855);
    }else if(keycap.w==1){
        a.y=-a.y;
        shape=min(lineDistance(a,-.12,.28),min(lineDistance(a,float2(.006,.28),.28),
                    lineDistance(a,float2(.28,.006),.28)))-.034;
        float outline=abs(roundBox(a+.04,.253,.075))-.033;
        shape=min(shape,max(outline,min(a.x,a.y)+.06));
    }else if(keycap.w==2){
        shape=min(lineDistance(a,float2(-.3,.012),float2(-.076,.222)),
                  lineDistance(a,float2(-.076,.222),float2(.325,-.218)))-.061;
    }else if(keycap.w==3){
        shape=min(abs(a.y)+max(0,abs(a.x)-.28),
                  lineDistance(float2(a.x,abs(a.y)),float2(-.28,0),float2(-.054,.21)))-.046;
    }else{
        shape=max(abs(abs(a.x)-.14)-.062,abs(a.y)-.28);
    }
    base+=lightColor*(.14+.25*power)*gleam(shape*r,5);
    float3 symbol=locked?float3(.5,.58,.71):lerp(brass(.87-.66*a.y+.16*power),aqua,latch);
    return lerp(base,symbol,cover(shape*r));
}

#include "circuit.hlsl"

float4 ps(float4 pos:SV_Position):SV_Target {
    float2 p=pos.xy/size.z;
    float2 uv=p/size.xy;
    float4 shell=chassis.SampleLevel(brush,uv,0);
    // Ignore low-coverage export fringes. This is a stable, antialiased
    // per-pixel mask, independent of light, animation, theme or current card.
    float alpha=smoothstep(.067,.933,shell.a);
    if(alpha==0)return 0;
    Drift field=currentField(uv,p);
    float3 color=outerFlow(shell,uv,p,field);
    color=circuit(color,p,field);
    color=wheel(color,p,field);
    if(p.y>size.y*.704){
        float4 aux=p.x<keycap.x?optionsKey:folderKey;
        float2 touch=p.x<keycap.x?switches.xy:switches.zw;
        float level=saturate(touch.x*.4+touch.y*.88+saturate(aux.w)*.32);
        float2 elbow=float2(lerp(aux.x,keycap.x,.45),aux.y);
        float2 joint=float2(elbow.x,keycap.y);
        float path=track(p,aux.xy,elbow,joint,keycap.xy);
        level=max(level,.46*gleam(sin(length(p-aux.xy)*.023-size.w*2.4),.36));
        color=wire(color,path,brass(.48),level,.83);
        color=solder(color,p-cubicPoint(aux.xy,elbow,joint,keycap.xy,.43),2.86,gold,level);
        color=pushButton(color,p,aux,touch,p.x<keycap.x?1:2);
        color=pushButton(color,p,keycap,motion.zw,0);
    }
    return float4(saturate(color)*alpha,alpha);
}

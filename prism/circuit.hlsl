// The index wheel, gate, enabled model chips and command key form one circuit.
// All terminals are specified in the same coordinate system as the Tk controls.
float2 cubicPoint(float2 a,float2 b,float2 c,float2 d,float t) {
    float u=1-t;
    return u*u*u*a+3*u*u*t*b+3*u*t*t*c+t*t*t*d;
}

float track(float2 p,float2 a,float2 b,float2 c,float2 d) {
    // The entire cubic sits within the convex hull of its controls.
    if(any(p<min(min(a,b),min(c,d))-12)||any(p>max(max(a,b),max(c,d))+12))return 13;
    float2 chord=d-a;
    float t=saturate(dot(p-a,chord)/max(.001,dot(chord,chord)));
    [unroll] for(int i=0;i<3;i++){
        float u=1-t;
        float2 samplePos=cubicPoint(a,b,c,d,t);
        float2 tangent=3*u*u*(b-a)+6*u*t*(c-b)+3*t*t*(d-c);
        float2 bend=6*u*(c-2*b+a)+6*t*(d-2*c+b);
        float slope=dot(tangent,tangent)+dot(samplePos-p,bend);
        if(abs(slope)>.001)t=saturate(t-dot(samplePos-p,tangent)/slope);
    }
    return min(length(p-a),min(length(p-d),length(p-cubicPoint(a,b,c,d,t))));
}

float3 wire(float3 base,float d,float3 metal,float energy,float width) {
    if(d>12)return base;
    base=lerp(base,ink,.64*stroke(d,width+1.24));
    base+=metal*(.17+.58*energy)*gleam(d,width+4.6);
    return lerp(base,lerp(metal,ivory,.18+.82*energy),stroke(d,width));
}

float3 solder(float3 base,float2 q,float radius,float3 metal,float energy) {
    float d=length(q);
    float spec=saturate(.54-dot(q,float2(.38,.54))/radius);
    base+=metal*(.19+.8*energy)*gleam(d,radius*2.1);
    base=lerp(base,ink,cover(d-radius-1.1));
    float3 fill=lerp(metal*.51,lerp(metal,ivory,.73),spec);
    base=lerp(base,fill+gold*energy*.42,cover(d-radius));
    return lerp(base,lerp(ink,ivory,energy),cover(d-radius*.46));
}

float3 enamel(float3 base,float2 p,float w,float h,Glass layer) {
    float2 span=float2(.384*w,h-7);
    float2 uv=(p-float2(w*.331,-18))/span;
    if(any(uv<-.03)||any(uv>1.06))return base;
    float4 plate=gate.SampleLevel(brush,uv,0);
    float2 shade=uv+(tilt()*3-float2(1,6))/span;
    float cast=gate.SampleLevel(brush,shade,0).a;
    base=lerp(base,ink,.18*smoothstep(.15,.95,cast));
    float shine=pointerLight(p+layout.xy);
    float directional=.5+.5*sin(uv.x*4+uv.y*5-.22*size.w);
    float rim=smoothstep(.31,.5,max(abs(uv.x-.5),abs(uv.y-.5)));
    float castEdge=smoothstep(.49,1,rim);
    float3 color=paintedGlass(layer,.63);
    // The native fields sit in individual sockets. This glass lip only
    // frames them, leaving the pigment below continuous with the board.
    color=lerp(color,plate.rgb,.055+.33*castEdge);
    float reflection=gleam(uv.x+.49*uv.y-.45-tilt().x*.12,.106);
    float edge=gleam(rim-.69,.265);
    color=lerp(color,color*.88+gold*edge*.22,panel.z);
    color+=float3(.071,.092,.129)*(shine*.83+rim*directional*.51+.37*reflection);
    color+=gold*layer.strength*(.025+.18*castEdge);
    return lerp(base,color,smoothstep(.12,.88,plate.a)*(.31+.49*castEdge));
}

float3 sockets(float3 base,float2 p,float w,float h) {
    float index=clamp(round((p.y-nodes.x)/nodes.y),0,3);
    float left=w*.376+(h<324?66:0);
    float right=w*.672;
    float2 center=float2((left+right)*.5,nodes.x+index*nodes.y);
    float2 q=p-center;
    float2 extent=float2((right-left)*.5,17);
    float d=roundBox(q,extent,8);
    if(d>10)return base;
    float focus=contact.x==index;
    float2 cursor=light.xy-layout.xy-center;
    float hover=light.z*cover(roundBox(cursor,extent,8));
    float energy=lerp(max(focus,hover*.48),.24,panel.z);
    float3 metal=lerp(float3(.33,.51,.74),gold,.19+.81*energy);
    base=lerp(base,ink,.55*cover(d-2.1));
    base+=metal*(.06+.48*energy)*gleam(d,5.7);
    base=lerp(base,metal,stroke(d-1.32,.58)*(.53+.47*energy));
    float3 well=lerp(float3(255,250,240),float3(8,22,49),paper.a)/255;
    // Restrict the bevel to the exposed rim around the native text area.
    float inner=smoothstep(-3.1,-.15,d);
    float edge=saturate(.5+q.y*.037);
    well=lerp(well,lerp(ink,metal,edge),inner*(.4+.33*energy));
    base=lerp(base,well,cover(d));
    float2 entry=q+float2(extent.x+4.6,0);
    float socket=abs(entry.x)+abs(entry.y);
    base=lerp(base,brass(.57+energy*.33),cover(socket-2.4));
    float tick=panel.z*(.39+.61*gleam(motion.x-.025*index,.037));
    return base+gold*gleam(socket,6)*max(tick,energy);
}

float3 recess(float3 base,float2 p,float2 mid,float2 b,Glass layer) {
    float2 q=p-mid;
    bool drawer=sensor.w==1;
    // The edge and its shadow follow the same chamfer as the model rack.
    float2 a=abs(q)-b;
    float d=max(roundBox(q,b,14),(a.x+a.y+18)*.707);
    if(d>13)return base;
    base=lerp(base,ink,(1-smoothstep(-3,13,d))*.66);
    float2 z=q/b;
    float2 xy=p+layout.xy;
    float shine=pointerLight(xy);
    float glint=gleam(z.x+.31*z.y+.57-tilt().x*.09,.165);
    float rim=smoothstep(.5,1,max(abs(z.x),abs(z.y)));
    float3 fill=paintedGlass(layer,.30+.25*rim)+.018*shine+.02*glint;
    float3 metal=brass(.53-.29*z.y+.13*sin(z.x*9)+.15*shine);
    fill=lerp(fill,ink,.49*gleam(d+3,3.2));
    fill=lerp(fill,metal,.83*stroke(d+1.03,.86)+.43*stroke(d+4.35,.52));
    float3 color=lerp(base,fill,cover(d));
    if(drawer){
        float target=layout.z*(.322+.10125*(rail.w+.5));
        float reach=saturate(panel.y*4.3);
        float distance=abs(p.x-target);
        float power=gleam(distance-reach*b.x,.09*b.x)*(1-smoothstep(.18,.32,panel.y));
        float2 k=float2(p.x-target,q.y-b.y);
        color+=gold*(.071+.35*power)*gleam(d+2,6);
        color=wire(color,lineDistance(k,0,float2(0,12)),gold,.56,1.17);
        color=solder(color,k,4.2,gold,.63);
        color+=gold*.17*gleam(distance,32)*gleam(k.y,10);
    }
    return color;
}

// A shared brass seat follows the bottom of the glass. Each rocker pivots
// inside the seat and closes a contact just above the corresponding legend.
float3 rockers(float3 base,float2 p,float w,float h,Drift field) {
    float pitch=.10125*w;
    float2 row=p-float2(.5245*w,h-21);
    if(abs(row.x)>pitch*2+11 || row.y< -45 || row.y>27)return base;
    float key=clamp(floor(row.x/pitch+2),0,3);
    float2 q=row-float2((key-1.5)*pitch,0);
    float held=rail.y==key?rail.z:0;
    float latched=panel.x==key;
    float hover=rail.x==key;
    float contactPower=max(held,max(.47*hover,.72*latched));
    float slide=gleam(rail.w-key,.46)*step(0,panel.x);
    float energy=max(contactPower,.87*slide);
    float3 metal=brass(.38+.42*energy-.012*row.y);
    if(row.y< -14){
        float2 trace=float2(q.x,q.y+20);
        float led=max(energy,.5*gleam(motion.x-.044*key-.115,.08));
        float d=lineDistance(trace,float2(0,-12),float2(0,1));
        base=wire(base,d,metal,led,.87);
        base=solder(base,trace+float2(0,10),2.65,metal,led);
    }
    float seat=roundBox(row,float2(2*pitch+1,19.3),10);
    if(seat>8)return base;
    base=lerp(base,ink,.79*cover(seat-2.3));
    base=lerp(base,metal,.91*stroke(seat-.34,.98));
    base+=gold*gleam(seat,4.2)*(.074+.26*energy);
    float press=.29*latched+.86*held;
    float2 cap=q+float2(0,1.48-2.63*press);
    float2 halfSize=float2(pitch*.5-1.6,15.96)-.56*press;
    float face=roundBox(cap,halfSize,(key==0&&cap.x<0)||(key==3&&cap.x>0)?8:3.4);
    float2 uv=cap/halfSize;
    float top=saturate(.5-.5*uv.y);
    float3 alloy=lerp(float3(.325,.45,.625),gold,.18+.82*energy);
    float3 oil=ground(p+layout.xy+tilt()*4+5*uv*uv*uv,field.undertow*.38);
    float3 night=lerp(ink,float3(.163,.256,.378),.14+.71*top)+oil*.25;
    float3 day=lerp(float3(.69,.773,.864),ivory,.87*top)+oil*.1;
    float3 enamel=lerp(day,night,paper.a);
    float shine=gleam(uv.x+.34*uv.y+.19-.53*tilt().x,.33);
    enamel=lerp(enamel,lerp(float3(.936,.803,.588),float3(.31,.234,.193),paper.a),.68*latched);
    enamel*=1-.17*press;
    enamel+=.035*shine+.051*hover+.093*pointerLight(p+layout.xy)*top;
    enamel=lerp(enamel,alloy,stroke(face+.58,.53)*(.55+.36*top));
    enamel+=ivory*gleam(face+2,1.3)*top*(.096+shine*.19);
    float2 pad=float2(q.x,cap.y+12.6);
    enamel+=gold*gleam(pad.y,2.9)*gleam(q.x,18)*(.1+.43*energy);
    base=lerp(base,lerp(ink,alloy,.24+.25*energy),cover(roundBox(q-float2(0,1.3),halfSize+.21,5)));
    return lerp(base,enamel,cover(face));
}

float3 rack(float3 base,float2 q,float w,float h,Glass layer) {
    float2 box=float2(.131*w,h*.5-5);
    float2 p=q-float2(.87*w,h*.5);
    float shoulder=smoothstep(-.46,-.39,p.x/box.x)-smoothstep(.34,.41,p.x/box.x);
    p.y+=p.y<0?6*shoulder-6:0;
    float d=max(roundBox(p,box,14),(abs(p.x)+abs(p.y)-box.x-box.y+19)*.7071);
    if(d>15)return base;
    float2 absPoint=q+layout.xy;
    float shine=pointerLight(absPoint);
    float glint=gleam(q.x/w-.96+.13*q.y/h-.06*tilt().x,.046);
    float lightness=.4-.24*p.y/box.y+.26*glint+.14*shine;
    float3 metal=brass(lightness+.15*gleam(p.x+box.x,34)+panel.z*.19);
    float3 glass=paintedGlass(layer,.42)+.048*glint+.036*shine;
    glass=lerp(glass,ink,.56*gleam(d+3,4.1));
    float lip=stroke(d+1.1,.87);
    glass=lerp(glass,metal,.81*lip+.29*stroke(d+4.53,.58));
    base=lerp(base,ink,.33*(1-smoothstep(-5,12,d)));
    return lerp(base,glass,cover(d)*(.66+.34*lip));
}

// Only the nearest chip can cover this pixel. The text, checkbox and star
// remain native, so their hit boxes and this bevel share the measured pitch.
float3 chipFace(float3 base,float2 q,Glass layer) {
    if(nodes.w<1 || q.x<chipBed.x-3 || q.x>chipBed.y+3)return base;
    int i=(int)round((q.y-pins[0].x)/max(1,chipBed.z));
    if(i<0 || i>=(int)nodes.w)return base;
    float4 pair=pins[i/2];
    float2 pin=i%2==0?pair.xy:pair.zw;
    float active=abs(pin.x-chipState.x)<.5;
    float hot=abs(pin.x-contact.w)<.5;
    float struck=abs(pin.x-contact.y)<.5;
    float pressure=struck*chipState.y;
    float halfWidth=(chipBed.y-chipBed.x)*.5;
    float2 z=q-float2(chipBed.x+halfWidth,pin.x);
    float2 b=float2(halfWidth-.55,chipBed.z*.5-2.6);
    // A fixed socket and a short moving cap expose different amounts of the
    // front wall. The light also falls off from the actual contact point.
    float socket=roundBox(z-float2(0,1),b+.8,9);
    float2 cap=z+float2(0,1.45-pressure*2.25);
    float d=roundBox(cap,b-float2(.65,.25)*pressure,8.5);
    float top=saturate(.5-cap.y/(2*b.y));
    float x=q.x-chipBed.x;
    float seam=q.x-(chipBed.y-chipBed.w);
    float3 alloy=pin.y>1?gold:pin.y>0?aqua:float3(.42,.57,.75);
    float keyLight=pointerLight(q+layout.xy);
    float shine=gleam(z.x/halfWidth+.36+.015*z.y-.28*tilt().x,.24);
    float tap=struck*gleam(contact.z-.047,.15);
    float push=gleam(x-chipState.z,43)*max(pressure,tap);
    float scan=gleam(sensor.y-.053*i-.105,.111);
    float3 night=lerp(float3(.041,.083,.169),float3(.11,.20,.33),top);
    night+=layer.pigment*.27+layer.light*.28+float3(.016,.048,.079)*active;
    float3 day=lerp(float3(.722,.806,.907),float3(.964,.941,.866),top);
    day=lerp(day,float3(.668,.794,.924)+.114*top,active*.65)+layer.light*.18;
    float3 face=lerp(day,night,paper.a);
    face+=.024*shine+.022*keyLight+.037*hot+.022*scan;
    face*=1-.15*pressure;
    face+=alloy*(.028+.068*active+.07*hot)*gleam(x,27);
    face+=gold*.064*max(tap,push);
    float3 rim=lerp(float3(.47,.44,.36),float3(.31,.432,.61),paper.a);
    rim=lerp(rim,lerp(float3(.13,.32,.53),float3(.62,.846,1),paper.a),active);
    rim=lerp(rim,alloy,.4*hot+.46*pressure);
    rim+=.105*(top-.44)+.116*keyLight+.16*scan;
    float cut=1-smoothstep(b.y-8,b.y-4,abs(cap.y));
    face=lerp(face,ink,.31*stroke(seam,.38)*cut);
    face+=ivory*.144*stroke(seam-1,.33)*cut;
    face+=gold*(.077+.24*push+.061*shine)*gleam(d+2.2,.94)*top;
    face=lerp(face,rim,stroke(d+.57,.51+.26*active));
    // A second line marks actual keyboard focus, independently of the default.
    face=lerp(face,lerp(bronze,gold,paper.a),active*chipState.w*stroke(d+2.7,.46)*.83);
    base=lerp(base,lerp(float3(.382,.446,.551),ink,paper.a),cover(socket));
    return lerp(base,face,cover(d));
}

// A pool of smoked glass under the shoulder legends and a softer ceiling
// on glare under the native silk-screen. The rim remains free to flare.
float3 silkGlass(float3 base,float night) {
    float luma=dot(base,float3(.21,.72,.07));
    float3 day=lerp(base,float3(.91,.94,1),.48*(1-smoothstep(.5,.84,luma)));
    float3 dark=lerp(base,ink,.52*smoothstep(.19,.52,luma));
    return lerp(day,dark,night);
}

float3 circuit(float3 base,float2 p,Drift field) {
    if(sensor.w<.5)return base;
    float2 q=p-layout.xy;
    float w=layout.z,h=layout.w;
    if(q.x<-16 || q.x>w+16 || q.y<-74 || q.y>h+112)return base;
    if(q.y<18){
        float vignette=(1-smoothstep(13,43,abs(q.y+26)))*
                       smoothstep(.05,.10,q.x/w)*(1-smoothstep(.61,.77,q.x/w));
        base=lerp(base,ink,.72*vignette);
        if(q.y<-36)return base;
    }
    Glass layer=currentGlass(p,field);
    if(sensor.w==2)return recess(base,q,float2(w,h)*.5,float2(w,h)*.5-2,layer);
    float2 uv=q/float2(w,h);
    // Paint bridges the PCB's cutouts instead of leaving three isolated slabs.
    float bridge=smoothstep(.05,.30,uv.x)*(1-smoothstep(.975,1.03,uv.x))
                *smoothstep(-.092,.10,uv.y)*(1-smoothstep(.84,1.11,uv.y));
    float3 laminate=lerp(paintedGlass(layer,.35),ink*.76+layer.pigment*.51+layer.light,paper.a);
    base=lerp(base,laminate,bridge*lerp(.88,.68,paper.a));
    float middle=w*.523;
    float3 brassLine=float3(.976,.742,.414);
    float3 idle=float3(.341,.436,.582);
    float3 trace=nodes.z==0?lerp(idle,brassLine,.74):brassLine;
    trace=lerp(trace,idle,panel.z*.79);
    float pulse=gleam(q.x/w-(.24+motion.x*1.25),.052);
    pulse=max(pulse,.38*gleam(sin(uv.x*6.28+uv.y*1.7-size.w*2.3),.29));
    float returning=gleam(q.x/w-(.77-contact.z*1.18),.043);
    float start=max(gleam(p.y-(keycap.y-motion.y*1260),36),motion.w*.54);
    pulse=max(max(pulse,returning),max(start,layer.strength*.72));
    float3 metal=lerp(trace,gold,pulse);
    float source=dial.y-layout.y;
    float feed=nodes.x+nodes.y*1.5;
    if(sensor.z<.5){
        float2 socket=float2(w*.364,feed);
        float2 exitPoint=float2(dial.x-layout.x+dial.z-4,source);
        float2 c1=float2(w*.331,source),c2=float2(w*.336,feed);
        float d=track(q,exitPoint,c1,c2,socket);
        base=wire(base,d,metal,pulse,1.23);
        base=solder(base,q-cubicPoint(exitPoint,c1,c2,socket,.43),4.3,metal,pulse);
        // The gate's lower connector terminates directly in the transport key.
        float2 jack=float2(layout.x+middle,layout.y+h-27);
        float elbow=lerp(jack.y,keycap.y,.48);
        d=track(p,jack,float2(jack.x,elbow),float2(keycap.x,elbow),keycap.xy);
        base=wire(base,d,metal,max(pulse,start),1.18);
        base=enamel(base,q,w,h,layer);
        float textBed=smoothstep(.345,.375,uv.x)*(1-smoothstep(.672,.706,uv.x));
        textBed*=smoothstep(-4,18,q.y)*(1-smoothstep(h-76,h-44,q.y));
        base=lerp(base,silkGlass(base,paper.a),textBed);
        base=sockets(base,q,w,h);
        base+=gold*gleam(q.x-w*.347,17)*gleam(q.y-feed,8)*(.22+.6*pulse);
        base=solder(base,q-float2(middle,h-27),4.2,metal,max(start,returning));
    }else{
        base=recess(base,q,float2(.36*w,(h-43)*.5),float2(.355*w,(h-56)*.5),layer);
    }
    base=rockers(base,q,w,h,field);
    base=rack(base,q,w,h,layer);
    float title=smoothstep(.738,.758,uv.x)*(1-smoothstep(.982,1,uv.x))*
                smoothstep(6,20,q.y)*(1-smoothstep(37,51,q.y));
    base=lerp(base,silkGlass(base,paper.a),title);
    bool inBed=q.y>=attitude.z && q.y<attitude.w;
    if(inBed)base=chipFace(base,q,layer);
    float bus=w*.719, end=w*.744;
    float2 port=float2(bus,feed);
    float response=sensor.x<0?0:gleam(frac(sensor.x*.83)-q.y/h,.102);
    float d=lineDistance(q,float2(w*.706,feed),port);
    base=wire(base,d,metal,max(response,pulse),1);
    if(inBed && q.x>bus-12 && q.x<w*.786){
        float upper=feed,lower=feed;
        [loop] for(int i=0;i<(int)nodes.w;i++){
            float4 pair=pins[i/2];
            float2 pin=i%2==0?pair.xy:pair.zw;
            float mode=pin.y;
            float turn=min(10,abs(pin.x-feed));
            float origin=pin.x-sign(pin.x-feed)*turn;
            float3 alloy=mode>1?brassLine:mode>0?aqua:idle;
            float arrival=gleam(sensor.y-.053*i-.105,.111);
            float tap=gleam(contact.y-pin.x,1)*gleam(contact.z-.05,.18);
            float hot=gleam(contact.w-pin.x,1);
            float live=max(max(pulse,response),max(arrival,max(tap,.5*hot)));
            if(mode>0){
                upper=min(upper,origin);
                lower=max(lower,origin);
                float lineD=track(q,float2(bus,origin),
                                  float2(bus,lerp(origin,pin.x,.79)),
                                  float2(lerp(bus,end,.36),pin.x),float2(end,pin.x));
                base=wire(base,lineD,alloy,live,mode>1?1.28:.97);
            }
            if(abs(q.y-pin.x)<24){
                float2 z=q-float2(end,pin.x);
                float lead=lineDistance(z,0,float2(.016*w,0));
                base=wire(base,lead,alloy,live,mode>0?1.72:1.09);
                base=solder(base,z,mode>1?4.7:mode>0?3.8:2.8,alloy,live);
                float halo=gleam(z.y,14)*gleam(z.x-10,16);
                base+=alloy*halo*(.17*mode+.44*live);
                // Light leaks from each contact along the two beveled edges.
                float lip=gleam(abs(z.y)-18,2.8)*gleam(z.x-19,14);
                base+=alloy*lip*(.11*mode+.62*live);
            }
        }
        d=lineDistance(q,float2(bus,upper),float2(bus,lower));
        base=wire(base,d,metal,max(pulse,response),.94);
        base=solder(base,q-port,4.15,metal,max(pulse,response));
    }
    return base;
}

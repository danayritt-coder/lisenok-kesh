/* Orthographic cutaway. Project real x/y/z vertices, shade exposed faces
   and depth-sort them. Draw the floor once per camera change, not per paw. */
(function(root) {
  'use strict';
  const R=root.FoxRoute, clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
  const stone=['#fffaf0','#987e80','#b79991'],glass=['#b5f2fa','#3a709a','#55aec1'],
    blue=['#93acda','#51577b','#637aa8'],amber=['#ffce87','#ba5c1e','#f99738'];
  function create(canvas,choose) {
    const ctx=canvas.getContext('2d'),layer=document.createElement('canvas'),g=layer.getContext('2d');
    const reduced=matchMedia('(prefers-reduced-motion: reduce)');
    let w,h,dpr,view,zoom=1,angle=-.31,pitch=.82,shift={x:0,z:0},hits=[],frame=0,marker,
        scale,s,c,tilt,rise,cx,cz,screenY,polygons=[],labels=[],manual=false,turn=.25;
    function project(x,z,y=0) {
      const dx=x-cx,dz=z-cz;
      return [w*.5+(dx*c-dz*s)*scale,screenY+((dx*s+dz*c)*tilt-y*rise)*scale];
    }
    function polygon(points,color,line=color,width=.5) {
      g.beginPath();
      for(const [x,y] of points) g.lineTo(x,y);
      g.closePath();g.fillStyle=color;g.fill();
      g.strokeStyle=line;g.lineWidth=width;g.stroke();
    }
    function deck(x,z,X,Z,color,height=0,edge=color) {
      polygon([[x,z],[X,z],[X,Z],[x,Z]].map(([i,k])=>project(i,k,height)),color,edge,.7);
    }
    function box(x,z,X,Z,y,H,palette) {
      const a=s>0?X:x,b=c>0?Z:z;
      const front=(x+X-2*cx)*s/2+(z+Z-2*cz)*c/2;
      polygons.push([front,()=>{
        polygon([project(a,z,y),project(a,Z,y),project(a,Z,H),project(a,z,H)],palette[1]);
        polygon([project(x,b,y),project(X,b,y),project(X,b,H),project(x,b,H)],palette[2]);
        deck(x,z,X,Z,palette[0],H);
      }]);
    }
    function wall(x,z,X,Z,H=.82,palette=stone) {
      box(x-.074,z-.074,X+.074,Z+.074,0,H,palette);
    }
    function plate(x,z,X,Z) {
      g.shadowColor='#080a20a1';g.shadowBlur=15;g.shadowOffsetY=10;
      deck(x,z,X,Z,'#576482',-.46);
      g.shadowColor='transparent';
      const a=s>0?X:x,b=c>0?Z:z;
      polygon([project(a,z,-.52),project(a,Z,-.52),project(a,Z),project(a,z)],'#515675');
      polygon([project(x,b,-.52),project(X,b,-.52),project(X,b),project(x,b)],'#7986a9');
      deck(x,z,X,Z,'#efe5d7',0,'#ffffff');
    }
    function stairs(x,z,letter,sign) {
      deck(x-1.08,z-3.57,x+1.08,z,'#485575');
      for (let i=0;i<8;i++) {
        const k=z-i*.41;
        box(x-.94,k-.38,x+.94,k,0,(i+1)*.134,i===0 ? amber : ['#d3d9ee','#68739d','#8595b7']);
      }
      wall(x-1.04,z-3.58,x-1.04,z,.83,blue);
      wall(x+1.04,z-3.58,x+1.04,z,.83,blue);
      if(sign)labels.push({x,z:z-2.42,y:1.55,caption:sign.caption,stairs:true,room:sign.room,sign:true});
      labels.push({x,z:z-2.42,y:1.55,caption:letter,stairs:true});
    }
    function classroom(p,lo,hi,corridor=0) {
      const north=p.z<corridor, door=p.z, side=north?-1:1, rear=corridor+5*side;
      const active=p===view.end;
      const a=Math.min(door,rear),b=Math.max(door,rear);
      deck(lo,a,hi,b,active?'#ffcd91':north?'#b8d5ea':'#c6cfea',.001);
      // Floor inlays and a bank of windows on the outside wall.
      for(let x=lo+.6;x<hi-.32;x+=1.05) {
        deck(x,a+.15,x+.028,b-.15,'#ffffff4d');
        wall(x-.28,rear,x+.3,rear,.56,glass);
      }
      wall(lo,a,lo,b,.69);
      wall(hi,a,hi,b,.69);
      wall(lo,door,p.x-.54,door,north?.76:.5,active?amber:stone);
      wall(p.x+.54,door,hi,door,north?.76:.5,active?amber:stone);
      deck(p.x-.51,door-.09,p.x+.51,door+.09,active?'#ff690b':'#896751',.02);
      labels.push({x:p.x,z:door+side*1.72,y:.4,caption:p.room,room:p,active});
    }
    function firstFloorWing() {
      const landing=R.nodes.get('photo-v1-f1-hall-stairs'), z=landing.z;
      const cafe=R.nodes.get('photo-v1-canteen'), active=cafe===view.end;
      const doors=R.points.filter(p=>p.id.startsWith('photo-v1-f1-wing-')).sort((a,b)=>a.x-b.x);
      plate(-11,z-5,11,z+5);
      plate(-1.1,z+5,1.1,-5);
      for(const x of [-1,1]) wall(x,z+5,x,-5,.56);
      deck(-10.94,z-1.4,cafe.x,z+1.4,'#fff5df',.01);
      deck(-1,z+1.4,1,-1.4,'#fff5df',.01);
      wall(-11,z-5,-11,z+5);
      wall(-11,z-5,11,z-5);
      wall(-11,z+5,-1,z+5);
      wall(1,z+5,11,z+5);
      // Three opposite pairs of doors along the corridor left of landing В.
      doors.forEach((door,i)=>{
        const left=i ? (doors[i-1].x+door.x)/2 : -11;
        const right=i+1<doors.length ? (door.x+doors[i+1].x)/2 : -1.15;
        for(const p of R.points.filter(q=>q.floor===1 && q.room && q.x===door.x && q.z<-5)) {
          classroom(p,left,right,z);
        }
      });
      const sign={caption:'↑ Спортзал · 2 эт.',room:R.nodes.get('photo-v1-gym')};
      stairs(0,z-1.4,'В',view.end?.floor===2 && view.route.includes(landing) ? null : sign);
      // The canteen opens directly onto the landing, before the flight of stairs.
      deck(cafe.x,z-5,11,z+5,active?'#ffcd91':'#abd9cd');
      wall(11,z-5,11,z+5);
      for(const side of [-1,1]) {
        const a=z+side*.68,b=z+side*5;
        wall(cafe.x,Math.min(a,b),cafe.x,Math.max(a,b),.76,active?amber:stone);
        for(const x of [3.8,6.45,9.1]) {
          const row=z+side*2.7;
          box(x-.88,row-.45,x+.88,row+.45,0,.52,['#fff8df','#937764','#bd9672']);
          for(const d of [-1,1])box(x-.62,row+d*.93-.21,x+.62,row+d*.93+.21,0,.28,blue);
          wall(x-.76,b,x+.76,b,.58,glass);
        }
      }
      deck(cafe.x-.09,z-.67,cafe.x+.09,z+.67,active?'#ff690b':'#896751',.02);
      labels.push({x:6.4,z,y:.4,caption:cafe.room,room:cafe,active,place:true});
    }
    function model() {
      const floor=view.floor;
      if(floor===1)firstFloorWing();
      if(floor===2) {
        plate(-11,-18,11,-10);
        deck(-10.8,-17.8,-3,-10.2,'#90c7c7');
        deck(3,-17.8,10.8,-10.2,'#d9b8cf');
        for (const x of [-11,-3,3,11]) {
          wall(x,-18,x,-13.62);
          wall(x,-12.38,x,-10);
        }
        wall(-11,-18,11,-18);
        wall(-11,-10,-1,-10); wall(1,-10,11,-10);
        stairs(0,-14.4,'В');
        wall(-1,-10,1,-10);
        for (const p of R.points.filter(q=>q.floor===2 && q.room && q.z===-13)) {
          labels.push({x:p.x*2,z:-14,y:.6,caption:p.room,room:p,active:p===view.end});
        }
      }
      plate(-14,-5,13,5);
      deck(-13.94,-1.4,12.94,1.4,'#fff5df',.01);
      for(let x=-13;x<=12;x++) deck(x,-1.3,x+.018,1.3,'#d9cbbf',.02);
      for(const x of [-14,13]) wall(x,-5,x,5);
      const bounds=[[-14,-10.2],[-10.2,-6.62],[-4.38,-1.1],[1.1,4.38],[6.62,13]];
      for(const sign of [-1,1]) {
        const row=R.points.filter(p=>p.floor===floor && p.room && p.z===sign*1.4).sort((a,b)=>a.x-b.x);
        row.forEach((p,i)=>{
          const [a,b]=bounds[i];
          classroom(p,sign===1 && i===2?-6.62:a,sign===1 && i===3?6.62:b);
        });
      }
      for(const x of [-5.5,5.5]) stairs(x,-1.4,x<0?'А':'Б');
      if(floor===1) {
        deck(-1,1.45,1,5,'#ffdea6');
        labels.push({x:0,z:4.7,y:0,caption:'Вход',stairs:true});
      } else {
        for(const z of [-5,1.4]) wall(-1.1,z,1.1,z,.7);
        deck(-1.1,-5,1.1,-1.4,'#a9c5e0');
        deck(-1.1,1.4,1.1,5,'#c6cfea');
      }
      polygons.sort((a,b)=>a[0]-b[0]).forEach(([,draw])=>draw());
    }
    function trace() {
      const path=view.route, floor=view.floor;
      g.lineJoin=g.lineCap='round';
      const width=clamp(scale*.24,4.5,9);
      for (const [line,color] of [[width+4,'#fffcf5'],[width,'#1852cf']]) {
        g.beginPath();g.strokeStyle=color;g.lineWidth=line;
        let inside=false;
        for(const p of path) {
          if(p.floor!==floor){inside=false;continue;}
          const [u,v]=project(p.x,p.z,.12);
          if(!inside)g.moveTo(u,v);else g.lineTo(u,v);
          inside=true;
        }
        g.stroke();
      }
      for(let i=1;i<path.length;i++){
        const a=path[i-1],b=path[i];
        if(a.floor!==floor)continue;
        if(b.floor!==floor) {
          const top=view.route.filter(p=>R.stair(p)===R.stair(a)).at(-1);
          const [x,y]=project(a.x,a.z-3.7,1);
          const [u,v]=project(a.x,a.z,.15);
          for(const [color,line] of [['#fffdf3',10],['#1852cf',6]]) {
            g.beginPath();g.moveTo(u,v);g.lineTo(x,y);
            g.strokeStyle=color;g.lineWidth=line;g.stroke();
          }
          const via=R.stair(a)==='В' && floor===1 ? 'В ↑ '+view.end.room+' · ' : (b.floor>floor?'↑ ':'↓ ');
          labels.push({x:a.x,z:a.z-4.1,y:1,caption:via+top.floor+' эт.',active:true});
          continue;
        }
        const [u,v]=project(a.x,a.z,.12),[U,V]=project(b.x,b.z,.12);
        const count=Math.floor(Math.hypot(U-u,V-v)/48);
        for(let j=1;j<=count;j++) {
          const t=j/(count+1);
          g.save();g.translate(u+(U-u)*t,v+(V-v)*t);
          g.rotate(Math.atan2(V-v,U-u));
          g.beginPath();g.moveTo(-2,-2.5);g.lineTo(1,0);g.lineTo(-2,2.5);
          g.strokeStyle='white';g.lineWidth=1.6;g.stroke();g.restore();
        }
      }
      if(view.end?.floor===floor) {
        const [x,y]=project(view.end.x,view.end.z,.16);
        g.beginPath();g.arc(x,y,7,0,Math.PI*2);g.fillStyle='#be390a';g.fill();
        g.strokeStyle='white';g.lineWidth=2.5;g.stroke();
      }
    }
    function captions() {
      const taken=[];
      hits=[];
      if (view.point.floor===view.floor) {
        const [x,y]=project(view.point.x,view.point.z);
        taken.push([x-21,y-52,x+21,y+7]);
      }
      const rank=p=>p.active?3:p.place?2:p.stairs?1:0;
      labels.sort((a,b)=>rank(b)-rank(a));
      for(const p of labels) {
        const [u,v]=project(p.x,p.z,p.y),x=Math.round(u),y=Math.round(v);
        const compact=view.floor===1 && scale<16;
        const size=p.active?14:compact?11:p.stairs?13:12;
        g.font='bold '+size+'px system-ui, sans-serif';
        const half=Math.ceil(g.measureText(p.caption).width/2)+(compact?4:7);
        if(x<half+2 || x>w-half-2)continue;
        const overlaps=yy=>taken.some(([a,b,d,e])=>x+half+3>a && x-half-3<d && yy+13>b && yy-13<e);
        const offsets=p.sign ? [c<0?30:-30,0] : p.active ? [0,-25,25] : [0];
        const uy=offsets.map(d=>y+d).find(k=>k>=14 && k<=h-41 &&
          (k>=64 || (x-half>=157 && x+half<=w-157)) && !overlaps(k));
        if(uy===undefined)continue;
        taken.push([x-half,uy-11,x+half,uy+11]);
        g.fillStyle=p.active?'#b93809':p.stairs?'#24375d':'#fffdf6f2';
        g.beginPath();
        if(g.roundRect)g.roundRect(x-half,uy-11,half*2,22,7);
        else g.rect(x-half,uy-11,half*2,22);
        g.fill();g.strokeStyle=p.active?'#fff9de':p.stairs?'#ffffffb5':'#3e425445';g.lineWidth=1;g.stroke();
        g.textAlign='center';g.textBaseline='middle';
        g.fillStyle=p.active||p.stairs?'white':'#222646';g.fillText(p.caption,x,uy);
        if(p.room) hits.push({x,y:uy,p:p.room,half});
      }
    }
    function background() {
      if (!view || !w || !h) return;
      c=Math.cos(angle);s=Math.sin(angle);tilt=Math.sin(pitch);rise=Math.cos(pitch);
      const points=view.route.filter(p=>p.floor===view.floor);
      const overview=view.floor===1 && !points.length;
      if(overview){
        // A close-up of just the QR door would hide the entire second wing.
        points.push({x:-13,z:4},{x:12,z:4},{x:-11,z:-18},{x:11,z:-18});
      }
      const wing=view.floor===1 && points.some(p=>p.z<=-13);
      if(view.floor===1 && view.end?.id==='photo-v1-canteen')points.push({x:8.5,z:-17.5});
      if(view.floor===1 && view.end?.id.startsWith('photo-v1-room-1') && view.end.z<-5){
        points.push({x:view.end.x,z:-18});
      }
      // Include the landing and its floor tag in the fit, even on long routes to the halls.
      if (points.length && R.stair(points.at(-1)) && view.end?.floor!==view.floor) {
        const landing=points.at(-1);
        points.push({x:landing.x,z:landing.z-4.1});
      }
      const focus=view.point.floor===view.floor ? view.point : points[0]||{x:0,z:0};
      const xs=[focus,...points].map(p=>p.x),zs=[focus,...points].map(p=>p.z);
      cx=(Math.min(...xs)+Math.max(...xs))*.5+shift.x;
      cz=(Math.min(...zs)+Math.max(...zs))*.5+shift.z;
      let reachX=0,reachY=0;
      for(const p of [focus,...points]) {
        reachX=Math.max(reachX,Math.abs((p.x-cx+shift.x)*c-(p.z-cz+shift.z)*s));
        reachY=Math.max(reachY,Math.abs((p.x-cx+shift.x)*s+(p.z-cz+shift.z)*c));
      }
      scale=clamp(Math.min(w/(2*reachX+4.4),h/(2*reachY*tilt+6.6),w/13,h/9.3),7,42)*zoom;
      screenY=h*.54;
      if(wing) {
        // Keep the fox clear of the upper toolbar and the far door above
        // the gesture hint, including on compact phones.
        const top=overview?56:101,bottom=overview?59:54;
        scale=Math.min(scale,(h-top-bottom)/Math.max(1,2*reachY*tilt)*zoom);
        screenY=(h+top-bottom)/2;
      }
      g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h);
      g.lineJoin='round';polygons=[];labels=[];
      model();trace();captions();
    }
    function paint(position,stride=0) {
      if(!w||!h||!view)return;
      ctx.setTransform(1,0,0,1,0,0);
      ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(layer,0,0);
      if(position.floor!==view.floor)return;
      ctx.setTransform(dpr,0,0,dpr,0,0);
      const [x,y]=project(position.x,position.z,.05);
      ctx.beginPath();ctx.ellipse(x,y,18,11,0,0,Math.PI*2);
      ctx.fillStyle=view.away?'#c32916':'#1651ca';ctx.fill();
      ctx.strokeStyle='#fff';ctx.lineWidth=2.5;ctx.stroke();
      root.drawFox(ctx,x,y-1,clamp(scale*1.24,29,39),turn,stride);
    }
    function refresh(){background();if(marker)paint(marker);}
    function resize(){
      const rect=canvas.getBoundingClientRect();
      w=rect.width;h=rect.height;dpr=Math.min(devicePixelRatio||1,2.5);
      if(!w||!h)return;
      layer.width=canvas.width=Math.round(w*dpr);layer.height=canvas.height=Math.round(h*dpr);
      refresh();
    }
    function reset(start=view?.start){
      // When standing with your back to a staircase, positive x is to your left.
      shift={x:0,z:0};zoom=1;
      angle=(R.stair(start)?Math.PI:0)-(start?.floor===1 ? .105 : .26);
      pitch=.82;manual=false;refresh();
    }
    function set(data,animate=false) {
      const prev=marker,goal=data.point;
      cancelAnimationFrame(frame);
      view=data;
      if (!manual || !animate) {shift={x:0,z:0};manual=false;}
      if(!w || !h) resize();
      background();
      const distance=prev ? R.dist(prev,goal) : 0;
      if(!animate || !prev || prev.floor!==goal.floor || distance<.07 || reduced.matches || distance>4) {
        turn=.36;marker=goal;paint(marker);return;
      }
      const dx=goal.x-prev.x,dz=goal.z-prev.z;
      turn=Math.atan2(dx*c-dz*s,dx*s+dz*c);
      const start=performance.now(),duration=clamp(distance*560,280,1050);
      function tick(now) {
        const t=clamp((now-start)/duration,0,1);
        marker=R.mix(prev,goal,t);
        if(t===1) turn=.36;
        paint(marker,Math.sin(t*4*Math.PI));
        if(t<1)frame=requestAnimationFrame(tick);
      }
      frame=requestAnimationFrame(tick);
    }
    function magnify(ratio) {zoom=clamp(zoom*ratio,.55,2.6);refresh();}
    const fingers=new Map();
    let drag=null;
    canvas.addEventListener('pointerdown',e=>{
      if(!view)return;
      canvas.setPointerCapture(e.pointerId);
      fingers.set(e.pointerId,e);
      drag={x:e.clientX,y:e.clientY,angle,pitch,moved:fingers.size>1};
    });
    function gap(){
      const [a,b]=fingers.values();
      return Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
    }
    canvas.addEventListener('pointermove',e=>{
      if(!drag||!fingers.has(e.pointerId))return;
      if(fingers.size>1) {
        const old=gap();fingers.set(e.pointerId,e);
        if(old>3)magnify(gap()/old);
        return;
      }
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(Math.hypot(dx,dy)>6)drag.moved=true;
      if(!drag.moved)return;
      if(e.shiftKey || zoom>1.17) {
        shift.x-=(c*dx+s*dy/tilt)/scale;shift.z-=(-s*dx+c*dy/tilt)/scale;
        shift.x=clamp(shift.x,-15,15);shift.z=clamp(shift.z,-16,16);
        drag.x=e.clientX;drag.y=e.clientY;manual=true;
      } else {
        angle=drag.angle+dx*.009;pitch=clamp(drag.pitch-dy*.006,.43,1.36);
      }
      refresh();
    });
    function up(e) {
      fingers.delete(e.pointerId);
      if(drag && !drag.moved && e.type==='pointerup'){
        const r=canvas.getBoundingClientRect();
        const hit=hits.find(k=>Math.abs(k.x-e.clientX+r.left)<k.half+2 && Math.abs(k.y-e.clientY+r.top)<18);
        if(hit)choose(hit.p);
      }
      drag=null;
    }
    canvas.addEventListener('pointerup',up);canvas.addEventListener('pointercancel',up);
    canvas.addEventListener('keydown',e=>{
      if (!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','+','-'].includes(e.key))return;
      e.preventDefault();
      if(e.key==='Home')return reset();
      if(e.key==='+' || e.key==='-')return magnify(e.key==='+'?1.25:.8);
      if(e.key==='ArrowLeft'||e.key==='ArrowRight') angle+=e.key==='ArrowLeft'?-.2:.2;
      else pitch=clamp(pitch+(e.key==='ArrowUp'?.12:-.12),.43,1.36);
      refresh();
    });
    if(window.ResizeObserver)new ResizeObserver(resize).observe(canvas);
    else window.addEventListener('resize',resize);
    return {set,reset,magnify,hide(){cancelAnimationFrame(frame);marker=view=null;}};
  }
  root.FoxView={create};
})(globalThis);

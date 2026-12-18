/* A small articulated, low-poly fox. The position is always supplied by a
   checkpoint or a location fix. There is no clock-driven route playback. */
(function(root) {
  'use strict';
  const ORANGE=[246,105,24], GOLD=[255,149,43], WHITE=[255,244,218],
        BROWN=[82,37,35], DARK=[45,27,42], PINK=[243,125,94];
  root.drawFox=function(ctx,x,y,size,heading,stride) {
    ctx.save(); ctx.translate(x,y);
    ctx.scale(size,size);
    ctx.fillStyle='#21294d55';
    ctx.beginPath(); ctx.ellipse(0,0,.51,.157,0,0,Math.PI*2); ctx.fill();
    const yaw=heading, c=Math.cos(yaw), s=Math.sin(yaw), faces=[];
    const translate=([a,b,d])=>{
      const z=d*c-a*s;
      return [a*c+d*s,z*.36-b*.933,z*.933+b*.36];
    };
    function face(vertices,color) {
      const [a,b,d]=vertices;
      const ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2];
      const vx=d[0]-a[0],vy=d[1]-a[1],vz=d[2]-a[2];
      let nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx;
      const norm=Math.hypot(nx,ny,nz)||1;
      const light=.84+.26*Math.max(-.6,(-nx*.4-ny*.85+nz*.33)*Math.sign(nz)/norm);
      const depth=vertices.reduce((sum,v)=>sum+v[2],0)/vertices.length;
      faces.push({vertices,depth,fill:'rgb('+color.map(n=>Math.min(255,Math.round(n*light))).join(',')+')'});
    }
    function oval(a,b,d,w,h,l,color,n=8,m=5) {
      let last;
      for(let j=0;j<=m;j++) {
        const lat=Math.PI*(j/m-.5),r=Math.cos(lat),row=[];
        for(let i=0;i<n;i++) {
          const lon=i/n*Math.PI*2;
          row.push(translate([a+w*r*Math.cos(lon),b+h*Math.sin(lat),d+l*r*Math.sin(lon)]));
        }
        if(last) for(let i=0;i<n;i++) {
          const k=(i+1)%n;
          face([row[i],row[k],last[k],last[i]],color);
        }
        last=row;
      }
    }
    const bob=Math.abs(stride)*.042;
    // White tip, swept brush and four alternating paws.
    let previous;
    for(const [a,b,d,r,tip] of [[0,.31,-.27,.12],[-.23,.38,-.53,.22],
      [-.44,.55,-.66,.26],[-.55,.74,-.70,.20],[-.6,.89,-.75,.145,1],[-.59,1.08,-.78,.008,1]]) {
      const ring=Array.from({length:8},(_,i)=>{
        const t=i*Math.PI/4;
        return translate([a+r*Math.cos(t),b+bob*.5+r*.4*Math.cos(t),d+r*Math.sin(t)+stride*.035]);
      });
      if(previous) for(let i=0;i<8;i++) {
        const k=(i+1)%8;
        face([previous[i],previous[k],ring[k],ring[i]],tip?WHITE:ORANGE);
      }
      previous=ring;
    }
    for (const dir of [-1,1]) for (const side of [-1,1]) {
      const kick=side*dir*stride, z=dir*.22+kick*.13;
      oval(.145*side,.22+.06*Math.max(0,kick),z,.09,.19,.095,BROWN,6,4);
      oval(.145*side,.086+.1*Math.max(0,kick),z+.025,.096,.076,.125,DARK,6,4);
    }
    oval(0,.49+bob,0,.294,.307,.44,ORANGE,10,6);
    oval(0,.53+bob,.28,.22,.26,.18,WHITE);
    const h=.98+bob;
    for(const side of [-1,1]) {
      const ear=[[.12,h+.25,.13],[.45,h+.11,.12],[.44,h+.12,-.15],[.16,h+.18,-.15],
        [.43,h+.62,-.018],[.213,h+.28,.143],[.40,h+.235,.133],[.41,h+.515,.038]].map(([a,b,d])=>translate([a*side,b,d]));
      for(let i=0;i<4;i++) face([ear[i],ear[(i+1)%4],ear[4]],i===0?BROWN:ORANGE);
      face([ear[5],ear[6],ear[7]],PINK);
    }
    oval(0,h,.14,.464,.416,.402,GOLD,14,9);
    for(const side of [-1,1]) {
      oval(side*.245,h-.12,.317,.231,.151,.184,WHITE,9,6);
      oval(side*.192,h+.043,.504,.044,.068,.036,DARK,8,5);
      oval(side*.18,h+.063,.537,.013,.017,.01,WHITE,5,4);
    }
    oval(0,h-.108,.486,.19,.132,.16,WHITE);
    oval(0,h-.04,.631,.083,.061,.053,DARK);
    faces.sort((a,b)=>a.depth-b.depth);
    ctx.lineJoin='round';ctx.lineWidth=.016;
    for(const {vertices,fill} of faces) {
      ctx.fillStyle=ctx.strokeStyle=fill;
      ctx.beginPath();
      for(const v of vertices) ctx.lineTo(v[0],v[1]);
      ctx.closePath();ctx.fill();ctx.stroke();
    }
    ctx.restore();
  };
})(globalThis);

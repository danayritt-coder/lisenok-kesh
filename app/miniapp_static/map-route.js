/* Local routing over the same directed edges as the bot. Floor coordinates
   are schematic. Positions use x to the right, z down on the floor plan. */
(function (root) {
  'use strict';
  const {points,edges} = root.LisenokPlan;
  const nodes = new Map(points.map(p => [p.id,p]));
  const outgoing = new Map(points.map(p => [p.id,[]]));
  for (const [from,to,cost,accessible] of edges) outgoing.get(from).push({to,cost,accessible});
  const stair = p => p?.kind !== 'stairs' ? '' : p.id.endsWith('-a') ? 'А' : p.id.endsWith('-b') ? 'Б' : 'В';
  const dist = (a,b) => Math.hypot(a.x-b.x,a.z-b.z);
  const mix = (a,b,t) => ({x:a.x+(b.x-a.x)*t,z:a.z+(b.z-a.z)*t,floor:a.floor});
  const title = p => {
    if (p.room) return /^\d+$/.test(p.room) ? 'Кабинет '+p.room : p.room;
    if (stair(p)) return 'Лестница '+stair(p);
    if (p.kind==='entrance') return 'Главный вход';
    if (p.id.endsWith('connector')) return 'Переход к залам';
    if (p.id.endsWith('center')) return 'Центр коридора';
    return 'Коридор у кабинета '+(outgoing.get(p.id).map(e=>nodes.get(e.to)).find(q=>q.room)?.room || '');
  };

  function checkpoint(text,appId,groupId) {
    if (typeof text!=='string' || text.length>2000) return;
    if (text.startsWith('LISENOK:NAV:1:')) return nodes.get(text.slice('LISENOK:NAV:1:'.length));
    let url;
    try { url = new URL(text); } catch { return; }
    if (!['https:','http:'].includes(url.protocol) || url.username || url.password ||
        !['vk.com','vk.ru','m.vk.com','m.vk.ru','vk.me','www.vk.com'].includes(url.hostname)) return;
    const match = url.pathname.match(/^\/app(\d+)(?:_-(\d+))?\/?$/);
    if (match && +match[1]===+appId && (!match[2] || +match[2]===+groupId)) {
      const ids = new URLSearchParams(url.hash.slice(1)).getAll('point');
      if (ids.length===1) return nodes.get(ids[0]);
    }
    const refs = url.searchParams.getAll('ref');
    if (['/club'+groupId,'/write-'+groupId].includes(url.pathname.replace(/\/$/,'')) &&
        refs.length===1 && refs[0].startsWith('qr_')) return nodes.get(refs[0].slice(3));
  }

  function path(start,end,accessible=false) {
    if (!nodes.has(start?.id) || !nodes.has(end?.id)) return [];
    const queue = [[0,start.id]], seen = new Map([[start.id,0]]), previous = new Map();
    while (queue.length) {
      queue.sort((a,b)=>a[0]-b[0] || (a[1]<b[1]?-1:1));
      const [cost,id] = queue.shift();
      if (cost!==seen.get(id)) continue;
      if (id===end.id) {
        const route = [];
        for (let cursor=id; cursor; cursor=previous.get(cursor)) route.unshift(nodes.get(cursor));
        return route;
      }
      for (const edge of outgoing.get(id)) {
        const next = cost+edge.cost;
        if ((accessible && !edge.accessible) || next >= (seen.get(edge.to)??Infinity)) continue;
        seen.set(edge.to,next);
        previous.set(edge.to,id);
        queue.push([next,edge.to]);
      }
    }
    return [];
  }

  // Group collinear edges. A landing after a floor change faces the corridor.
  function direction(a,b) {
    if (a.floor!==b.floor) return b.floor>a.floor ? 4 : 5;
    return a.x!==b.x ? (b.x>a.x?1:3) : (b.z>a.z?2:0);
  }
  function steps(route) {
    if (route.length<2) return [];
    const start=route[0], result=[];
    let heading = start.kind==='entrance' ? 0 : start.z>0 ? 0 : 2;
    if (start.room) heading=direction(start,route[1]);
    if (start.kind==='corridor') heading=start.id.endsWith('-connector') ? 0 : start.x<5.5 ? 1 : 3;
    for (let i=0;i<route.length-1;) {
      const a=route[i], dir=direction(a,route[i+1]);
      let j=i+1;
      while (j+1<route.length && direction(route[j],route[j+1])===dir) j++;
      const b=route[j], delta=(dir-heading+4)%4;
      const turn=['Прямо','Направо','Развернитесь','Налево'][delta];
      const symbol=['↑','→','↶','←','↗','↘'][dir>=4 ? dir : delta];
      let line, hint='';
      if (dir>=4) {
        line=(dir===4?'Вверх':'Вниз')+' по лестнице '+stair(a)+' на '+b.floor+'‑й этаж';
        hint='На площадке отсканируйте QR этажа.';
        if (stair(a)==='В') hint=b.floor===2
          ? 'Выйдите на площадку второго этажа спиной к лестнице.'
          : 'На первом этаже выйдите к переходу в учебный блок.';
        heading=2;
      } else {
        const facing=i===0 ? (stair(a) ? 'Встаньте спиной к двери лестницы. ' :
          a.id.endsWith('-connector') ? 'Встаньте спиной к главному входу. ' :
          a.id.includes('-wing-') ? 'Повернитесь к лестнице В. ' :
          a.kind==='corridor' ? 'Повернитесь к лестнице '+(heading===1?'Б':'А')+'. ' :
          a.room ? 'Встаньте спиной к двери. ' : 'Встаньте спиной ко входу. ') :
          (route[i-1].floor!==a.floor ? 'Выйдите с лестницы в коридор. ' : '');
        if (b.room) {
          line=title(b);
          line+=[' прямо по курсу',' справа',' позади',' слева'][delta];
          hint=facing+'Сверьте номер или название на двери.';
        } else {
          const next=route[j+1];
          const near=a.room ? ' в коридор' :
            next?.room && /^\d+$/.test(next.room) ? ' до кабинета '+next.room :
            stair(b) ? (stair(b)==='В' && dir===0?' по переходу':'')+' к лестнице '+stair(b) :
            b.z===0 && a.z===0 ? (b.floor===1 && next?.id.endsWith('-connector')?' до перехода напротив входа':' до центра коридора') :
            b.z===0 ? ' до главного коридора' : ' по переходу к залам';
          line=turn+near;
          const side=next?.room && direction(b,next)<4 ? (direction(b,next)-dir+4)%4 : -1;
          hint=facing+(side===1?'Дверь будет справа.':side===3?'Дверь будет слева.':
            (stair(b)?'Ориентир — дверь с буквой «'+stair(b)+'».':''));
          if(stair(b)==='В' && b.floor===1 && next?.floor===1 && dir===0) {
            hint=facing+'Оставайтесь на первом этаже.';
          }
        }
        heading=dir;
      }
      result.push({a,b,i,j,line,hint:hint.trim(),symbol,vertical:dir>=4});
      i=j;
    }
    return result;
  }

  // Closest point on the contiguous part of the path on the confirmed floor.
  // Never jump over a vertical transition, even if the floors overlap in XY.
  function nearest(point,route) {
    let best=null, length=0;
    for (let i=0;i<route.length;i++) {
      const a=route[i], b=route[i+1];
      if (a.floor!==point.floor) break;
      const segment=b && b.floor===point.floor ? dist(a,b) : 0;
      const t=segment ? Math.min(1,Math.max(0,
        ((point.x-a.x)*(b.x-a.x)+(point.z-a.z)*(b.z-a.z))/(segment*segment))) : 0;
      const pos=segment ? mix(a,b,t) : a, error=dist(pos,point);
      if (!best || error<best.error) best={pos,error,progress:length+t*segment,index:i+t};
      if (!segment) break;
      length+=segment;
    }
    return best;
  }
  root.FoxRoute={points,nodes,stair,title,checkpoint,path,steps,dist,mix,nearest};
  if (typeof module!=='undefined') module.exports=root.FoxRoute;
})(globalThis);

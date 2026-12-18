/* No network I/O. Only the two reference door positions can be kept on this
   device. The track is ephemeral and stays out of VK bridge and QR payloads. */
(function(root) {
  'use strict';
  const R=root.FoxRoute;
  const MAX_ACCURACY=6, FRESH_MS=12000, RAD=Math.PI/180;
  const side=p=>p?.id?.match(/^photo-v1-f[123]-stairs-([ab])$/)?.[1];
  function valid(p) {
    return p && Number.isFinite(p.lat) && Math.abs(p.lat)<85 &&
      Number.isFinite(p.lon) && Math.abs(p.lon)<=180 &&
      Number.isFinite(p.accuracy) && p.accuracy>0 && p.accuracy<=MAX_ACCURACY;
  }
  function offset(a,b) {
    const n=111195;
    return {east:(b.lon-a.lon)*n*Math.cos(a.lat*RAD),north:(b.lat-a.lat)*n};
  }
  function reference(pair) {
    if (!valid(pair?.a) || !valid(pair?.b)) return null;
    const {a,b}=pair, axis=offset(a,b), span=Math.hypot(axis.east,axis.north);
    if (span<Math.max(14,3*(a.accuracy+b.accuracy)) || span>105) return null;
    const left=R.nodes.get('photo-v1-f1-stairs-a').x;
    const right=R.nodes.get('photo-v1-f1-stairs-b').x;
    const scale=span/(right-left), uncertainty=Math.max(a.accuracy,b.accuracy);
    return {scale,uncertainty,project(fix,floor) {
      const d=offset(a,fix);
      // The positive z axis is a clockwise quarter-turn from the A -> B axis.
      return {x:left+(d.east*axis.east+d.north*axis.north)/span/scale,
              z:(d.east*axis.north-d.north*axis.east)/span/scale,floor};
    }};
  }

  // Reject isolated jumps, accumulate evidence over time, and use a tighter
  // recovery radius so a noisy fix at a doorway doesn't toggle the warning.
  function tracker(ref,start) {
    let last=null, lastTime=0, far=0, since=0, near=0, warned=false, verified=false;
    function interrupt() { far=near=0; last=null; }
    function sample(fix,route,now=Date.now()) {
      if (!valid(fix) || !Number.isFinite(fix.time) || now-fix.time>FRESH_MS || fix.time>now+1000) {
        interrupt(); return {status:'weak'};
      }
      if (fix.time<=lastTime) return {status:'old'};
      if (lastTime && fix.time-lastTime>FRESH_MS) interrupt();
      const p=ref.project(fix,start.floor);
      const margin=Math.hypot(fix.accuracy,ref.uncertainty);
      if (!verified && side(start) && R.dist(p,start)*ref.scale>margin+6) {
        return {status:'mismatch'};
      }
      if (last && R.dist(last,p)*ref.scale>margin+3.5*(fix.time-lastTime)/1000) {
        interrupt(); return {status:'weak'};
      }
      verified=true;
      lastTime=fix.time;
      last=p;
      const snap=R.nearest(p,route);
      const error=(snap?.error||0)*ref.scale;
      if (route.length>1 && error>Math.max(4,margin+2)) {
        if (!far++) since=fix.time;
        near=0;
        if (far>=3 && fix.time-since>=4000) warned=true;
      } else {
        far=0;
        if (error<=Math.max(2,margin*.7)) {
          if (++near>=2) warned=false;
        } else near=0;
      }
      const aligned=snap && error<=Math.max(1.6,margin*.7) && !warned;
      return {status:warned?'away':'tracking',point:aligned?snap.pos:p,
              snap,aligned,accuracy:Math.ceil(fix.accuracy)};
    }
    return {sample,interrupt};
  }

  function controller({key,change}) {
    let device;
    try { device=navigator.geolocation; } catch { /* The embedding client can forbid geolocation. */ }
    let pair=null;
    try { pair=JSON.parse(localStorage.getItem(key)); } catch {}
    if (!reference(pair)) pair=null;
    let current,route=[],watch=null,timer,stabilityTimer,signalTimer,sequence=0,calibrating=false,first=null,
        follow=null,enabled=false,suspended=false,fixes=[],sessionOnly=false;
    const report=(status,message,extra={})=>change({status,message,enabled,
      calibrated:!!pair,calibrating:!!first || calibrating,available:!!device?.watchPosition,...extra});
    function cancel() {
      sequence++;
      clearTimeout(timer);
      clearTimeout(stabilityTimer);
      clearTimeout(signalTimer);signalTimer=null;
      if (watch!==null) device.clearWatch(watch);
      watch=null;
      follow?.interrupt();
    }
    function stop(msg='Геолокация выключена. Место отмечено по последнему QR.') {
      cancel(); enabled=calibrating=false; first=follow=null;
      report('off',msg);
    }
    function reset() {
      try { localStorage.removeItem(key); } catch {
        if (!sessionOnly) return stop('Хранилище недоступно. Удалите данные мини-приложения в настройках VK.');
      }
      pair=null; sessionOnly=false;
      stop('Привязка удалена с устройства. Для ведения нужны QR двух лестниц.');
    }
    function monitorError(error) {
      if (error.code===1) {
        stop('Нет доступа к геолокации. Разрешите его для VK в настройках телефона или сверяйтесь по QR.');
      } else {
        clearTimeout(stabilityTimer);fixes=[];
        follow?.interrupt();
        report('weak','Сигнал недоступен. Движение и предупреждения на паузе. Уточните место по QR.');
      }
    }
    function onError(error) {
      // Some providers emit POSITION_UNAVAILABLE immediately before replacing
      // a fix. Coalesce only that transient signal, never denial or timeout.
      if(error.code!==2) return monitorError(error);
      if(signalTimer!=null) return;
      signalTimer=setTimeout(()=>{
        signalTimer=null;monitorError(error);
      },300);
    }
    function armDeadline() {
      clearTimeout(timer);
      timer=setTimeout(()=>{
        if (calibrating) {
          cancel(); calibrating=false; enabled=false;
          report('weak','Нет точного замера у двери. Останьтесь рядом и повторите привязку.');
        } else monitorError({code:3});
      },calibrating ? 25000 : FRESH_MS);
    }
    function collect(fix) {
      if (!valid(fix) || fix.time<Date.now()-5000 || fix.time>Date.now()+1000) {
        clearTimeout(stabilityTimer);fixes=[];
        report('weak','Для привязки нужна точность до '+MAX_ACCURACY+' м. Подождите у двери.');
        return;
      }
      if (fixes.length && fixes.at(-1).time>=fix.time) return;
      fixes.push(fix);
      fixes=fixes.slice(-3);
      clearTimeout(stabilityTimer);
      if (fix.accuracy>2 && fixes.length<3) {
        // A stationary phone may supply only one fix. Never fabricate additional readings.
        stabilityTimer=setTimeout(()=>{if(Date.now()-fix.time<9000)saveAnchor(fix);},3800);
        report('locating','Проверяем точность. Не отходите от двери.');
        return;
      }
      saveAnchor(fix);
    }
    function saveAnchor(fix) {
      const stable=fixes.filter(f=>{
        const d=offset(fix,f);
        return Math.hypot(d.east,d.north)<=Math.max(3,fix.accuracy);
      });
      if (stable.length!==fixes.length) {
        report('weak','Координаты скачут. Подождите у двери до устойчивого сигнала.');
        return;
      }
      const average=field=>stable.reduce((sum,p)=>sum+p[field],0)/stable.length;
      const anchor={lat:average('lat'),lon:average('lon'),accuracy:Math.max(...stable.map(f=>f.accuracy))};
      cancel(); calibrating=false;
      if (!first) {
        first={which:side(current),floor:current.floor,anchor,at:Date.now()};
        promptNext();
        return;
      }
      const candidate={[first.which]:first.anchor,[side(current)]:anchor};
      if (!reference(candidate)) {
        first=null;
        stop('Замеры у дверей слишком близки или неточны. Повторите привязку с первой лестницы.');
        return;
      }
      first=null;
      pair=candidate;
      try { localStorage.setItem(key,JSON.stringify(pair)); } catch {sessionOnly=true;}
      begin();
    }
    function promptNext() {
      const next=first.which==='a'?'Б':'А';
      const target=R.nodes.get('photo-v1-f'+first.floor+'-stairs-'+(first.which==='a'?'b':'a'));
      report('second','Первая точка сохранена. У лестницы '+next+' на '+first.floor+'-м этаже нажмите «Новый QR».',{target});
    }
    function begin() {
      cancel();
      if (!device?.watchPosition) return stop('В этом окне геолокация недоступна. Сканируйте QR у лестниц для обновления места.');
      if (first && Date.now()-first.at>600000) first=null;
      if (first && (first.which===side(current) || first.floor!==current.floor || !side(current))) {
        enabled=true;
        return promptNext();
      }
      if (!pair && !side(current)) {
        enabled=false;
        return report('off','Для привязки отсканируйте QR у лестницы А или Б.');
      }
      enabled=true;
      calibrating=!pair;
      if (!follow && pair) follow=tracker(reference(pair),current);
      fixes=[];
      report('locating',calibrating?'Определяем координаты. Оставайтесь у двери.':'Уточняем положение телефона…');
      const ticket=sequence;
      armDeadline();
      try {
        watch=device.watchPosition(pos=>{
          if (ticket!==sequence || document.hidden) return;
          clearTimeout(signalTimer);signalTimer=null;
          const fix={lat:pos.coords.latitude,lon:pos.coords.longitude,
                     accuracy:pos.coords.accuracy,time:pos.timestamp};
          if (calibrating) return collect(fix);
          const data=follow.sample(fix,route);
          if (data.status==='old') return;
          if (data.status==='mismatch') return stop('Координаты не совпали с QR. Проверьте точку или повторите привязку.');
          if (data.status==='weak') {
            report('weak','Слабый сигнал. Движение и предупреждения на паузе. Сверьтесь по QR.');
            return;
          }
          armDeadline();
          report(data.status,'Точность телефона ±'+data.accuracy+' м'+(sessionOnly?' · привязка до закрытия':''),data);
        },e=>{ if (ticket===sequence) onError(e); },
        {enableHighAccuracy:true,maximumAge:0,timeout:15000});
      } catch { monitorError({code:1}); }
    }
    function setPoint(point,newRoute) {
      current=point; route=newRoute; follow=null;
      if (!device?.watchPosition) return stop('Здесь геолокация недоступна. Сканируйте QR у лестниц для обновления места.');
      if (enabled || first) begin();
      else report('off',pair?'Привязка есть. Координаты остаются на устройстве.':
        'У двери с этим QR разрешите геолокацию. Затем отсканируйте QR другой лестницы на том же этаже. На телефоне сохранятся две точки.');
    }
    function setPath(newRoute) {
      route=newRoute;
      if (follow && enabled) begin();
    }
    function pause() {
      if (!enabled || suspended) return;
      suspended=true;
      cancel(); report('paused','Ведение приостановлено.');
    }
    function resume() {
      if (!suspended) return;
      suspended=false;
      if (enabled && !document.hidden) begin();
    }
    document.addEventListener('visibilitychange',()=>document.hidden?pause():resume());
    window.addEventListener('pagehide',pause);
    window.addEventListener('pageshow',resume);
    return {begin,stop,reset,setPoint,setPath};
  }
  root.FoxGeo={reference,tracker,controller,side,MAX_ACCURACY};
  if (typeof module!=='undefined') module.exports=root.FoxGeo;
})(globalThis);

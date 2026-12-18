(function(root) {
  'use strict';
  function create({fragment,appId,groupId}) {
    const $=id=>document.getElementById(id),R=root.FoxRoute;
    const dest=$('destination'), panel=$('mapPanel'), origin=$('mapOrigin');
    const floors=[...panel.querySelectorAll('[data-floor]')];
    const scene=root.FoxView.create($('model'),choose);
    const geo=root.FoxGeo.controller({key:'kesh-photo-v1-doors-'+appId+'-'+groupId,change:locationUpdate});
    const back=$('back'), actions=$('scan').parentElement, backText=back.textContent;
    const choice=R.nodes.get(fragment.get('to'));
    let end=choice?.room ? choice : null;
    const accessible=fragment.get('accessible')==='1';
    let point=null, start, level, route=[], steps=[], step=0, fix=false, away=false, weak=false;
    let active=false, lastCode='', lastState=null;
    dest.add(new Option('Выберите место',''));
    const destinations=R.points.filter(p=>p.room);
    for (const level of [0,1,2,3]) {
      const group=document.createElement('optgroup');
      group.label=level ? level+' этаж' : 'Столовая и залы';
      const entries=destinations.filter(p=>(/^\d+$/.test(p.room)?p.floor:0)===level);
      for(const p of entries.sort((a,b)=>a.floor-b.floor || a.room.localeCompare(b.room,'ru'))) {
        group.append(new Option(R.title(p)+' · '+p.floor+' эт.',p.id));
      }
      dest.append(group);
    }
    function render(animate=false) {
      if(!active)return;
      const seen=level!==point.floor;
      const label=R.title(start)+' · '+start.floor+' этаж';
      const text=fix?(weak?'Последний замер':'Геолокация')+' · '+start.floor+' этаж':'QR · '+label;
      if(origin.textContent!==text) origin.textContent=text;
      const goal=end ? R.title(end)+', '+end.floor+' этаж' : '';
      // Temporarily guide to the opposite reference door. Keep the chosen room
      // so the intended route returns on success or cancellation.
      const calibrating=lastState?.status==='second';
      const target=calibrating?lastState.target:end;
      const shownRoute=calibrating?R.path(start,target,accessible):route;
      const canvasLabel=level+' этаж. '+(seen?'Просмотр. ':'')+'Последний QR — '+label+
        (target?'. Цель — '+R.title(target)+', '+target.floor+' этаж':'');
      $('model').setAttribute('aria-label',canvasLabel);
      $('model').dataset.level=level;
      for(const b of floors)b.setAttribute('aria-pressed',String(+b.dataset.floor===level));
      $('gesture').textContent=seen?'Просмотр этажа · прицел вернёт к вашей точке':
        'Вращайте карту пальцем или нажмите на метку';
      scene.set({floor:level,point,start,route:shownRoute,end:target,away},animate);
      $('offRoute').hidden=!away;
      let info=steps[step] || {symbol:'↗',line:'Куда идём?',hint:'Лисёнок отмечает ваше место. Выберите кабинет, столовую или зал на карте или в списке.'};
      if(end && !route.length) info={symbol:'!',line:'Нет пути без лестниц',hint:'На схеме нет доступного перехода. Выберите место в своём блоке на этом этаже.'};
      if(route.length===1) info={symbol:'✓',line:'Вы у цели',hint:'Точка QR совпадает с выбранным местом.'};
      if(fix && end && !away && !weak && point.floor===end.floor && R.dist(point,end)<.6) {
        info={symbol:'◎',line:'Рядом с целью',hint:goal+'. Сверьте название на двери.'};
      }
      if(away) info={symbol:'!',line:'Путь от последнего QR',hint:goal};
      if(seen && !away) {
        info=steps.find(s=>s.a.floor===level) || {symbol:'◎',line:'Просмотр · '+level+' этаж',hint:'На этом этаже нет участка маршрута.'};
      }
      if(weak && !away && fix) info={symbol:'!',line:'Положение не обновляется',hint:'На карте последний замер. Отсканируйте ближайший QR.'};
      if(calibrating) info={symbol:'◎',line:'Нужен второй QR',hint:lastState.message};
      if(lastState?.calibrating && lastState.status==='locating') info={symbol:'◎',line:'Привязка карты',hint:lastState.message};
      if(!weak && fix && !away && !seen && step===0 && info.hint.startsWith('Встаньте') && R.dist(start,point)>.8) {
        info={...info,line:'Продолжайте по синей линии',hint:info.hint.split('. ').slice(1).join('. ')};
      }
      for(const [id,value] of [['turn',info.symbol],['direction',info.line],['detail',info.hint]]) {
        if($(id).textContent!==value) $(id).textContent=value;
      }
      for(const [i,li] of [...$('stepList').children].entries()) {
        if(i===step && !away)li.setAttribute('aria-current','step');else li.removeAttribute('aria-current');
      }
    }
    function build() {
      route=R.path(start,end,accessible);
      steps=R.steps(route);step=0;away=false;
      $('wholePath').hidden=!steps.length;
      $('wholePath').open=false;
      $('stepList').replaceChildren(...steps.map(s=>{
        const item=document.createElement('li');
        item.textContent=s.a.floor+' эт. · '+s.line+'. '+s.hint;
        return item;
      }));
      dest.value=end?.id||'';
      scene.reset(start);
    }
    function choose(room) {
      if(lastState?.status==='second')return;
      end=room?.room?room:null;
      level=start.floor;
      build();
      geo.setPath(route);
      render();
    }
    function locationUpdate(state) {
      lastState=state;
      const {status,calibrated,enabled,message,calibrating}=state;
      const button=$('locate');
      button.hidden=!state.available;
      panel.toggleAttribute('data-next',status==='second');
      if(status==='second') {
        level=start.floor;
        if(!dest.querySelector('[value="anchor"]'))dest.add(new Option('Привязка · '+R.title(state.target),'anchor'));
        dest.value='anchor';
        dest.disabled=true;
      } else if(dest.disabled) {
        dest.querySelector('[value="anchor"]')?.remove();
        dest.value=end?.id||'';
        dest.disabled=false;
      }
      button.textContent=enabled ? (calibrating?'Отменить привязку':'Выключить геолокацию') :
        calibrated?'Включить геолокацию':calibrating?'Повторить замер':
        root.FoxGeo.side(start)?'Привязать карту по двум QR':'Начать привязку';
      button.setAttribute('aria-pressed',String(enabled));
      $('forget').hidden=!calibrated || enabled;
      const note=$('geoMessage');
      note.hidden=calibrating && (status==='second' || status==='locating');
      if(note.textContent!==message)note.textContent=message;
      note.dataset.state=status;
      if(!start)return;
      if(state.point) {
        if(status==='away' && !away)level=start.floor;
        away=status==='away';
        point=state.point;fix=true;weak=false;
        if(!away && state.aligned && state.snap && steps.length) {
          const index=state.snap.index;
          const i=steps.findIndex(s=>s.vertical || s.j>index+.08);
          step=i<0 ? steps.length-1 : i;
        }
      } else if(status==='weak' || status==='paused') {
        weak=true;away=false;
      } else if(status==='off' || status==='second') {
        point=start;away=weak=fix=false;step=0;
      }
      render(!!state.point);
    }
    function close() {
      active=false;geo.stop();scene.hide();
      document.body.classList.remove('mapping');panel.hidden=true;
      $('scanStatus').hidden=false;
      actions.setAttribute('aria-labelledby','heading');
      document.querySelector('.scan-panel').append(actions);
      $('chatSection').append(back);back.textContent=backText;
      lastCode='';
    }
    function open(text,repeat=false) {
      const node=R.checkpoint(text,appId,groupId);
      if(!node) { if(active)close(); return false; }
      if(active && repeat && lastCode===text) return true;
      lastCode=text;
      active=true;start=point=node;level=node.floor;
      away=fix=weak=false;
      panel.hidden=false;document.body.classList.add('mapping');
      $('mapActions').append(actions);actions.append(back);
      back.classList.remove('primary-chat');back.textContent='Чат бота';
      actions.setAttribute('aria-labelledby','mapOrigin');
      build();geo.setPoint(start,route);render();
      window.scrollTo(0,0);origin.focus({preventScroll:true});
      return true;
    }
    dest.onchange=()=>choose(R.nodes.get(dest.value));
    for(const button of floors)button.onclick=()=>{
      level=+button.dataset.floor;scene.reset();render();
    };
    $('homeView').onclick=()=>{level=point.floor;scene.reset();render();};
    $('enlarge').onclick=()=>scene.magnify(1.25);
    $('shrink').onclick=()=>scene.magnify(.8);
    $('locate').onclick=()=>lastState.enabled?geo.stop():geo.begin();
    $('forget').onclick=()=>geo.reset();
    return {get active(){return active;},open,close};
  }
  root.FoxMap={create};
})(globalThis);

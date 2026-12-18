'use strict';
function enableTiltReflection(bridge) {
  if (!window.isSecureContext) return;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const style = document.documentElement.style;
  let neutral = null;
  let frame = 0;
  let x = 50;
  let y = 35;
  const start = 'VKWebAppAccelerometerStart', stop = 'VKWebAppAccelerometerStop';
  const supports = bridge?.supportsAsync || bridge?.supports;
  const nativeAvailable = Promise.resolve().then(async () => Boolean(
    bridge?.subscribe && bridge?.unsubscribe && supports &&
    await supports.call(bridge, start) && await supports.call(bridge, stop)
  )).catch(() => false);
  let running = false, visible = true, nativeQueue = Promise.resolve();
  const wantsMotion = () => visible && !document.hidden && !reducedMotion.matches;

  function onTilt({beta, gamma}) {
    if (!Number.isFinite(beta) || !Number.isFinite(gamma)) return;
    const angle = window.screen.orientation?.angle ?? window.orientation ?? 0;
    if (!neutral || neutral.angle !== angle) neutral = {beta, gamma, angle};
    const radians = angle * Math.PI / 180;
    const roll = gamma - neutral.gamma;
    const pitch = ((beta - neutral.beta + 540) % 360) - 180;
    const dx = roll * Math.cos(radians) + pitch * Math.sin(radians);
    const dy = pitch * Math.cos(radians) - roll * Math.sin(radians);
    x = 50 + Math.max(-28, Math.min(28, dx));
    y = 35 + Math.max(-22, Math.min(22, dy));
    if (!frame) frame = requestAnimationFrame(() => {
      style.setProperty('--shine-x', x.toFixed(1) + '%');
      style.setProperty('--shine-y', y.toFixed(1) + '%');
      frame = 0;
    });
  }

  function onAcceleration({detail}) {
    if (detail?.type !== 'VKWebAppAccelerometerChanged' || !wantsMotion()) return;
    const data = detail.data || {};
    const [x,y,z] = [data.x,data.y,data.z].map(value =>
      typeof value === 'string' && value.trim() ? Number(value) : value
    );
    if (![x, y, z].every(Number.isFinite) || Math.hypot(x, y, z) < 0.01) return;
    // Both g and m/s² give the same projection once converted to angles.
    const degrees = 180 / Math.PI;
    window.removeEventListener('deviceorientation', onTilt);
    onTilt({gamma:Math.atan2(x, Math.hypot(y, z)) * degrees,
      beta:Math.atan2(y, Math.hypot(x, z)) * degrees});
  }

  async function syncNative() {
    if (!await nativeAvailable || running === wantsMotion()) return;
    if (wantsMotion()) {
      bridge.subscribe(onAcceleration);
      try {
        await bridge.send(start);
        running = true;
      } catch {
        bridge.unsubscribe(onAcceleration);
      }
    } else {
      bridge.unsubscribe(onAcceleration);
      running = false;
      await bridge.send(stop);
    }
  }

  function syncMotion() {
    window.removeEventListener('deviceorientation', onTilt);
    cancelAnimationFrame(frame);
    frame = 0;
    neutral = null;
    style.removeProperty('--shine-x');
    style.removeProperty('--shine-y');
    if (wantsMotion() && window.DeviceOrientationEvent) {
      window.addEventListener('deviceorientation', onTilt, {passive: true});
    }
    nativeQueue = nativeQueue.then(syncNative).catch(() => {});
  }
  if (reducedMotion.addEventListener) reducedMotion.addEventListener('change', syncMotion);
  else reducedMotion.addListener(syncMotion);
  document.addEventListener('visibilitychange', syncMotion);
  window.addEventListener('pagehide', () => { visible = false; syncMotion(); });
  window.addEventListener('pageshow', () => { visible = true; syncMotion(); });
  syncMotion();
}

(async()=>{
  const $=id=>document.getElementById(id),config=window.LISENOK_CONFIG||{},bridge=window.vkBridge;
  function launchParams(){
    let hash=location.hash.slice(1);
    // VK can escape the whole hash from an open_app keyboard button.
    if(!hash.includes('=')){
      try{hash=decodeURIComponent(hash);}catch{return new URLSearchParams();}
    }
    return new URLSearchParams(hash);
  }
  const fragment=launchParams(),returnToChat=fragment.get('return')==='chat';
  const chatLink=window.LisenokScanner?.chatLink(config.groupId);
  const back=$('back'),scan=$('scan'),retry=$('retry'),chatSection=$('chatSection');
  if(chatLink){
    back.href=chatLink;
    back.target='_blank';
    back.rel='noopener';
    back.hidden=false;
  }
  function show(text,error=false){$('scanStatus').hidden=false;$('scanStatus').textContent=text;$('scanStatus').classList.toggle('error',error);}
  const appId=new URLSearchParams(location.search).get('vk_app_id');
  const point=fragment.get('point');
  let map, mapUnavailable=false;
  function openMap(text,repeat){
    try{
      if(!map)map=window.FoxMap.create({fragment,appId,groupId:config.groupId});
      mapUnavailable=false;
      return map.open(text,repeat);
    }catch{
      // An unavailable canvas must not stop QR delivery or dismiss the mini app.
      mapUnavailable=true;
      if(map?.active)map.close();
      return false;
    }
  }
  if(!appId){
    enableTiltReflection();
    if(point && openMap('LISENOK:NAV:1:'+point)){
      scan.hidden=true;
      show('Просмотр карты. Сканер доступен в VK.');
      return;
    }
    show('Это предпросмотр. Для сканирования откройте мини-приложение в VK.');
    return;
  }
  if(!bridge||!window.LisenokScanner){show('Не удалось загрузить сканер VK. Проверьте интернет и откройте мини-приложение в VK.',true);return;}
  let scanner;
  function update(state){
    const sent=state.value==='sent';
    document.querySelector('.scan-panel').dataset.state=state.value;
    const canRetry=state.value==='error'&&state.pending;
    scan.disabled=state.value==='sending'||state.value==='scanning';
    if(map?.active){
      scan.textContent='Новый QR';
      retry.hidden=!canRetry;
      if(sent)show('');
      if(state.value==='sending')show('Передаём точку боту через VK…');
      if(state.value==='scanning')show('Наведите камеру на QR у вашей точки.');
      if(state.value==='error')show(state.detail,true);
      return;
    }
    scan.classList.toggle('secondary',sent||canRetry);
    scan.textContent=sent||canRetry?'Сканировать ещё':'Сканировать QR';
    retry.hidden=!canRetry;
    $('finder').hidden=sent||canRetry;
    $('scanHint').hidden=sent||canRetry;
    $('heading').textContent=sent?'VK принял QR-код':canRetry?'Повторная отправка':'3D-навигация';
    back.classList.toggle('primary-chat',sent);
    chatSection.hidden=sent;
    if(sent)scan.before(back);
    else if(back.parentElement!==chatSection)chatSection.append(back);
    if(state.value==='sending')show('Передаём точку боту через VK…');
    if(state.value==='scanning')show('Наведите камеру на QR у вашей точки.');
    if(sent){
      show(mapUnavailable
        ?'Не удалось загрузить 3D-карту. Закройте мини-приложение и откройте его снова. QR уже передан через VK.'
        :'На учебной карте нет этой точки. Отсканируйте QR у лестницы А или Б.');
      back.focus();
    }
    if(state.value==='error')show(state.detail,true);
  }
  try{
    await Promise.race([bridge.send('VKWebAppInit'),new Promise((_,reject)=>setTimeout(()=>reject(Error('VK init timeout')),8000))]);
    enableTiltReflection(bridge);
    let storage;
    try{storage=window.sessionStorage;}catch{/* VK WebView may disable persistent storage. */}
    scanner=window.LisenokScanner.createScanner({bridge,groupId:config.groupId,storage,onState:update,onCode:openMap});
    if(returnToChat){
      back.textContent='Вернуться в чат бота';
      back.onclick=async event=>{
        event.preventDefault();
        try{await bridge.send('VKWebAppClose',{status:'success'});}
        catch{show('Закройте сканер крестиком: под ним останется чат, из которого вы его открыли.');}
      };
    }
    if(fragment.has('setup')){
      $('setup').hidden=false;
      $('connect').onclick=async()=>{
        $('connect').disabled=true;
        $('setupStatus').classList.remove('error');
        $('setupStatus').textContent='Выберите в окне VK сообщество вашего бота «Лисёнок КЭШ».';
        try{
          await window.LisenokScanner.addToCommunity(bridge,config.groupId);
          $('setupStatus').textContent='VK подтвердил добавление приложения в нужное сообщество. Теперь повторите передачу QR. Доставку маршрута проверяем по сообщению бота.';
        }catch(error){$('setupStatus').classList.add('error');$('setupStatus').textContent=error.message;}
        finally{$('connect').disabled=false;}
      };
    }
    scan.onclick=()=>scanner.scan();retry.onclick=()=>scanner.retry();
    window.addEventListener('hashchange',()=>{
      const points=launchParams().getAll('point');
      if(points.length===1 && /^[A-Za-z0-9_-]{1,80}$/.test(points[0]))scanner.sendCode('LISENOK:NAV:1:'+points[0]);
    });
    if(point&&/^[A-Za-z0-9_-]{1,80}$/.test(point)){
      await scanner.sendCode('LISENOK:NAV:1:'+point);
    }else if(scanner.hasPending()){
      update({value:'error',pending:true,detail:'В прошлый раз VK не подтвердил передачу точки. Нажмите «Повторить передачу».'});
    }else{
      scan.disabled=false;
      show('');
    }
  }catch{show('Откройте это мини-приложение внутри VK. Обычная страница браузера не подключена к боту.',true);}
})();

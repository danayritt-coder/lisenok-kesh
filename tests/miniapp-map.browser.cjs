// Called from the local-only scanner browser suite with its VK transport stub.
const assert=require('node:assert/strict');
const path=require('node:path');
module.exports=async function testMap(page,origin) {
  const shot=async label=>{
    if(process.env.MAP_SHOTS)await page.screenshot({path:path.join(process.env.MAP_SHOTS,label+'.png'),fullPage:true});
  };
  const button=id=>page.locator('#'+id);
  const text=id=>button(id).textContent();
  const scan=async id=>{
    await page.evaluate(id=>{window.testCode='https://vk.com/app123_-54321#point=photo-v1-'+id;},id);
    await button('scan').click();
    await page.waitForFunction(()=>!document.querySelector('#scan').disabled);
  };
  await page.addInitScript(()=>{
    const watchers=new Map();
    let number=0,time=Date.now()-4000;
    Object.defineProperty(navigator,'geolocation',{value:{
      watchPosition(ok,fail,options){watchers.set(++number,{ok,fail,options});return number;},
      clearWatch(i){watchers.delete(i);}
    }});
    window.watching=()=>watchers.size;
    window.reading=(x,z=0,accuracy=1.5,delta=250)=>{
      time=Math.max(Date.now()-4800,time+delta);
      const latitude=55-z/111195;
      const longitude=37+x/(111195*Math.cos(55*Math.PI/180));
      for(const watcher of [...watchers.values()])watcher.ok({coords:{latitude,longitude,accuracy},timestamp:time});
    };
    window.deny=()=>{for(const watcher of [...watchers.values()])watcher.fail({code:1});};
    window.dropSignal=()=>{for(const watcher of [...watchers.values()])watcher.fail({code:2});};
  });
  const fix=async (...args)=>page.evaluate(args=>window.reading(...args),args);
  const watching=()=>page.evaluate(()=>window.watching());
  await page.emulateMedia({reducedMotion:'no-preference'});
  const stayedOpen=async()=>assert.equal(await page.evaluate(()=>
    window.attempts.some(a=>a.method==='VKWebAppClose')),false);
  await page.goto(origin+'/?vk_app_id=123&vk_ts=6#scan&return=chat');
  for(const floor of [1,2,3]){
    for(const side of ['a','b']){
      await scan('f'+floor+'-stairs-'+side);
      assert.equal(await button('mapPanel').isVisible(),true);
      assert.ok((await text('mapOrigin')).includes((side==='a'?'А':'Б')+' · '+floor+' этаж'));
      assert.equal(await button('destination').inputValue(),'');
      await stayedOpen();
    }
  }
  await button('destination').selectOption('photo-v1-room-309');
  assert.match(await text('stepList'),/309/);
  await stayedOpen();
  for(const [id,title] of [['entry','Главный вход · 1'],['canteen','Столовая · 1'],
                          ['f1-hall-stairs','Лестница В · 1'],['f2-hall-stairs','Лестница В · 2']]){
    await scan(id);
    assert.ok((await text('mapOrigin')).includes(title));
    assert.equal(await button('destination').inputValue(),'photo-v1-room-309');
    assert.match(await text('stepList'),/309/);
    if(id==='f2-hall-stairs')assert.match(await text('direction'),/Вниз по лестнице\sВ/);
    await stayedOpen();
  }
  await button('destination').selectOption('photo-v1-canteen');
  await scan('canteen');
  assert.equal(await text('direction'),'Вы у цели');
  assert.equal(await button('wholePath').isVisible(),false);
  await scan('f1-stairs-a');
  assert.equal(await button('destination').locator('option').count(),40);
  assert.equal(await button('destination').locator('option').nth(1).getAttribute('value'),'photo-v1-canteen');
  await button('destination').selectOption('photo-v1-canteen');
  assert.match(await text('stepList'),/Столовая справа/);
  assert.doesNotMatch(await text('stepList'),/Вверх|Вниз/);
  await shot('first-canteen');
  await button('destination').selectOption('photo-v1-room-116');
  assert.match(await text('stepList'),/Налево до кабинета 116/);
  assert.doesNotMatch(await text('stepList'),/Вверх|Вниз/);
  await shot('first-116');
  await button('destination').selectOption('photo-v1-gym');
  assert.match(await text('stepList'),/лестнице\sВ на 2/);
  await shot('first-gym');
  await stayedOpen();
  await page.goto(origin+'/?vk_app_id=123&vk_ts=7#scan%26return%3Dchat%26to%3Dphoto-v1-room-205');
  await scan('f2-stairs-a');
  assert.match(await text('direction'),/205/);
  await stayedOpen();
  await page.goto(origin+'/?vk_app_id=123&vk_ts=8#scan&return=chat');
  await page.evaluate(()=>{window.FoxMap=undefined;});
  await scan('f1-stairs-a');
  assert.match(await text('scanStatus'),/Не удалось загрузить 3D-карту/);
  await stayedOpen();
  console.log('PASS: all ten QR starts, encoded chat launch, missing renderer. No automatic close.');
  await page.goto(origin+'/?vk_app_id=123#scan&return=chat&to=photo-v1-room-205');
  await scan('f2-stairs-a');
  assert.equal(await button('mapPanel').isVisible(),true);
  assert.match(await text('mapOrigin'),/А · 2 этаж/);
  assert.match(await text('direction'),/Налево до кабинета 205/);
  assert.equal(await page.evaluate(()=>document.activeElement.id),'mapOrigin');
  assert.equal(await page.evaluate(()=>window.attempts.some(a=>a.method==='VKWebAppClose')),false);
  assert.equal(await watching(),0);
  await shot('map');
  await button('model').focus();
  const state=()=>page.evaluate(()=>document.getElementById('model').toDataURL().slice(-800));
  let before=await state();
  await page.keyboard.press('ArrowRight');
  assert.notEqual(await state(),before);
  await button('homeView').click();
  assert.equal(await state(),before);
  await button('enlarge').click();
  assert.notEqual(await state(),before);
  await button('shrink').click();
  await page.locator('[data-floor="1"]').click();
  assert.match(await text('direction'),/Просмотр/);
  await button('homeView').click();
  await button('wholePath').locator('summary').click();
  assert.match(await text('stepList'),/205/);
  await button('wholePath').locator('summary').click();
  await button('destination').selectOption('photo-v1-room-303');
  assert.match(await text('direction'),/лестнице\sА на 3/);
  await shot('stairs');
  await button('destination').selectOption('photo-v1-room-201');
  await button('locate').click();
  assert.equal(await watching(),1);
  await fix(0,0,33);
  assert.match(await text('geoMessage'),/точность/);
  await fix(0);
  assert.equal(await watching(),0);
  assert.match(await text('geoMessage'),/лестницы Б на 2/);
  assert.match(await text('direction'),/второй QR/);
  assert.equal(await button('destination').inputValue(),'anchor');
  assert.match(await button('model').getAttribute('aria-label'),/Цель — Лестница Б/);
  await shot('second');
  await scan('f2-stairs-a');
  assert.equal(await watching(),0);
  await scan('f1-stairs-b');
  assert.equal(await watching(),0);
  await scan('f2-stairs-b');
  assert.equal(await watching(),1);
  await fix(33);
  assert.equal(await watching(),1);
  assert.equal(await button('destination').inputValue(),'photo-v1-room-201');
  await fix(33);
  await fix(31);
  assert.match(await text('mapOrigin'),/Геолокация/);
  const record=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('kesh-photo-v1-doors-123-54321')));
  assert.deepEqual(Object.keys(await record()).sort(),['a','b']);
  await page.waitForTimeout(500);
  await shot('follow');
  await fix(31,13,35);
  assert.match(await text('direction'),/не обновляется/);
  assert.equal(await button('offRoute').isVisible(),false);
  await fix(30,8,1.5,100);
  await page.evaluate(()=>window.dropSignal());
  await fix(30,8,1.5,2000);
  assert.equal(await button('offRoute').isVisible(),false);
  await fix(30,8,1.5,2000);
  assert.equal(await button('offRoute').isVisible(),true);
  await page.waitForTimeout(1100);
  await shot('deviation');
  await page.evaluate(()=>window.dropSignal());
  await page.locator('#geoMessage[data-state="weak"]').waitFor();
  assert.equal(await button('offRoute').isVisible(),false);
  await button('locate').click();
  assert.equal(await watching(),0);
  assert.equal(await button('offRoute').isVisible(),false);
  await button('forget').click();
  assert.equal(await record(),null);
  await button('locate').click();
  await page.evaluate(()=>window.deny());
  assert.equal(await watching(),0);
  assert.match(await text('geoMessage'),/Нет доступа/);
  await page.evaluate(()=>{window.failPayload=true;});
  await scan('f1-stairs-a');
  assert.equal(await button('retry').isVisible(),true);
  assert.equal(await button('mapPanel').isVisible(),true);
  await button('destination').selectOption('photo-v1-gym');
  await page.evaluate(()=>{window.failPayload=false;});
  await button('retry').click();
  assert.equal(await button('destination').inputValue(),'photo-v1-gym');
  assert.equal(await button('retry').isVisible(),false);
  assert.equal(await page.evaluate(()=>window.attempts.filter(a=>a.method==='VKWebAppSendPayload')
    .every(a=>Object.keys(a.data.payload).sort().join(',')==='action,code_data,request_id,v')),true);
  await button('wholePath').locator('summary').click();
  assert.match(await text('stepList'),/лестнице\sВ/);
  await shot('halls');
  await button('back').click();
  assert.match(await text('scanStatus'),/Закройте сканер/);
  await page.goto(origin+'/?vk_app_id=123&vk_ts=2#point=photo-v1-f3-stairs-b');
  assert.equal(await button('destination').inputValue(),'');
  await shot('choose');
  await button('destination').selectOption('photo-v1-room-309');
  await page.evaluate(()=>{location.hash='point=photo-v1-f3-stairs-a';});
  await page.waitForFunction(()=>document.querySelector('#mapOrigin').textContent.includes('А · 3'));
  assert.equal(await button('destination').inputValue(),'photo-v1-room-309');
  await page.evaluate(()=>{location.hash='point=photo-v1-f3-stairs-b';});
  await page.waitForFunction(()=>document.querySelector('#mapOrigin').textContent.includes('Б · 3'));
  for(const [width,height] of [[320,568],[360,740],[390,844],[430,932],[520,840],[900,940]]){
    await page.setViewportSize({width,height});
    await page.waitForFunction(()=>document.querySelector('#model').width===document.querySelector('#model').clientWidth);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.ok(await page.evaluate(()=>[...document.querySelectorAll('#mapPanel button:not([hidden]),#mapPanel select')].every(b=>b.getBoundingClientRect().height>=44)));
    if(width===320 || width===900)await shot('size-'+width);
  }
  await page.goto(origin+'/?vk_app_id=123#point=photo-v1-f3-stairs-b&to=photo-v1-room-105&accessible=1');
  assert.match(await text('direction'),/без лестниц/);
  await page.goto(origin+'/#point=photo-v1-f1-stairs-a&to=photo-v1-room-101');
  assert.match(await text('direction'),/101/);
  assert.equal(await page.evaluate(()=>window.attempts.length),0);
  console.log('PASS: 3D QR, controls, stairs, classroom choice, offline retry, two-anchor calibration, location, drift, alert, privacy, mobile sizes.');
};

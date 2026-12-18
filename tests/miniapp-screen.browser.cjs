// Exercise the shipped scanner screen with local files and a deterministic VK Bridge.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const assets = path.resolve(__dirname, '../app/miniapp_static');
const origin = 'http://127.0.0.1:8889';
const types = {'index.html':'text/html','scanner.css':'text/css','scanner.js':'application/javascript',
  'scanner-core.js':'application/javascript','autumn-scene.webp':'image/webp',
  'autumn-campus.webp':'image/webp','map.css':'text/css'};
for(const name of ['map-data','map-route','map-geo','map-fox','map-view','map'])types[name+'.js']='application/javascript';

async function run() {
  const browser = await chromium.launch({channel:process.env.ADMIN_TEST_BROWSER || 'msedge'});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(() => {
      window.attempts = [];
      window.vkBridge = {
        supportsAsync: async method => method.startsWith('VKWebAppAccelerometer'),
        subscribe(callback) { window.sendSensorEvent=callback; },
        unsubscribe(callback) { if(window.sendSensorEvent===callback)window.sendSensorEvent=null; },
        async send(method,data) {
          window.attempts.push({method,data});
          if (method === 'VKWebAppOpenCodeReader') return {code_data:window.testCode || 'LISENOK:NAV:1:TEST-door'};
          if (method === 'VKWebAppAddToCommunity') return {group_id:54321};
          if (method === 'VKWebAppSendPayload' && window.failPayload) throw Error('TEST temporary failure');
          if (method === 'VKWebAppClose') throw Error('TEST close unavailable');
          return {result:true};
        }
      };
    });
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.host === 'cdn.jsdelivr.net') return route.fulfill({body:'',contentType:'application/javascript'});
      assert.equal(url.origin,origin);
      const name = url.pathname.slice(1) || 'index.html';
      if (name === 'favicon.ico') return route.fulfill({status:204});
      if (name === 'config.js') return route.fulfill({body:'window.LISENOK_CONFIG={groupId:54321}',contentType:'application/javascript'});
      assert.ok(Object.hasOwn(types,name));
      return route.fulfill({body:fs.readFileSync(path.join(assets,name)),contentType:types[name]});
    });

    await page.goto(origin+'/?vk_app_id=123#point=TEST-door');
    await page.locator('#back.primary-chat').waitFor();
    assert.equal(await page.locator('.sent-icon').isVisible(),true);
    assert.equal(await page.locator('#finder').isVisible(),false);
    assert.equal(await page.locator('#back').getAttribute('href'),'https://vk.com/im?sel=-54321');
    assert.equal(await page.locator('#scan').textContent(),'Сканировать ещё');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'back');
    assert.equal(await page.evaluate(()=>window.attempts.some(a=>a.method==='VKWebAppClose')),false);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await page.waitForFunction(()=>typeof window.sendSensorEvent==='function');
    await page.evaluate(()=>{
      const reading=(x,y,z)=>window.sendSensorEvent({detail:{type:'VKWebAppAccelerometerChanged',data:{x,y,z}}});
      reading('0','0','1');
      reading('0.4','0.2','1');
    });
    await page.waitForFunction(()=>parseFloat(document.documentElement.style.getPropertyValue('--shine-x'))>50);
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.waitForFunction(()=>!window.sendSensorEvent && window.attempts.some(a=>a.method==='VKWebAppAccelerometerStop'));
    assert.equal(await page.evaluate(()=>document.documentElement.style.getPropertyValue('--shine-x')),'');
    if (process.env.SCANNER_TEST_SCREENSHOT) await page.screenshot({path:process.env.SCANNER_TEST_SCREENSHOT});

    await page.evaluate(()=>{window.failPayload=true;});
    await page.locator('#scan').click();
    await page.locator('#retry').waitFor();
    assert.equal(await page.locator('#finder').isVisible(),false);
    assert.equal(await page.locator('.sent-icon').isVisible(),false);
    assert.equal(await page.locator('#back.primary-chat').count(),0);
    await page.evaluate(()=>{window.failPayload=false;});
    await page.locator('#retry').click();
    await page.locator('#back.primary-chat').waitFor();
    const attempts = await page.evaluate(()=>window.attempts);
    assert.equal(attempts.filter(a=>a.method==='VKWebAppOpenCodeReader').length,1);
    const payloads = attempts.filter(a=>a.method==='VKWebAppSendPayload');
    assert.equal(payloads.length,3);
    assert.equal(payloads[1].data.payload.request_id,payloads[2].data.payload.request_id);

    await page.goto(origin+'/index.html?vk_app_id=123#scan&return=chat');
    await page.waitForFunction(()=>!document.getElementById('scan').disabled);
    assert.equal(await page.locator('#finder').isVisible(),true);
    for (const width of [320,360,390,430,520,768]) {
      await page.setViewportSize({width,height:844});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      assert.equal(await page.locator('#scan').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight),true);
    }
    await page.setViewportSize({width:390,height:844});
    if (process.env.SCANNER_HOME_SCREENSHOT) await page.screenshot({path:process.env.SCANNER_HOME_SCREENSHOT,fullPage:true});
    await page.locator('#scan').click();
    await page.getByText(/На учебной карте нет этой точки/).waitFor();
    assert.equal(await page.evaluate(()=>window.attempts.some(a=>a.method==='VKWebAppClose')),false);
    assert.equal(await page.locator('#back.primary-chat').textContent(),'Вернуться в чат бота');
    assert.equal(await page.locator('#retry').isVisible(),false);
    await page.goto(origin+'/?vk_app_id=123#setup');
    await page.locator('#connect').click();
    await page.getByText(/VK подтвердил добавление приложения/).waitFor();
    await page.goto(origin+'/');
    await page.getByText(/Это предпросмотр/).waitFor();
    assert.equal(await page.locator('#scan').isDisabled(),true);
    await require('./miniapp-map.browser.cjs')(page,origin);
    assert.deepEqual(errors,[]);
    console.log('PASS: QR with embedded start point, mobile success action, focus, retry without rescanning, return to chat fallback.');
  } finally {await browser.close();}
}
run().catch(error=>{console.error(error);process.exitCode=1;});

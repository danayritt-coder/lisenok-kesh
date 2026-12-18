/* Optional local browser test: node tests/admin-panel.browser.cjs
 * Requires Playwright and Edge/Chromium. Every network request is intercepted;
 * uses only TEST data, never starts the bot or sends real VK messages.
 */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.join(__dirname,'../app/static');
const fixture={
 college_timezone:'Europe/Moscow',
 groups:[{name:'TEST-101'},{name:'TEST-202'}],users:[{id:42,role:'student',verified:1,notifications:1}],
 lessons:[{group:'TEST-101',date:'2026-11-23',number:1,pair_number:'1',part_number:'1',start:'08:20',end:'09:05',subject:'TEST <script>предмет</script>',teacher:'TEST преподаватель',room:'205',subgroup:''}],
 stats:{users:1,schedule_versions:1,import_jobs:1},schedule_versions:[{id:1,created_at:'2026-11-26 12:00:00'}],
 notifications:[{id:1,user_id:42,status:'dead',attempts:1,last_error:'911'}],import_jobs:[],audit_logs:[],
 announcements:[],events:[],access_invites:[],memberships:[],student_profiles:[]
};
const nav={navigation_active_set:'photo-plan-v1',navigation_qr_mode:'miniapp',vk_mini_app_id:98765,
 navigation_nodes:[{id:'photo-v1-stairs-a',label:'TEST Лестница А',floor:'2',kind:'stairs',is_test:1},{id:'photo-v1-room-205',label:'TEST Кабинет 205',floor:'2',kind:'classroom',is_test:1}],
 navigation_edges:[],qr_codes:[{code:'TEST-door-a',node_id:'photo-v1-stairs-a',active:1},{code:'TEST-room',node_id:'photo-v1-room-205',active:1}],classrooms:[{name:'205',node_id:'photo-v1-room-205'}]};
(async()=>{
 const browser=await chromium.launch({channel:process.env.ADMIN_TEST_BROWSER||'msedge',headless:true});
 try{
 const context=await browser.newContext({viewport:{width:1280,height:900},acceptDownloads:true,timezoneId:'America/New_York'});
 const page=await context.newPage(),errors=[],requests=[];
 await page.clock.setFixedTime(new Date('2026-11-22T21:15:00Z')); // Monday in Moscow, Sunday in browser.
 let importOffline=false,requiresReview=false,holdImport=null,holdPublish=null;
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url()),pathname=url.pathname;
  if(url.origin!=='http://127.0.0.1:8878')throw Error('Unexpected external request');
  if(pathname==='/favicon.ico')return route.fulfill({status:204});
  if(['/art/autumn-header.webp','/art/autumn-campus.webp'].includes(pathname))return route.fulfill({body:fs.readFileSync(path.join(root,pathname.slice(1))),contentType:'image/webp'});
  if(!pathname.startsWith('/api/')){
   const filename=pathname==='/'?'index.html':pathname.slice(1);
   assert.ok(['index.html','admin.js','admin-forms.js','admin.css','navigation.js','profile-admin.js'].includes(filename));
   return route.fulfill({body:fs.readFileSync(path.join(root,filename)),contentType:filename.endsWith('.js')?'application/javascript':filename.endsWith('.css')?'text/css':'text/html',
    headers:{'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'"}});
  }
  requests.push({path:pathname,method:req.method(),body:req.postData()});
  if(pathname==='/api/import'){
   if(importOffline)return route.abort('failed');
   if(holdImport)await holdImport;
  }
  if(pathname==='/api/import/TEST-job/publish'&&holdPublish)await holdPublish;
  let result={ok:true};
  if(pathname==='/api/state'&&req.headers().authorization==='Bearer TEST-REJECT')
    return route.fulfill({status:401,json:{detail:'Проверьте ключ администратора'}});
  if(pathname==='/api/state'&&req.headers().authorization==='Bearer TEST-OFFLINE')
    return route.abort('failed');
  if(pathname==='/api/state')result=fixture;
  else if(pathname==='/api/navigation')result=nav;
  else if(pathname==='/api/versions/1/rollback-preview')result={base_version:2,changes:[{kind:'added',after:fixture.lessons[0]}],groups:['TEST-101'],dates:['2026-11-23'],counts:{added:1,changed:0,cancelled:0}};
  else if(pathname==='/api/versions/1/rollback')result={changed:true};
  else if(pathname==='/api/import')result={id:'TEST-job',requires_review:requiresReview,changes:requiresReview?[{kind:'added',after:fixture.lessons[0]}]:[],import_info:{week_start:'2026-11-23',groups:[{name:'TEST-101',lessons:1}],lessons:1,warnings:[]}, incomplete_lessons:[{group:'TEST-101',date:'2026-11-23',start:'08:20',end:'09:05',subject:'TEST Без места',subgroup:'',missing:['room']}]};
  else if(pathname==='/api/import/TEST-job/publish')result={changed:true};
  else if(pathname==='/api/announcements'){const b=req.postDataJSON();fixture.announcements.push({...b,id:1,audience:JSON.stringify(b.audience)});}
  else if(pathname==='/api/events'){fixture.events.push({...req.postDataJSON(),id:1});}
  else if(pathname==='/api/navigation/points'){const b=req.postDataJSON(),id=b.id||'photo-v1-custom-TEST';nav.navigation_nodes.push({...b,id});nav.qr_codes.push({node_id:id,code:'TEST-new-door',active:1});result={id,qr_code:'TEST-new-door'};}
  else if(pathname==='/api/navigation/passages'){const b=req.postDataJSON();nav.navigation_edges.push(b);}
  else if(pathname==='/api/navigation/qr-pack')return route.fulfill({contentType:'application/zip',body:Buffer.from('TEST archive')});
  else if(pathname==='/api/route')result={from:'TEST Лестница А',to:'TEST Кабинет 205',steps:['TEST Поверните налево.'],is_test:true};
  else throw Error('Unexpected API request '+pathname);
  await route.fulfill({json:result});
 });
 await page.goto('http://127.0.0.1:8878/');
 assert.equal(await page.locator('nav').isVisible(),false);
 await page.keyboard.press('Tab');
 assert.equal(await page.evaluate(()=>document.activeElement.id),'token');
 for (const [key,message] of [['TEST-REJECT',/ключ/],['TEST-OFFLINE',/связи с сервером/]]) {
   await page.locator('#token').fill(key);
   await page.keyboard.press('Enter');
   await page.locator('#status.error').filter({hasText:message}).waitFor();
   assert.equal(await page.locator('#token').inputValue(),'');
   assert.equal(await page.locator('#workspace').isVisible(),false);
   assert.equal(await page.locator('#connect').isEnabled(),true);
 }
 await page.locator('#token').fill('TEST-ADMIN-TOKEN');
 await page.locator('#connect').click();
 await page.locator('#connection').waitFor({state:'hidden'});
 assert.equal(await page.locator('nav').isVisible(),true);
 assert.equal(await page.locator('#status').textContent(),'');
 for (const width of [320,360,600,720,768,1024,1440,2493]) {
   await page.setViewportSize({width,height:900});
   const aligned=await page.evaluate(()=>{
     const rect=selector=>document.querySelector(selector).getBoundingClientRect();
     const fox=rect('.mascot');
     return Math.abs(fox.bottom-rect('nav').top)<2 && fox.left>=0 && fox.right<=innerWidth &&
       ['.brand','#logout','.badge'].every(selector=>{
         const item=rect(selector);
         return item.bottom<=fox.top || item.right<=fox.left || item.left>=fox.right;
       });
   });
   assert.ok(aligned,'Fox overlaps the header at width '+width);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
     document.querySelector('#lessons').scrollWidth<=document.querySelector('#lessons').clientWidth+1 &&
     [...document.querySelectorAll('.date-shortcuts button')].every(b=>b.offsetHeight>=44&&b.scrollWidth<=b.clientWidth+1)),
     'Dates and lesson layout fit at '+width);
 }
 await page.setViewportSize({width:1280,height:900});
 assert.equal(errors.length,0,errors.join('\n'));
 assert.equal(await page.locator('textarea').filter({hasText:'{"'}).count(),0);
 const capture=async name=>{
   if(process.env.ADMIN_SCREEN_DIR)await page.screenshot({path:path.join(process.env.ADMIN_SCREEN_DIR,name+'.png'),fullPage:true});
 };
 await capture('01-panel');
 const thisWeek=page.locator('[data-week="0"]'),nextWeek=page.locator('[data-week="7"]');
 assert.equal(await page.locator('#weekStart').inputValue(),'');
 await thisWeek.focus();await page.keyboard.press('Enter');
 assert.equal(await thisWeek.getAttribute('aria-pressed'),'true');
 assert.equal(await page.locator('#weekStart').inputValue(),'2026-11-23');
 assert.match(await page.locator('#weekRange').innerText(),/23\.11\.2026.+28\.11\.2026/);
 await nextWeek.click();
 assert.equal(await page.locator('#weekStart').inputValue(),'2026-11-30');
 assert.match(await page.locator('#weekRange').innerText(),/05\.12\.2026/);
 assert.equal(await thisWeek.getAttribute('aria-pressed'),'false');
 assert.ok(!requests.some(r=>r.path==='/api/import'));
 const timeOptions=page.locator('#importForm details');
 await timeOptions.locator('summary').click();
 await page.locator('#importTimeMode').selectOption('bells');
 assert.ok(await page.locator('#bellTimes').isVisible());
 await page.locator('#importTimeMode').selectOption('duration');
 await page.locator('#lessonMinutes').fill('40');await page.locator('#lessonMinutes').blur();
 assert.match(await page.locator('#timeRuleHint').innerText(),/40/);
 await page.locator('#lessonMinutes').fill('45');await page.locator('#lessonMinutes').blur();
 await capture('02-time');await timeOptions.locator('summary').click();
 await page.locator('#filterGroup').selectOption('TEST-202');
 assert.equal(await page.locator('#lessons tbody tr').count(),0);
 await page.locator('#filterGroup').selectOption('TEST-101');
 await page.locator('[data-day="0"]').click();
 assert.equal(await page.locator('#filterDate').inputValue(),'2026-11-23');
 assert.equal(await page.locator('#lessons tbody tr').count(),1);
 assert.equal(await page.locator('#lessons script').count(),0);
 assert.match(await page.locator('#lessons').innerText(),/08:20–09:05/);
 await page.locator('[data-day="1"]').click();
 assert.equal(await page.locator('#filterDate').inputValue(),'2026-11-24');
 assert.match(await page.locator('#scheduleCount').innerText(),/Измените группу или дату/);
 await page.locator('[data-day=""]').click();
 assert.equal(await page.locator('#filterDate').inputValue(),'');
 assert.equal(await page.locator('#filterGroup').inputValue(),'TEST-101');
 assert.equal(await page.locator('#lessons tbody tr').count(),1);
 await page.locator('#filterDate').fill('2026-11-24');await page.locator('#filter').click();
 assert.match(await page.locator('#scheduleCount').innerText(),/0/);
 await page.locator('#filterDate').fill('2026-11-23');await page.locator('#filter').click();
 await page.locator('#lessons').getByText('205',{exact:true}).waitFor();
 const history=page.locator('details').filter({has:page.locator('#versions')});
 await history.locator('summary').first().click();await page.locator('#versions button').first().click();
 await page.getByRole('button',{name:'Не восстанавливать'}).click();
 assert.ok(!requests.some(r=>r.path.endsWith('/rollback')));
 await page.locator('#versions button').first().click();await page.getByRole('button',{name:'Восстановить всё расписание'}).click();
 await page.locator('#rollbackPreview').getByText(/Версия восстановлена/).waitFor();
 await page.locator('#servicePanel > summary').click();await page.locator('#refresh').click();await capture('03-history');
 await page.locator('#servicePanel > summary').click();await history.locator('summary').first().click();
 await page.locator('#file').setInputFiles({name:'TEST-only.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:Buffer.from('TEST input')});
 await page.locator('#weekStart').fill('2026-11-26');await page.locator('#weekStart').blur();
 assert.equal(await thisWeek.getAttribute('aria-pressed'),'true');
 importOffline=true;
 await page.locator('#upload').click();
 await page.locator('#importNotice').filter({hasText:'Не удалось проверить файл'}).waitFor();
 assert.ok(await page.locator('#publishControls').isHidden());
 assert.ok(await nextWeek.isEnabled());
 importOffline=false;
 requiresReview=true;
 let resume;
 holdImport=new Promise(resolve=>{resume=resolve;});
 await page.locator('#upload').click();
 assert.ok(await nextWeek.isDisabled());
 assert.ok(await page.locator('#weekStart').isDisabled());
 resume();holdImport=null;
 await page.locator('#publishControls').waitFor();
 assert.match(await page.locator('#publishScope').innerText(),/23\.11\.2026.+28\.11\.2026/);
 assert.ok(await page.locator('#publish').isDisabled());
 await page.locator('#approve').check();
 assert.ok(await page.locator('#publish').isEnabled());
 await nextWeek.click();
 assert.ok(await page.locator('#publishControls').isHidden());
 assert.ok(await page.locator('#preview').isHidden());
 assert.ok(!await page.locator('#approve').isChecked());
 assert.ok(!requests.some(r=>r.path.endsWith('/publish')));
 requiresReview=false;
 await thisWeek.click();
 await page.locator('#upload').click();
 await page.locator('#publishControls').waitFor({state:'visible'});
 const upload=requests.find(r=>r.path==='/api/import').body;
 await page.getByText('Без кабинета — 1',{exact:true}).click();
 await page.locator('#incomplete-room').getByText('TEST Без места',{exact:true}).waitFor();
 assert.equal(await page.locator('#incomplete-teacher').count(),0);
 assert.match(upload,/"week_start":"2026-11-23"/);assert.match(upload,/name="publish"\r\n\r\nfalse/);
 holdPublish=new Promise(resolve=>{resume=resolve;});
 await page.locator('#publish').click();
 assert.ok(await nextWeek.isDisabled());
 assert.ok(await page.locator('#publish').isDisabled());
 resume();holdPublish=null;
 await page.locator('#publishControls').waitFor({state:'hidden'});
 assert.equal(requests.filter(r=>r.path.endsWith('/publish')).length,1);
 assert.match(await page.locator('#preview').innerText(),/добавлено/);
 // Filtered audiences, multiline input, and HTML-as-text rather than markup.
 await page.locator('[data-tab="news"]').click();
 await page.locator('#newsTitle').fill('TEST <b>Объявление</b>');await page.locator('#newsBody').fill('TEST первая строка\nTEST вторая строка');
 await page.locator('#audienceKind').selectOption('groups');
 await page.locator('[name="audienceGroup"][value="TEST-202"]').check();
 await page.locator('#groupSearch').fill('TEST-absent');
 await page.getByText(/Группа не найдена/).waitFor();
 await page.getByText(/Выбранные группы — TEST-202/).waitFor();
 await page.locator('#groupSearch').fill('101');
 assert.ok(await page.locator('[name="audienceGroup"][value="TEST-202"]').isHidden());
 await page.locator('#saveNews').click();await page.locator('#newsResult').waitFor({state:'visible'});
 const announcement=JSON.parse(requests.find(r=>r.path==='/api/announcements').body);
 assert.deepEqual(announcement.audience,{kind:'groups',values:['TEST-202']});assert.match(announcement.body,/\n/);
 assert.equal(await page.locator('#announcements b').count(),0);
 await page.locator('#newsTitle').fill('TEST invalid audience');await page.locator('#newsBody').fill('TEST text');
 assert.equal(await page.locator('#audienceKind').inputValue(),'');
 await page.locator('#saveNews').click();
 assert.equal(await page.locator('#audienceKind').evaluate(el=>el.validity.valueMissing),true);
 assert.equal(requests.filter(r=>r.path==='/api/announcements').length,1);
 await page.locator('#previousAudienceGroup').click();
 assert.equal(await page.locator('#saveNews').textContent(),'Отправить группе TEST-202');
 if(process.env.ADMIN_AUDIENCE_SCREENSHOT)await page.locator('#newsForm').screenshot({path:process.env.ADMIN_AUDIENCE_SCREENSHOT});
 await page.locator('[name="audienceGroup"][value="TEST-202"]').uncheck();await page.locator('#saveNews').click();
 assert.match(await page.locator('#status').innerText(),/получателя/);
 assert.match(await page.locator('#newsResult').innerText(),/получателя/);
 assert.equal(requests.filter(r=>r.path==='/api/announcements').length,1);
 await page.locator('#audienceKind').selectOption('all');await page.locator('#newsTiming').selectOption('later');
 await page.locator('#newsAt').fill('2020-01-01T09:00');await page.locator('#saveNews').click();
 assert.match(await page.locator('#status').innerText(),/будущее/);
 assert.match(await page.locator('#newsResult').innerText(),/будущее/);
 await page.locator('[data-tab="eventsTab"]').click();
 assert.equal(await page.locator('#status').innerText(),'');
 await page.locator('#eventTitle').fill('TEST встреча');await page.locator('#eventAt').fill('2026-12-01T10:00');
 await page.locator('#eventPlace').fill('TEST актовый зал');await page.locator('#eventBody').fill('TEST программа');
 await page.locator('#saveEvent').click();await page.locator('#eventResult').waitFor({state:'visible'});
 assert.match(JSON.parse(requests.find(r=>r.path==='/api/events').body).body,/Место: TEST актовый зал\n\nTEST программа/);
 await page.locator('[data-tab="navigationAdmin"]').click();
 await page.locator('#navPointLabel').fill('TEST Новая лестница');await page.locator('#navFloor').fill('2');
 await page.locator('#navSavePoint').click();await page.locator('#navPointResult').waitFor({state:'visible'});
 const point=JSON.parse(requests.find(r=>r.path==='/api/navigation/points').body);
 assert.equal(point.is_test,true);assert.ok(!point.id);
 await page.locator('[data-nav="paths"]').click();
 await page.locator('#navSource').selectOption('photo-v1-stairs-a');await page.locator('#navTarget').selectOption('photo-v1-custom-TEST');
 await page.locator('#navInstruction').fill('TEST налево');await page.locator('#navReverse').fill('TEST обратно направо');
 await page.locator('#navSavePassage').click();await page.locator('#navPassageResult').waitFor({state:'visible'});
 assert.equal(JSON.parse(requests.find(r=>r.path==='/api/navigation/passages').body).reverse_instruction,'TEST обратно направо');
 await page.locator('[data-nav="print"]').click();
 assert.equal(await page.locator('#navCodes .card').count(),2);
 const download=page.waitForEvent('download');await page.locator('#navPack').click();await download;
 const pack=JSON.parse(requests.find(r=>r.path==='/api/navigation/qr-pack').body);
 assert.deepEqual(pack.codes,['TEST-door-a','TEST-new-door']);
 await page.locator('[data-nav="check"]').click();await page.locator('#navRouteFrom').selectOption('photo-v1-stairs-a');await page.locator('#navRouteTo').selectOption('photo-v1-room-205');await page.locator('#navCheck').click();
 await page.waitForFunction(()=>document.getElementById('navPreview').textContent.includes('TEST Поверните'));
 await page.locator('[data-tab="schedule"]').click();
 if(process.env.ADMIN_TEST_SCREENSHOT)await page.screenshot({path:process.env.ADMIN_TEST_SCREENSHOT,fullPage:true});
 await page.setViewportSize({width:390,height:844});
 for(const tab of ['schedule','news','eventsTab','navigationAdmin','catalog']){await page.locator('[data-tab="'+tab+'"]').click();assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'Mobile overflow: '+tab);}
 await page.locator('[data-tab="schedule"]').click();await page.evaluate(()=>window.scrollTo(0,0));await capture('04-mobile');
 await page.locator('#logout').click();await page.locator('#connectForm').waitFor();
 assert.deepEqual(errors,[]);
 console.log('PASS: local admin browser flows — upload/preview/publish, group audience, invalid input, event, point, passage, filtered QR download, route, five mobile tabs. No external requests or VK messages.');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

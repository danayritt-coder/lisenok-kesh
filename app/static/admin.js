'use strict';
let token='',state={},job=null;
let contentEditing={news:null,event:null};
let previousAudienceGroup='';
const $=id=>document.getElementById(id);

// Keep the reflection on the glass. The form controls and mascot stay still.
const reflections = window.matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference) and (not (prefers-reduced-transparency: reduce))');
for (const surface of document.querySelectorAll('.shell, nav')) {
  let frame = 0;
  const reset = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    surface.style.removeProperty('--light-x');
  };
  surface.addEventListener('pointermove', event => {
    if (!reflections.matches || event.pointerType !== 'mouse' || frame) return;
    if (surface.matches('.shell') && !document.body.classList.contains('signed-out')) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const {left, width} = surface.getBoundingClientRect();
      if (width) surface.style.setProperty('--light-x', ((event.clientX - left) * 100 / width).toFixed(1) + '%');
    });
  }, {passive: true});
  surface.addEventListener('pointerleave', reset);
  reflections.addEventListener?.('change', reset);
}
const roles={student:'Студент',parent:'Родитель',teacher:'Преподаватель',guest:'Гость'};
const delivery={pending:'Ожидает отправки',sending:'Отправляется',sent:'Отправлено',dead:'Ошибка отправки',cancelled:'Отменено'};
const labels={group:'Группа',date:'Дата',number:'Номер в файле',start:'Начало',end:'Окончание',subject:'Предмет',teacher:'Преподаватель',room:'Кабинет',subgroup:'Подгруппа',format:'Формат',id:'Номер',user_id:'VK ID',role:'Роль',verified:'Доступ подтверждён',allowed:'Сообщения разрешены',notifications:'Уведомления',group_name:'Группа',title:'Заголовок',body:'Текст',created_at:'Когда',actor:'Кто',action:'Действие',detail:'Подробности',source_name:'Файл',status:'Состояние',attempts:'Попытки',last_error:'Ошибка VK',kind:'Тип сообщения',expires_at:'Действует до',used_by:'Использован VK ID',revoked:'Отозван',full_name:'ФИО',student_number:'Студенческий номер',course:'Курс',specialty:'Специальность',curator:'Куратор',pair_number:'Пара',part_number:'Часть',address:'Адрес',note:'Примечание',room_description:'Описание кабинета'};
function status(text,error=false){$('status').textContent=text;$('status').className=error?'error':'success';}
function node(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;}
function result(id,text){$(id).textContent=text;$(id).hidden=false;}
function dateText(value){if(!value)return '—';const d=typeof value==='number'?new Date(value*1000):new Date(value.includes('T')?value:value.replace(' ','T')+'Z');return Number.isNaN(d.getTime())?String(value):d.toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});}
async function api(path,body,method='POST'){
 const response=await fetch(path,{method:body===undefined?'GET':method,headers:{Authorization:'Bearer '+token,...(body instanceof FormData?{}:{'Content-Type':'application/json'})},body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)});
 if(!response.ok){let e;try{e=await response.json();}catch{e={error:'Сервер не ответил. Проверьте окно запуска.'};}throw Error(e.error||(typeof e.detail==='string'?e.detail:'Проверьте заполненные поля.'));}
 return response.headers.get('content-type')?.includes('application/json')?response.json():response.blob();
}
function wrap(fn){return async function(event){event?.preventDefault();const control=event?.currentTarget;if(control?.dataset.busy)return;if(control){control.dataset.busy='1';if(control.tagName==='BUTTON')control.disabled=true;}
 try{const result=await fn();if(result!==false)status(result?.message||'Готово',!!result?.error);}catch(e){status(e.message,true);}finally{if(control){delete control.dataset.busy;if(control.tagName==='BUTTON')control.disabled=false;}}};}
function table(id,rows,keys){const root=$(id);root.replaceChildren();if(!rows?.length){root.append(node('p','Пока записей нет.'));return;}keys=keys||Object.keys(rows[0]);const t=node('table'),head=node('tr');for(const key of keys)head.append(node('th',(key==='active'?'Доступ':labels[key])||key));t.append(head);for(const row of rows){const tr=node('tr');for(const key of keys){let value=row[key];if(key==='active')value=AdminForms.memberStatus(value);if(key==='role')value=roles[value]||value;if(key==='status')value=delivery[value]||({preview:'Проверен',published:'Добавлен',failed:'Ошибка'}[value])||value;if(['verified','allowed','notifications','revoked'].includes(key))value=value?'Да':'Нет';if(key==='created_at'||key==='expires_at')value=dateText(value);tr.append(node('td',value==null?'—':typeof value==='object'?JSON.stringify(value):value));}t.append(tr);}root.append(t);}
function fillGroups(id,empty){const selected=$(id).value;$(id).replaceChildren();if(empty)$(id).add(new Option(empty,''));for(const g of state.groups||[])$(id).add(new Option(g.name,g.name));if([...$(id).options].some(o=>o.value===selected))$(id).value=selected;}
function shortDate(iso){return iso.split('-').reverse().join('.');}
function presetDate(offset){
  return offset===''?'':AdminForms.collegeDate(state.college_timezone||'Europe/Moscow',Number(offset));
}
function syncShortcuts(kind,value){
  for(const button of document.querySelectorAll('[data-'+kind+']')){
    const day=presetDate(button.dataset[kind]);
    button.setAttribute('aria-pressed',String((kind==='week'?AdminForms.monday(day):day)===value));
  }
}
function renderLessons(){
  const date=$('filterDate').value,group=$('filterGroup').value;
  syncShortcuts('day',date);
  const rows=(state.lessons||[]).filter(r=>(!group||r.group===group)&&(!date||r.date===date))
    .sort((a,b)=>a.date.localeCompare(b.date)||a.group.localeCompare(b.group)||a.start.localeCompare(b.start));
  const root=$('lessons');
  root.replaceChildren();
  root.scrollTop=0;
  if(!rows.length){
    $('scheduleCount').textContent=state.lessons?.length?'Найдено занятий: 0. Измените группу или дату.':'Расписание пока пустое. Загрузите файл выше.';
    return;
  }
  $('scheduleCount').textContent='Найдено занятий: '+rows.length+(rows.length>200?'. Показаны первые 200. Выберите группу и дату.':'.');
  const list=node('table'),head=list.createTHead().insertRow(),body=list.createTBody();
  list.setAttribute('aria-label','Занятия по расписанию');
  for(const label of ['Группа','Дата','Пара','Время','Предмет и преподаватель','Кабинет']){
    const header=node('th',label);
    header.scope='col';
    head.append(header);
  }
  for(const lesson of rows.slice(0,200)){
    const row=body.insertRow();
    const groupCell=node('td',lesson.group,'lesson-group');
    if(lesson.subgroup)groupCell.append(node('small','Подгруппа '+lesson.subgroup));
    const number=lesson.pair_number||lesson.number;
    const pair=node('td','№ '+number,'lesson-pair');
    if(lesson.part_number)pair.append(node('small','Часть '+lesson.part_number));
    const subject=node('td',lesson.subject,'lesson-subject');
    subject.append(node('small',lesson.teacher||'Преподаватель не указан'));
    const room=node('td',undefined,'lesson-room');
    room.append(node('span','Каб. ','room-label'),node('strong',lesson.room||'—'));
    row.append(groupCell,node('td',shortDate(lesson.date),'lesson-date'),pair,
      node('td',lesson.start+'–'+lesson.end,'lesson-time'),subject,room);
  }
  root.append(list);
}
function renderCards(id,rows,kind){const root=$(id);root.replaceChildren();if(!rows.length){root.append(node('p','Пока ничего не добавлено.'));return;}
 for(const row of rows){const card=node('div',undefined,'card');card.append(node('h3',row.title));
 if(kind==='news'){let a;try{a=JSON.parse(row.audience);}catch{a={kind:'all'};}a.values=Array.isArray(a.values)?a.values:[];const audience=a.kind==='all'?'Все пользователи':a.kind==='groups'?'Группы: '+a.values.join(', '):a.kind==='roles'?'Роли: '+a.values.map(v=>roles[v]||v).join(', '):'Пользователи VK: '+a.values.join(', ');card.append(node('p',audience),node('p',(row.cancelled?'Отменено · ':row.publish_at>Date.now()/1000?'Публикация: ':'Опубликовано: ')+dateText(row.publish_at)));}
 else card.append(node('p',(row.cancelled?'Отменено · ':'')+dateText(row.starts_at)));card.append(node('p',row.body,'message-text'));
 const editable=!row.cancelled&&(kind==='event'||!row.dispatched&&row.publish_at>Date.now()/1000);
 if(editable){const edit=node('button','Изменить','secondary'),cancel=node('button','Отменить публикацию','secondary');edit.onclick=()=>editContent(kind,row);cancel.onclick=wrap(async()=>{const question=kind==='news'?'Отменить объявление «'+row.title+'»? Оно не появится в боте и не будет разослано.':'Отменить мероприятие «'+row.title+'»? Оно исчезнет из списка в боте. Сообщения пользователям не отправляются.';if(!confirm(question))return false;await api('/api/'+(kind==='news'?'announcements':'events')+'/'+row.id+'/cancel',{expected_revision:row.revision});if(contentEditing[kind]?.id===row.id)resetContent(kind);await refresh();return {message:kind==='news'?'Объявление отменено до отправки.':'Мероприятие отменено.'};});card.append(edit,cancel);}
 if(kind==='news'&&!editable&&!row.cancelled)card.append(node('p','Время публикации наступило. Уже полученные сообщения изменить или отменить нельзя.'));
 root.append(card);}
}
function localDateInput(value){const d=new Date(value);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')+'T'+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');}
function editContent(kind,row){
 const titleId=kind==='news'?'newsTitle':'eventTitle',bodyId=kind==='news'?'newsBody':'eventBody';
 if(($(titleId).value||$(bodyId).value)&&!confirm('Открыть другую запись? Несохранённые поля этой формы будут заменены.'))return;
 $(kind==='news'?'newsHeading':'eventHeading').textContent=kind==='news'?'Изменить объявление':'Изменить мероприятие';contentEditing[kind]={id:row.id,revision:row.revision};$(titleId).value=row.title;$(bodyId).value=row.body;
 if(kind==='news'){
  const a=JSON.parse(row.audience);$('groupSearch').value='';filterGroups();$('audienceKind').value=a.kind;$('audienceKind').onchange();
  for(const input of document.querySelectorAll('[name="audienceGroup"],[name="audienceRole"]'))input.checked=(a.values||[]).includes(input.value);
  $('audienceIds').value=a.kind==='users'?a.values.join(', '):'';$('newsTiming').value='later';$('newsTiming').onchange();$('newsAt').value=localDateInput(row.publish_at*1000);
  }else{$('eventAt').value=localDateInput(row.starts_at);$('eventPlace').value='';const split=row.body.indexOf('\n\n');if(row.body.startsWith('Место: ')&&split>0){$('eventPlace').value=row.body.slice(7,split);$('eventBody').value=row.body.slice(split+2);}$('saveEvent').textContent='Сохранить изменения мероприятия';}
 $(kind==='news'?'newsEditNote':'eventEditNote').textContent='Редактируется: '+row.title;$(kind==='news'?'newsCancelEdit':'eventCancelEdit').hidden=false;contentPreviews();$(titleId).focus();
}
function resetContent(kind){
 $(kind==='news'?'newsHeading':'eventHeading').textContent=kind==='news'?'Новое объявление':'Новое мероприятие';contentEditing[kind]=null;$(kind==='news'?'newsForm':'eventForm').reset();
 if(kind==='news'){$('audienceKind').onchange();$('newsTiming').onchange();}else $('saveEvent').textContent='Добавить в мероприятия бота';
 $(kind==='news'?'newsEditNote':'eventEditNote').textContent='';$(kind==='news'?'newsCancelEdit':'eventCancelEdit').hidden=true;contentPreviews();
}
function browserStorage(){try{return sessionStorage;}catch{return undefined;}}
async function saveContent(kind,body){
 const editing=contentEditing[kind],table=kind==='news'?'announcements':'events';
 const payload=editing?{...body,expected_revision:editing.revision}:await AdminForms.creationRequest(kind,body,browserStorage(),kind==='news'&&$('newsTiming').value==='now');
 const response=await api('/api/'+table+(editing?'/'+editing.id+'/edit':''),payload);
 if(!editing)AdminForms.creationComplete(kind,browserStorage());
 if(kind==='news'&&!editing&&!response.cancelled){
   previousAudienceGroup=body.audience.kind==='groups'&&body.audience.values.length===1?body.audience.values[0]:'';
 }
 resetContent(kind);
 result(kind==='news'?'newsResult':'eventResult',response.cancelled?'Предыдущий запрос был обработан, но эта публикация уже отменена. Повторно она не создана.':response.repeated?'Запрос уже был обработан. Повторной публикации нет; проверьте запись в списке.':editing?'Изменения сохранены.':kind==='news'?'Объявление сохранено. Отправка начнётся в указанное время, если программа запущена.':'Мероприятие добавлено в раздел «Мероприятия» бота.');
 try{await refresh();}catch{return {message:'Запись сохранена, но список не обновился. Нажмите «Обновить состояние». Повторно создавать запись не нужно.',error:true};}
 return {message:editing?'Изменения сохранены.':'Публикация сохранена.'};
}
const rollbackBox=node('div');rollbackBox.id='rollbackPreview';$('versions').after(rollbackBox);
async function previewRollback(version){
 const data=await api('/api/versions/'+version+'/rollback-preview');rollbackBox.replaceChildren(node('h3','Восстановление ВСЕГО расписания до версии '+version));
 if(!data.changes.length){rollbackBox.append(node('p','Эта версия уже совпадает с действующим расписанием.'));return;}
 rollbackBox.append(node('p','Будут затронуты группы: '+data.groups.join(', ')),node('p','Даты: '+data.dates.join(', ')),node('p','Добавится: '+data.counts.added+' · изменится: '+data.counts.changed+' · отменится: '+data.counts.cancelled),node('p','Фильтры просмотра не ограничивают восстановление. Участники затронутых групп получат уведомления.'));
 const details=node('details'),list=node('div',undefined,'scroll');details.append(node('summary','Просмотреть все изменения'),list);for(const change of data.changes){const row=change.after||change.before;let text=({added:'Добавится',changed:'Изменится',cancelled:'Отменится'}[change.kind])+': '+row.group+' · '+row.date+' · '+row.start+' · '+row.subject+' · кабинет '+(row.room||'не указан');if(change.kind==='changed')text+='\n'+change.fields.map(field=>(labels[field]||field)+': '+(change.before[field]||'—')+' → '+(change.after[field]||'—')).join('\n');list.append(node('p',text,'message-text'));}rollbackBox.append(details);
 const commit=node('button','Восстановить всё расписание'),cancel=node('button','Не восстанавливать','secondary');
 commit.onclick=wrap(async()=>{await api('/api/versions/'+version+'/rollback',{expected_version:data.base_version});rollbackBox.replaceChildren(node('p','Версия восстановлена. Уведомления об изменениях созданы.'));await refresh();});cancel.onclick=()=>rollbackBox.replaceChildren();rollbackBox.append(commit,cancel);rollbackBox.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function renderService(){
 $('stats').replaceChildren(...[['Пользователей',state.stats.users],['Версий расписания',state.stats.schedule_versions],['Загрузок файлов',state.stats.import_jobs]].map(([name,n])=>node('div',name+': '+n,'metric')));
 table('notifications',state.notifications,['id','user_id','status','attempts','last_error']);
 for(const row of state.notifications||[])if(row.status==='dead'){const b=node('button','Повторить отправку №'+row.id,'secondary');b.onclick=wrap(async()=>{await api('/api/notifications/'+row.id+'/retry',{});await refresh();});$('notifications').append(b);}
 table('imports',state.import_jobs.slice().reverse(),['source_name','status','created_at']);
 const actions={'import.preview':'Проверка файла','import.publish':'Добавление расписания','import.failed':'Ошибка загрузки','announcement.create':'Создание объявления','event.create':'Создание мероприятия','navigation.point':'Сохранение точки QR','navigation.passage':'Сохранение пути','navigation.qr':'Изменение QR','navigation.address':'Настройка сканера','access.issue':'Выдача кодов','access.revoke':'Отзыв доступа','profile.update':'Изменение личного кабинета'};
 table('audit',state.audit_logs.map(r=>({...r,action:actions[r.action]||r.action})),['created_at','action','actor']);
}
async function refresh(){state=await AdminForms.loadState(api);fillGroups('filterGroup','Все группы');fillGroups('inviteGroup','Выберите группу');renderLessons();table('users',state.users,['id','role','verified','notifications']);renderCards('announcements',state.announcements,'news');renderCards('events',state.events,'event');renderService();
 const chosen=new Set([...document.querySelectorAll('[name="audienceGroup"]:checked')].map(el=>el.value));$('groupChoices').replaceChildren();for(const g of state.groups){const label=node('label',undefined,'check'),input=node('input');input.type='checkbox';input.name='audienceGroup';input.value=g.name;input.checked=chosen.has(g.name);label.append(input,document.createTextNode(g.name));$('groupChoices').append(label);}filterGroups();
 updateNewsAction();
 $('versions').replaceChildren();for(const v of state.schedule_versions){const p=node('p','Версия '+v.id+' · '+dateText(v.created_at)+' '),b=node('button','Восстановить','secondary');b.onclick=wrap(async()=>{await previewRollback(v.id);});p.append(b);$('versions').append(p);}
 $('connectionBadge').textContent='Подключено';
}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>{
  if(!b.classList.contains('active'))status('');
  for(const tab of document.querySelectorAll('.tab'))tab.hidden=tab.id!==b.dataset.tab;
  for(const n of document.querySelectorAll('[data-tab]')){
    n.classList.toggle('active',n===b);
    n.setAttribute('aria-current',n===b?'page':'false');
  }
};
$('connectForm').onsubmit=wrap(async()=>{
  token=$('token').value;
  $('token').value='';
  $('connect').disabled=true;
  $('status').className='';
  $('status').textContent='Подключаемся к панели…';
  try {
    await refresh();
  } catch (error) {
    token='';
    $('token').focus();
    if(error instanceof TypeError && /fetch|network|load failed/i.test(error.message)){
      throw Error('Нет связи с сервером. Проверьте окно запуска и войдите ещё раз.');
    }
    throw error;
  } finally {
    $('connect').disabled=false;
  }
  $('connection').hidden=true;
  $('workspace').hidden=false;
  $('logout').hidden=false;
  $('status').textContent='';
  document.body.classList.remove('signed-out');
  document.querySelector('.shell').style.removeProperty('--light-x');
  document.querySelector('[data-tab].active').focus({preventScroll:true});
  return false;
});
$('logout').onclick=()=>{token='';location.reload();};
$('refresh').onclick=wrap(refresh);
$('filterGroup').onchange=renderLessons;
$('filterDate').onchange=renderLessons;
$('filterForm').onsubmit=event=>{
  event.preventDefault();
  renderLessons();
  $('scheduleCount').focus();
};
for(const button of document.querySelectorAll('[data-day]')){
  button.onclick=()=>{
    $('filterDate').value=presetDate(button.dataset.day);
    renderLessons();
  };
}

function clearImport(){
  job=null;
  $('publish').disabled=true;
  $('preview').hidden=true;
  $('publishControls').hidden=true;
  $('approve').checked=false;
  $('importNotice').hidden=true;
}
function updateTiming(){
  const bells=$('importTimeMode').value==='bells';
  const halves=$('importHalves').checked,minutes=$('lessonMinutes').value;
  $('durationImportControls').hidden=bells;
  $('bellsImportControls').hidden=!bells;
  $('lessonMinutes').disabled=bells;
  $('bellTimes').disabled=!bells;
  $('timeSummary').textContent=bells?'По звонкам':minutes?(halves?'2 × ':'')+minutes+' мин':'Укажите время';
  const rule=halves?'Одна пара — два занятия':'Каждый номер — отдельная пара';
  const timing=bells?' по расписанию звонков':minutes?(halves?' по ':' на ')+minutes+' мин':'';
  $('timeRuleHint').textContent=rule+timing+'.'+(bells?'':' Перемены берём из файла.');
}
function weekRange(monday){
  const end=new Date(monday+'T00:00:00Z');
  end.setUTCDate(end.getUTCDate()+5);
  return shortDate(monday)+' – '+shortDate(end.toISOString().slice(0,10));
}
function chooseWeek(day){
  const monday=day?AdminForms.monday(day):'';
  if($('weekStart').value!==monday)clearImport();
  $('weekStart').value=monday;
  $('weekRange').textContent=monday?weekRange(monday)+' · пн–сб':'Или выберите любой день в календаре.';
  syncShortcuts('week',monday);
}
for(const button of document.querySelectorAll('[data-week]')){
  button.onclick=()=>chooseWeek(presetDate(button.dataset.week));
}
$('weekStart').oninput=clearImport;
$('weekStart').onchange=()=>chooseWeek($('weekStart').value);
$('file').onchange=clearImport;
for(const id of ['lessonMinutes','bellTimes','importHalves','importTimeMode']){
  $(id).oninput=()=>{clearImport();updateTiming();};
  $(id).oninvalid=()=>{$(id).closest('details').open=true;};
}
function importOptions(){
  return AdminForms.importOptions({week:$('weekStart').value,mode:$('importTimeMode').value,
    bells:$('bellTimes').value,minutes:$('lessonMinutes').value,halves:$('importHalves').checked});
}
function importBusy(busy){
  for(const control of $('importForm').elements)control.disabled=busy;
  $('approve').disabled=busy;
  $('importForm').setAttribute('aria-busy',String(busy));
  if(!busy)updateTiming();
}
function importNotice(message,warning=false){
  const notice=$('importNotice');
  notice.classList.toggle('warning',warning);
  notice.textContent=message;
  notice.hidden=false;
  notice.scrollIntoView({block:'nearest'});
}
function showIncompleteLessons(root,incomplete){
 for(const [field,label] of [['room','Без кабинета'],['teacher','Без преподавателя']]){
   const rows=incomplete.filter(row=>row.missing.includes(field));
   if(!rows.length)continue;
   const details=node('details'),list=node('div',undefined,'scroll');
   list.id='incomplete-'+field;
   details.append(node('summary',label+' — '+rows.length),list);
   root.append(details);
   details.addEventListener('toggle',()=>{
     if(!details.open||list.childElementCount)return;
     const columns=['group','date','start','end','subject'];
     if(rows.some(row=>row.subgroup))columns.push('subgroup');
     table(list.id,rows,columns);
   });
 }
}
function importPreview(){
 const root=$('preview');root.replaceChildren();root.hidden=false;const info=job.import_info,changes=job.changes;
 const fileName=$('file').files[0].name;
 const dates=weekRange(info?.week_start||AdminForms.monday($('weekStart').value));
 root.append(node('h3','Файл проверен'),node('p',fileName,'message-text'));
 if(info)root.append(node('p','Найдено групп: '+info.groups.length+'. Занятий: '+info.lessons+'.'));
 $('publishScope').textContent='Изменится только расписание групп из файла за '+dates+'.';
 const totals={added:0,changed:0,cancelled:0};for(const change of changes)totals[change.kind]++;
 root.append(node('p','Будет добавлено: '+totals.added+' · изменено: '+totals.changed+' · отменено: '+totals.cancelled));
 for(const warning of info?.warnings||[])root.append(node('p',warning,'warning'));
 showIncompleteLessons(root,job.incomplete_lessons||[]);
 if(info){const details=node('details'),summary=node('summary','Распределение по группам'),list=node('div');list.id='importGroups';list.className='scroll';details.append(summary,list);root.append(details);table('importGroups',info.groups.map(g=>({group:g.name,'Занятий':g.lessons})),['group','Занятий']);}
 if(changes.length){const details=node('details'),summary=node('summary','Что изменится в расписании'),list=node('div',undefined,'scroll');details.append(summary,list);root.append(details);
 for(const ch of changes){const r=ch.after||ch.before;let text=({added:'Добавится',changed:'Изменится',cancelled:'Отменится'}[ch.kind])+': '+r.group+' · '+r.date+' · '+r.start+' · '+r.subject+' · кабинет '+(r.room||'не указан');if(ch.kind==='changed')text+='\n'+ch.fields.map(f=>(labels[f]||f)+': '+(ch.before[f]||'—')+' → '+(ch.after[f]||'—')).join('\n');list.append(node('p',text,'message-text'));}}
 $('reviewConsent').hidden=!job.requires_review;$('publishControls').hidden=false;$('publish').disabled=!!job.requires_review;
 if(job.requires_review)root.append(node('p','Проверьте спорные совпадения в разделе «Что изменится в расписании» и подтвердите выбор ниже.','warning'));
}
function updatePublish(){
  $('publish').disabled=!job||!!job.publication||(job.requires_review&&!$('approve').checked);
}
$('approve').onchange=updatePublish;
$('importForm').onsubmit=async event=>{
  event.preventDefault();
  if($('upload').disabled)return;
  clearImport();
  const file=$('file').files[0];
  if(!file)return importNotice('Выберите файл расписания.',true);
  importBusy(true);
  try{
    const options=importOptions(),form=new FormData();
    form.append('file',file);
    form.append('options',JSON.stringify(options));
    form.append('publish','false');
    importNotice('Проверяем файл…');
    job=await api('/api/import',form);
    $('importNotice').hidden=true;
    importPreview();
    $('preview').scrollIntoView({block:'nearest'});
  }catch(error){
    clearImport();
    importNotice(error instanceof TypeError?'Не удалось проверить файл. Проверьте соединение и повторите проверку.':error.message,true);
  }finally{
    importBusy(false);
  }
};
$('publish').onclick=async()=>{
  if(!job||job.publication||$('publish').disabled)return;
  $('publish').disabled=true;
  importBusy(true);
  importNotice('Добавляем расписание в бот…');
  try{
    const publication=await api('/api/import/'+job.id+'/publish',{approve_ambiguous:$('approve').checked});
    job.publication=publication;
    $('publishControls').hidden=true;
    $('importNotice').hidden=true;
    const dates=weekRange(job.import_info?.week_start||AdminForms.monday($('weekStart').value));
    result('preview',publication.changed?'Расписание за '+dates+' добавлено в бот.':'Расписание за '+dates+' уже добавлено. Повторных уведомлений не будет.');
    try{
      await refresh();
    }catch{
      importNotice('Расписание сохранено. Чтобы увидеть обновлённый список, обновите страницу и войдите в панель.',true);
    }
  }catch(error){
    importNotice(error instanceof TypeError?'Сервер не подтвердил публикацию. Проверьте предыдущие загрузки перед повтором.':error.message,true);
  }finally{
    importBusy(false);
    updatePublish();
  }
};
const groupMatch=node('p'),groupSelection=node('p');
groupMatch.setAttribute('role','status');
groupSelection.setAttribute('role','status');
groupSelection.className='message-text';
$('groupChoices').after(groupMatch,groupSelection);
function filterGroups(){
  const term=$('groupSearch').value.trim().toLocaleLowerCase('ru');
  let matches=0;
  for(const label of $('groupChoices').children){
    label.hidden=!label.textContent.toLocaleLowerCase('ru').includes(term);
    if(!label.hidden)matches++;
  }
  $('groupChoices').hidden=!matches;
  groupMatch.hidden=!!matches;
  groupMatch.textContent=matches?'':$('groupChoices').childElementCount?
    'Группа не найдена. Измените запрос или очистите поиск.':'Сначала загрузите расписание с названиями групп.';
}
$('groupSearch').oninput=filterGroups;
function audience(){const kind=$('audienceKind').value;const values=kind==='users'?$('audienceIds').value:[...document.querySelectorAll(kind==='groups'?'[name="audienceGroup"]:checked':'[name="audienceRole"]:checked')].map(el=>el.value);return AdminForms.audience(kind,values);}
function updateNewsAction(){
 const editing=Boolean(contentEditing.news),later=$('newsTiming').value==='later';
 const shortcut=$('previousAudienceGroup');
 shortcut.hidden=editing||Boolean($('audienceKind').value)||!previousAudienceGroup
   ||!(state.groups||[]).some(group=>group.name===previousAudienceGroup);
 if(!shortcut.hidden)shortcut.textContent='Снова выбрать группу '+previousAudienceGroup;
 let selected;
 try{selected=audience();}catch{selected=null;}
 groupSelection.hidden=selected?.kind!=='groups';
 groupSelection.textContent=groupSelection.hidden?'':'Выбранные группы — '+selected.values.join(', ');
 $('saveNews').textContent=AdminForms.announcementAction(selected,{editing,later});
}
$('audienceKind').onchange=()=>{
 for(const [id,kind] of [['audienceGroups','groups'],['audienceRoles','roles'],['audienceUsers','users']])$(id).hidden=$('audienceKind').value!==kind;
 updateNewsAction();
};
$('newsTiming').onchange=()=>{
 const later=$('newsTiming').value==='later';
 $('newsAtLabel').hidden=!later;$('newsAt').required=later;updateNewsAction();
};
$('groupChoices').onchange=updateNewsAction;
$('audienceRoles').onchange=updateNewsAction;
$('audienceIds').oninput=updateNewsAction;
$('previousAudienceGroup').onclick=()=>{
 const choices=[...document.querySelectorAll('[name="audienceGroup"]')];
 if(!choices.some(input=>input.value===previousAudienceGroup))return;
 for(const input of choices)input.checked=input.value===previousAudienceGroup;
 $('audienceKind').value='groups';$('groupSearch').value='';filterGroups();
 $('audienceKind').onchange();
};
function announcementBody(){return AdminForms.announcement({title:$('newsTitle').value,body:$('newsBody').value,timing:$('newsTiming').value,at:$('newsAt').value,audience:audience()});}
function eventBody(){return AdminForms.event({title:$('eventTitle').value,body:$('eventBody').value,place:$('eventPlace').value,at:$('eventAt').value});}
for(const kind of ['news','event']){
  const form=$(kind+'Form'),notice=$(kind+'Result'),save=$(kind==='news'?'saveNews':'saveEvent');
  form.addEventListener('input',()=>{
    if(!notice.hidden){notice.hidden=true;status('');}
  });
  form.onsubmit=wrap(async()=>{
    save.disabled=true;
    notice.classList.remove('warning');
    try{
      const body=kind==='news'?announcementBody():eventBody();
      const saved=await saveContent(kind,body);
      if(saved.error)notice.textContent=saved.message;
      notice.scrollIntoView({block:'nearest'});
      return saved;
    }catch(error){
      const message=error instanceof TypeError?'Нет ответа от сервера. Проверьте соединение и список публикаций перед повтором.':error.message;
      notice.classList.add('warning');
      notice.textContent=message;
      notice.hidden=false;
      notice.scrollIntoView({block:'nearest'});
      return {message,error:true};
    }finally{
      save.disabled=false;
    }
  });
}
for(const kind of ['news','event']){const note=node('p'),cancel=node('button','Не редактировать','secondary');note.id=kind+'EditNote';cancel.id=kind+'CancelEdit';cancel.type='button';cancel.hidden=true;cancel.onclick=()=>{if(confirm('Закрыть редактирование и очистить несохранённые поля?'))resetContent(kind);};$(kind==='news'?'saveNews':'saveEvent').before(note,cancel);}
function contentPreviews(){$('newsPreview').textContent=($('newsTitle').value||'Заголовок')+'\n\n'+($('newsBody').value||'Текст объявления');$('eventPreview').textContent=($('eventTitle').value||'Название')+'\n'+($('eventAt').value?dateText(new Date($('eventAt').value).getTime()/1000):'Дата и время')+'\n'+($('eventPlace').value?'Место: '+$('eventPlace').value+'\n':'')+'\n'+($('eventBody').value||'Описание');}
for(const id of ['newsTitle','newsBody','eventTitle','eventAt','eventPlace','eventBody'])$(id).oninput=contentPreviews;
for(const el of document.querySelectorAll('.browserTime'))el.textContent='Время по часам вашего браузера: '+Intl.DateTimeFormat().resolvedOptions().timeZone+'.';
const accessSection=node('section');accessSection.innerHTML='<h2>Выдать код для входа</h2><p>Отдельный одноразовый код каждому человеку. Группа назначается кодом.</p><label>Группа<select id="inviteGroup"><option value="">Сначала загрузите расписание</option></select></label><label>Роль<select id="inviteRole"><option value="student">Студент</option><option value="parent">Родитель</option><option value="teacher">Преподаватель</option></select></label><details><summary>Количество, срок и получатель</summary><div class="form-grid"><label>Количество кодов<input id="inviteCount" type="number" value="1" min="1" max="50"></label><label>Срок действия, часов<input id="inviteTtl" type="number" value="168" min="1" max="720"></label></div><label>VK ID получателя, необязательно<input id="inviteTarget" type="number"></label><label>Пометка<input id="inviteLabel" maxlength="100"></label></details><button id="issueInvites">Создать личные коды</button><textarea id="issuedCodes" readonly rows="4" placeholder="Код появится здесь один раз. Передайте его лично получателю."></textarea><button id="clearCodes" class="secondary">Скрыть коды</button><details><summary>Выданные коды и подтверждённые участники</summary><div id="invitesView" class="scroll"></div><label>Номер неиспользованного приглашения для отзыва<input id="revokeInviteId"></label><button id="revokeInvite" class="secondary">Отозвать код</button><div id="membersView" class="scroll"></div><label>VK ID участника для отзыва доступа<input id="revokeMemberId" type="number"></label><button id="revokeMember" class="secondary">Отозвать доступ</button></details>';$('catalog').prepend(accessSection);
const refreshBase=refresh;refresh=async function(){await refreshBase();table('invitesView',state.access_invites,['id','group_name','role','expires_at','used_by','revoked']);table('membersView',state.memberships,['user_id','group_name','role','active']);};
$('clearCodes').onclick=()=>{$('issuedCodes').value='';};
$('revokeInvite').onclick=wrap(async()=>{if(!$('revokeInviteId').value.trim())throw Error('Укажите номер приглашения.');await api('/api/access/invites/'+encodeURIComponent($('revokeInviteId').value)+'/revoke',{});await refresh();});
$('revokeMember').onclick=wrap(async()=>{if(!$('revokeMemberId').value)throw Error('Укажите VK ID участника.');if(!confirm('Закрыть этому участнику доступ к расписанию?'))return;await api('/api/access/users/'+encodeURIComponent($('revokeMemberId').value)+'/revoke',{});await refresh();});

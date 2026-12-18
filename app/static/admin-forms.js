(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory();else root.AdminForms=factory();})(globalThis,function(){
 'use strict';
 function collegeDate(timeZone,offset=0,now=new Date()){
  const date=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'2-digit',day:'2-digit'});
  const parts=Object.fromEntries(date.formatToParts(now).map(({type,value})=>[type,Number(value)]));
  return new Date(Date.UTC(parts.year,parts.month-1,parts.day+offset)).toISOString().slice(0,10);
 }
 function monday(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value))throw Error('Выберите неделю расписания.');const d=new Date(value+'T12:00:00');const local=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');if(Number.isNaN(d.getTime())||local(d)!==value)throw Error('Выберите неделю расписания.');d.setDate(d.getDate()-((d.getDay()+6)%7));return local(d);}
 function importOptions(input){const options={adapter:'college_week',week_start:monday(input.week),numbering:input.halves?'halves':'pairs'};
  if(input.mode==='bells'){const bells={};for(const line of input.bells.split(/\r?\n/).filter(s=>s.trim())){const match=line.match(/^\s*(\d{1,2}:\d{2})\s*[-–—]\s*(\d{1,2}:\d{2})\s*$/);if(!match)throw Error('Звонки: каждая строка должна выглядеть как 08:20–09:05.');const start=match[1].padStart(5,'0'),end=match[2].padStart(5,'0');if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(start)||!/^([01]\d|2[0-3]):[0-5]\d$/.test(end)||start>=end)throw Error('Проверьте время начала и окончания звонков.');if(start in bells)throw Error('Повторяется время начала '+start);bells[start]=end;}if(!Object.keys(bells).length)throw Error('Заполните расписание звонков.');options.bell_times=bells;}
  else{const minutes=Number(input.minutes);if(!Number.isInteger(minutes)||minutes<1||minutes>180)throw Error('Длительность должна быть от 1 до 180 минут.');options.lesson_minutes=minutes;}return options;
 }
 function audience(kind,selected){let values=selected||[];if(kind==='all')values=[];else if(kind==='users'){const raw=String(selected).trim().split(/[\s,;]+/).filter(Boolean);if(raw.some(v=>!/^\d+$/.test(v)||!Number.isSafeInteger(Number(v))||Number(v)<=0))throw Error('Укажите числовые VK ID через запятую.');values=raw.map(Number);}else if(!['groups','roles'].includes(kind))throw Error('Выберите получателей.');if(kind!=='all'&&!values.length)throw Error('Выберите хотя бы одного получателя.');return {kind,values:[...new Set(values)]};}
 function announcement(input,now=Date.now()/1000){const title=input.title.trim(),body=input.body.trim();if(!title||!body)throw Error('Заполните заголовок и текст объявления.');const later=input.timing==='later',at=later?new Date(input.at).getTime()/1000:now;if(!Number.isFinite(at)||later&&at<=now)throw Error('Для отложенной публикации выберите будущее время.');return {title,body,audience:input.audience,publish_at:at};}
 function event(input){const title=input.title.trim(),description=input.body.trim(),place=input.place.trim(),at=new Date(input.at);if(!title||!description||Number.isNaN(at.getTime()))throw Error('Заполните название, дату и описание мероприятия.');return {title,body:(place?'Место: '+place+'\n\n':'')+description,starts_at:at.toISOString()};}
 function memberStatus(active){return active===1?'Действует':active===0?'Отозван':'Неизвестно';}
 async function loadState(fetcher){
  const first=await fetcher('/api/state'),page=first.state_page;if(!page)return first;
  const keys=Object.keys(page.totals);let offset=page.offset;
  for(let more=page.has_more;more;){
   offset+=page.limit;const next=await fetcher('/api/state?offset='+offset+'&limit='+page.limit);
   if(next.current_version!==first.current_version||next.state_page?.offset!==offset||keys.some(k=>next.state_page.totals[k]!==page.totals[k]))throw Error('Данные изменились во время загрузки. Обновите список ещё раз.');
   for(const key of keys)first[key].push(...next[key]);more=next.state_page.has_more;
  }
  first.state_page={...page,has_more:false,loaded:true};return first;
 }
 const pendingMemory={};
 async function creationRequest(kind,body,storage,immediate=false){
  const intent={...body};if(immediate)delete intent.publish_at;
  const bytes=new TextEncoder().encode(JSON.stringify(intent));
  const signature=Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256',bytes))).map(b=>b.toString(16).padStart(2,'0')).join('');
  let previous=pendingMemory[kind];try{previous=JSON.parse(storage?.getItem('kesh-create-'+kind)||'null')||previous;}catch{}
  if(!previous||previous.signature!==signature||!/^[-\w]{16,80}$/.test(previous.operation_id||'')){
   previous={signature,operation_id:globalThis.crypto.randomUUID(),publish_at:body.publish_at};pendingMemory[kind]=previous;
   try{storage?.setItem('kesh-create-'+kind,JSON.stringify(previous));}catch{}
  }
  return {...body,...(immediate?{publish_at:previous.publish_at}:{}),operation_id:previous.operation_id};
 }
 function creationComplete(kind,storage){delete pendingMemory[kind];try{storage?.removeItem('kesh-create-'+kind);}catch{}}

 function announcementAction(selected,{editing,later}){
  if(!selected)return editing?'Сохранить изменения объявления':later?'Запланировать объявление':'Отправить объявление';
  const {kind,values}=selected;
  const action=editing?'Сохранить изменения · отправка':later?'Запланировать отправку':'Отправить';
  if(kind==='all')return action+' всем пользователям бота';
  if(kind==='groups')return action+(values.length===1?' группе '+values[0]:' выбранным группам ('+values.length+')');
  if(kind==='roles'){
   const names={student:'студентам',parent:'родителям',teacher:'преподавателям'};
   return action+' '+values.map(value=>names[value]).join(', ');
  }
  return action+(values.length===1?' пользователю VK '+values[0]:' выбранным пользователям VK ('+values.length+')');
 }
 return {collegeDate,monday,importOptions,audience,announcement,announcementAction,event,memberStatus,loadState,creationRequest,creationComplete};
});

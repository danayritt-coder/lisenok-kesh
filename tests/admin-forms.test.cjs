const test=require('node:test');
const assert=require('node:assert/strict');
const forms=require('../app/static/admin-forms.js');
test('quick dates follow the college clock at midnight, on Sundays and across New Year',()=>{
 const instant=new Date('2026-12-31T21:15:00Z');
 assert.equal(forms.collegeDate('Europe/Moscow',0,instant),'2027-01-01');
 assert.equal(forms.collegeDate('America/New_York',0,instant),'2026-12-31');
 assert.equal(forms.collegeDate('Europe/Moscow',1,instant),'2027-01-02');
 assert.equal(forms.monday(forms.collegeDate('Europe/Moscow',7,instant)),'2027-01-04');
 const sunday=new Date('2026-11-29T20:59:59Z');
 assert.equal(forms.monday(forms.collegeDate('Europe/Moscow',0,sunday)),'2026-11-23');
 assert.equal(forms.monday(forms.collegeDate('Europe/Moscow',7,sunday)),'2026-11-30');
});
test('any selected day maps to the explicitly chosen Monday across month/year boundaries',()=>{
 assert.equal(forms.monday('2026-11-26'),'2026-11-23');
 assert.equal(forms.monday('2027-01-01'),'2026-12-28');
 assert.equal(forms.monday('2026-11-23'),'2026-11-23');
 for(const day of ['', 'bad','2026-02-30'])assert.throws(()=>forms.monday(day));
});
test('college upload preserves confirmed timing and the selected week without date guessing',()=>{
 const input={week:'2026-11-26',mode:'duration',minutes:'45',halves:true};
 assert.deepEqual(forms.importOptions(input),{adapter:'college_week',week_start:'2026-11-23',numbering:'halves',lesson_minutes:45});
 for(const minutes of ['',0,181,'x',45.5])assert.throws(()=>forms.importOptions({...input,minutes}));
 assert.equal(forms.importOptions({...input,minutes:90,halves:false}).numbering,'pairs');
});
test('exact bell intervals preserve breaks and reject missing, repeated, backwards or invalid times',()=>{
 const input={week:'2026-11-23',mode:'bells',halves:true,bells:'08:20–09:05\n09:20–10:05'};
 assert.deepEqual(forms.importOptions(input).bell_times,{'08:20':'09:05','09:20':'10:05'});
 assert.ok(!('lesson_minutes' in forms.importOptions(input)));
 for(const bells of ['', '08:20–09:05\n08:20–09:10','25:00–26:00','09:00–08:20','bad'])assert.throws(()=>forms.importOptions({...input,bells}));
});
test('audience selection never turns an empty group/role/user list into a broadcast',()=>{
 assert.throws(()=>forms.audience('',[]));
 for(const kind of ['groups','roles','users'])assert.throws(()=>forms.audience(kind,[]));
 assert.deepEqual(forms.audience('groups',['TEST-101','TEST-101']),{kind:'groups',values:['TEST-101']});
 assert.deepEqual(forms.audience('roles',['student']),{kind:'roles',values:['student']});
 assert.deepEqual(forms.audience('all',['TEST-101']),{kind:'all',values:[]});
});
test('announcement action names the selected audience for immediate, scheduled and edited posts',()=>{
 const label=(kind,values,options={})=>forms.announcementAction(forms.audience(kind,values),options);
 assert.equal(label('all',[]),'Отправить всем пользователям бота');
 assert.equal(label('groups',['TEST-101']),'Отправить группе TEST-101');
 assert.equal(label('groups',['TEST-101','TEST-202'],{later:true}),'Запланировать отправку выбранным группам (2)');
 assert.equal(label('users','42;43'),'Отправить выбранным пользователям VK (2)');
 assert.equal(label('roles',['student','parent'],{editing:true}),'Сохранить изменения · отправка студентам, родителям');
 assert.equal(forms.announcementAction(null,{later:true}),'Запланировать объявление');
});
test('individual VK IDs are numeric, deduplicated and bounded to safe integers',()=>{
 assert.deepEqual(forms.audience('users','42, 43;42'),{kind:'users',values:[42,43]});
 for(const value of ['-42','abc','0','1.5','9999999999999999999'])assert.throws(()=>forms.audience('users',value));
});
test('announcement keeps multiline content and a scheduled time must be in the future',()=>{
 const input={title:' TEST title ',body:'TEST line 1\nTEST line 2',audience:{kind:'groups',values:['TEST-101']},timing:'now'};
 assert.equal(forms.announcement(input,100).publish_at,100);
 assert.equal(forms.announcement(input,100).body,input.body);
 assert.ok(forms.announcement({...input,timing:'later',at:'2026-12-01T10:00:00+03:00'},100).publish_at>100);
 assert.throws(()=>forms.announcement({...input,timing:'later',at:''},100));
 assert.throws(()=>forms.announcement({...input,timing:'later',at:'1970-01-01T00:01:00Z'},100));
 assert.throws(()=>forms.announcement({...input,title:' '},100));
});
test('event has an explicit instant, place and description without any notification request',()=>{
 const input={title:'TEST event',body:'TEST description',place:'TEST room 205',at:'2026-12-01T10:00:00+03:00'};
 assert.deepEqual(forms.event(input),{title:'TEST event',body:'Место: TEST room 205\n\nTEST description',starts_at:'2026-12-01T07:00:00.000Z'});
 for(const missing of ['title','body','at'])assert.throws(()=>forms.event({...input,[missing]:''}));
 assert.equal(forms.event({...input,place:''}).body,'TEST description');
});

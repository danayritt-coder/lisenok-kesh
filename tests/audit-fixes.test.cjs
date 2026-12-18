const test=require('node:test');
const assert=require('node:assert/strict');
const forms=require('../app/static/admin-forms.js');

test('membership state comes from active, and missing data is not a false negative',()=>{
 assert.equal(forms.memberStatus(1),'Действует');
 assert.equal(forms.memberStatus(0),'Отозван');
 assert.equal(forms.memberStatus(undefined),'Неизвестно');
});
test('all paginated groups and users are loaded before state is rendered',async()=>{
 const calls=[];
 const result=await forms.loadState(async url=>{
  calls.push(url);const offset=Number(new URL(url,'http://TEST').searchParams.get('offset')||0);
  return {current_version:7,groups:Array.from({length:Math.min(2,5-offset)},(_,i)=>({name:'TEST-'+(offset+i)})),
   users:offset?[]:[{id:42}],state_page:{offset,limit:2,totals:{groups:5,users:1},has_more:offset+2<5}};
 });
 assert.equal(result.groups.length,5);assert.equal(new Set(result.groups.map(g=>g.name)).size,5);
 assert.equal(result.users.length,1);assert.equal(calls.length,3);assert.equal(result.state_page.has_more,false);
});
test('a changed snapshot or total interrupts pagination instead of presenting mixed lists',async()=>{
 for(const change of ['version','total']){
  let count=0;
  await assert.rejects(()=>forms.loadState(async()=>{
   count++;return {current_version:count>1&&change==='version'?8:7,groups:[{name:'TEST'}],state_page:{offset:count===1?0:2,limit:2,totals:{groups:count>1&&change==='total'?6:5},has_more:true}};
  }),/изменились/);
 }
});
function storage(){const items=new Map();return {getItem:key=>items.get(key)||null,setItem:(key,value)=>items.set(key,value),removeItem:key=>items.delete(key)};}
test('retry after an unknown create result retains operation ID and the original immediate publication time',async()=>{
 const cache=storage(),first={title:'TEST',body:'TEST text',audience:{kind:'all',values:[]},publish_at:1000};
 const a=await forms.creationRequest('news',first,cache,true);
 const b=await forms.creationRequest('news',{...first,publish_at:1100},cache,true);
 assert.equal(a.operation_id,b.operation_id);assert.equal(b.publish_at,1000);
 assert.ok(!cache.getItem('kesh-create-news').includes('TEST text')); // no draft text is stored
 forms.creationComplete('news',cache);
 const intentional=await forms.creationRequest('news',first,cache,true);
 assert.notEqual(intentional.operation_id,a.operation_id);
 forms.creationComplete('news',cache);
});
test('different intended content receives a different key, with safe in-memory fallback when storage is unavailable',async()=>{
 const cache={getItem(){throw Error('TEST storage disabled');},setItem(){throw Error('TEST storage disabled');},removeItem(){}};
 const body={title:'TEST event',body:'TEST description',starts_at:'2026-12-01T10:00:00Z'};
 const a=await forms.creationRequest('event',body,cache);
 const retry=await forms.creationRequest('event',body,cache);
 assert.equal(a.operation_id,retry.operation_id);
 const other=await forms.creationRequest('event',{...body,body:'TEST other'},cache);
 assert.notEqual(a.operation_id,other.operation_id);
 forms.creationComplete('event',cache);
});

const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createScanner,addToCommunity,bridgeError,chatLink}=require('../app/miniapp_static/scanner-core.js');
function storage(){const map=new Map();return {getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};}
test('native scan forwards its data to the configured community',async()=>{
  const calls=[],states=[];
  const bridge={send:async(method,args)=>{calls.push([method,args]);return method==='VKWebAppOpenCodeReader'?{code_data:'LISENOK:NAV:1:TEST-entry'}:{result:true};}};
  const scan=createScanner({bridge,groupId:12345,storage:storage(),requestId:()=> 'TEST-request-000001',onState:s=>states.push(s.value)});
  await scan.scan();
  assert.deepEqual(calls.map(c=>c[0]),['VKWebAppOpenCodeReader','VKWebAppAllowMessagesFromGroup','VKWebAppSendPayload']);
  assert.equal(calls[2][1].group_id,12345);assert.equal(calls[2][1].payload.code_data,'LISENOK:NAV:1:TEST-entry');
  assert.equal(calls[2][1].payload.action,'nav_scan');assert.equal(states.at(-1),'sent');assert.equal(scan.hasPending(),false);
});
test('uncertain delivery retry uses the same request ID',async()=>{
  let attempts=0;const ids=[];
  const bridge={send:async(method,args)=>{if(method==='VKWebAppSendPayload'){ids.push(args.payload.request_id);if(++attempts===1)throw Error('TEST disconnected');}return {result:true};}};
  const scanner=createScanner({bridge,groupId:12345,storage:storage(),requestId:()=> 'TEST-request-000002'});
  await scanner.sendCode('TEST code');assert.equal(scanner.hasPending(),true);
  await scanner.retry();assert.deepEqual(ids,['TEST-request-000002','TEST-request-000002']);assert.equal(scanner.hasPending(),false);
});
test('message permission refusal never sends the payload',async()=>{
  const calls=[],states=[];
  const scanner=createScanner({groupId:12345,storage:storage(),requestId:()=> 'TEST-request-000003',onState:s=>states.push(s),bridge:{send:async(m)=>{calls.push(m);return {result:false};}}});
  await scanner.sendCode('TEST code');assert.deepEqual(calls,['VKWebAppAllowMessagesFromGroup']);assert.equal(states.at(-1).value,'error');
});
test('cancelled camera does not report a sent point',async()=>{
  const states=[];const scanner=createScanner({groupId:12345,onState:s=>states.push(s.value),bridge:{send:async()=>{throw Error('TEST cancelled');}}});
  await scanner.scan();assert.deepEqual(states,['scanning','error']);
});
test('scanner launched from chat stays open after VK accepts the payload',async()=>{
  const calls=[];
  const scanner=createScanner({groupId:12345,returnToChat:true,storage:storage(),requestId:()=> 'TEST-request-000006',bridge:{send:async(method,args)=>{calls.push([method,args]);return {result:true};}}});
  await scanner.sendCode('  TEST QR\n');
  assert.deepEqual(calls.map(x=>x[0]),['VKWebAppAllowMessagesFromGroup','VKWebAppSendPayload']);
  assert.equal(calls.at(-1)[1].payload.code_data,'TEST QR');
});
test('failed transmission stays on screen even when return to chat is requested',async()=>{
  const calls=[];
  const scanner=createScanner({groupId:12345,returnToChat:true,storage:storage(),requestId:()=> 'TEST-request-000007',bridge:{send:async(method)=>{calls.push(method);if(method==='VKWebAppSendPayload')throw {error_data:{error_code:8}};return {result:true};}}});
  await scanner.sendCode('TEST QR');
  assert.equal(calls.includes('VKWebAppClose'),false);assert.equal(scanner.hasPending(),true);
});
test('legacy return hash never triggers automatic close for unknown codes',async()=>{
  const states=[];
  const scanner=createScanner({groupId:12345,returnToChat:true,storage:storage(),requestId:()=> 'TEST-request-000008',onState:s=>states.push(s),bridge:{send:async(method)=>{if(method==='VKWebAppClose')throw Error('TEST close unavailable');return {result:true};}}});
  await scanner.sendCode('TEST QR');
  assert.equal(states.at(-1).value,'sent');assert.equal(scanner.hasPending(),false);
  assert.equal(states.at(-1).detail,'');
});
test('direct launches do not close an unrelated previous screen',async()=>{
  const calls=[];
  const scanner=createScanner({groupId:12345,storage:storage(),requestId:()=> 'TEST-request-000009',bridge:{send:async(method)=>{calls.push(method);return {result:true};}}});
  await scanner.sendCode('TEST QR');assert.equal(calls.includes('VKWebAppClose'),false);
  assert.equal(chatLink(12345),'https://vk.com/im?sel=-12345');assert.equal(chatLink(-12345),'');
});
test('nested VK payload error identifies the failed method and retains retry',async()=>{
  const states=[],store=storage();let fail=true;const requests=[];
  const bridge={send:async(method,args)=>{
    if(method==='VKWebAppSendPayload'){
      requests.push(args.payload.request_id);
      if(fail)throw {error_type:'api_error',error_data:{error_code:15,error_reason:'TEST app is not installed in community'}};
    }
    return {result:true};
  }};
  const scanner=createScanner({bridge,groupId:12345,storage:store,requestId:()=> 'TEST-request-000004',onState:s=>states.push(s)});
  await scanner.sendCode('TEST QR');
  assert.equal(scanner.hasPending(),true);
  assert.match(states.at(-1).detail,/15/);
  assert.match(states.at(-1).detail,/TEST app is not installed/);
  assert.match(states.at(-1).detail,/VKWebAppSendPayload/);
  const restored=createScanner({bridge,groupId:12345,storage:store,onState:s=>states.push(s)});
  fail=false;await restored.retry();
  assert.deepEqual(requests,['TEST-request-000004','TEST-request-000004']);
  assert.equal(states.at(-1).value,'sent');
});
test('permission errors are distinguished from payload errors',async()=>{
  const states=[];
  const scanner=createScanner({groupId:12345,requestId:()=> 'TEST-request-000005',onState:s=>states.push(s),bridge:{send:async()=>{throw {error_data:{error_code:4,error_reason:'TEST permission unavailable'}};}}});
  await scanner.sendCode('TEST QR');
  assert.match(states.at(-1).detail,/VKWebAppAllowMessagesFromGroup/);
  assert.doesNotMatch(states.at(-1).detail,/VKWebAppSendPayload/);
});
test('connection uses official chooser and verifies the selected community',async()=>{
  const calls=[];
  const result=await addToCommunity({send:async(method,args)=>{calls.push([method,args]);return {group_id:12345};}},12345);
  assert.deepEqual(calls,[['VKWebAppAddToCommunity',{}]]);assert.equal(result.group_id,12345);
  await assert.rejects(addToCommunity({send:async()=>({group_id:99999})},12345),/Выбрано другое сообщество/);
  await assert.rejects(addToCommunity({send:async()=>{throw {error_data:{error_code:15,error_reason:'TEST unavailable'}};}},12345),/Код VK: 15/);
});
test('community IDs encoded as decimal strings compare as IDs',async()=>{
  const result=await addToCommunity({send:async()=>({group_id:'12345'})},12345);
  assert.deepEqual(result,{group_id:12345});
  await assert.rejects(addToCommunity({send:async()=>({group_id:'99999'})},12345),/ID 99999.*ID 12345/);
});
test('missing or malformed IDs are not described as selection of another community',async()=>{
  for(const raw of [undefined,null,true,0,-12345,'','12345x',{},'9007199254740993']){
    await assert.rejects(addToCommunity({send:async()=>({group_id:raw})},12345),error=>{
      assert.match(error.message,/VK не вернул корректный номер/);
      assert.equal(error.message.startsWith('Выбрано другое'),false);
      return true;
    });
  }
});
test('diagnostics do not expose tokens or dump response objects',()=>{
  const error={error_data:{error_code:15,error_reason:'TEST access_token=TEST_SECRET sign=TEST_SIGNATURE code=TEST_CODE vk1.TEST_TOKEN'},access_token:'TEST_OUTER_SECRET'};
  const output=bridgeError(error,'VKWebAppSendPayload');
  for(const secret of ['TEST_SECRET','TEST_SIGNATURE','TEST_CODE','vk1.TEST_TOKEN','TEST_OUTER_SECRET'])assert.equal(output.includes(secret),false);
  const nested=bridgeError({error_data:{error_code:3,error_reason:{error_code:100,error_msg:'TEST nested API reason',request_params:[{key:'access_token',value:'TEST_NESTED_SECRET'}]}}},'VKWebAppSendPayload');
  assert.match(nested,/Код VK: 100/);assert.match(nested,/TEST nested API reason/);assert.equal(nested.includes('TEST_NESTED_SECRET'),false);
});

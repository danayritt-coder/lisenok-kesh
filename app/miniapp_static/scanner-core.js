(function(root){
  'use strict';
  function bridgeError(error,method){
    const data=error?.error_data||error?.error||error||{};
    const reason=data.error_reason&&typeof data.error_reason==='object'?data.error_reason:null;
    const rawCode=reason?.error_code??data.error_code??error?.error_code;
    const code=typeof rawCode==='number'||typeof rawCode==='string'&&/^[\w.-]{1,40}$/.test(rawCode)?String(rawCode):'';
    const rawDetail=reason?.error_msg||(typeof data.error_reason==='string'?data.error_reason:'')||data.error_description||data.error_msg||error?.message;
    const detail=typeof rawDetail==='string'?rawDetail
      .replace(/\b(?:access_token|sign|key|code)=[^\s&]+/gi,'[скрыто]')
      .replace(/vk1\.[\w.-]+/g,'[скрыто]').slice(0,220):'';
    const label={VKWebAppAllowMessagesFromGroup:'Не удалось получить разрешение на сообщения.',VKWebAppSendPayload:'Не удалось передать QR сообществу.',VKWebAppAddToCommunity:'Не удалось подключить сообщество.'}[method]||'Ошибка VK.';
    return label+(code?' Код VK: '+code+'.':'')+(detail?' '+detail:'')+' Этап: '+method+'.';
  }
  async function addToCommunity(bridge,groupId){
    if(!Number.isSafeInteger(groupId)||groupId<=0)throw Error('Сообщество бота не настроено.');
    let result;
    try{result=await bridge.send('VKWebAppAddToCommunity',{});}
    catch(error){throw Error(bridgeError(error,'VKWebAppAddToCommunity'));}
    const raw=result?.group_id;
    const selected=typeof raw==='number'?raw:typeof raw==='string'&&/^\d+$/.test(raw.trim())?Number(raw.trim()):NaN;
    if(!Number.isSafeInteger(selected)||selected<=0)throw Error('VK не вернул корректный номер выбранного сообщества. Установку подтвердить не удалось. Это не означает, что выбрано другое сообщество.');
    if(selected!==groupId)throw Error('Выбрано другое сообщество: ID '+selected+'. Для этого бота нужно сообщество с ID '+groupId+'. Повторите выбор.');
    return {group_id:selected};
  }
  function chatLink(groupId){
    return Number.isSafeInteger(groupId)&&groupId>0?'https://vk.com/im?sel=-'+groupId:'';
  }
  function createScanner({bridge,groupId,storage,requestId=()=>crypto.randomUUID().replaceAll('-',''),onState=()=>{},onCode=()=>{}}){
    let pending=null,busy=false;
    try{pending=JSON.parse(storage?.getItem('lisenok-nav-pending')||'null');}catch{}
    if(!pending||typeof pending.code_data!=='string'||!/^[-\w]{16,80}$/.test(pending.request_id||''))pending=null;
    function state(value,detail=''){onState({value,detail,pending:!!pending});}
    function remember(){try{pending?storage?.setItem('lisenok-nav-pending',JSON.stringify(pending)):storage?.removeItem('lisenok-nav-pending');}catch{}}
    async function sendCode(text,repeat=false){
      if(busy)return;busy=true;
      let method='VKWebAppAllowMessagesFromGroup';
      try{
        if(!Number.isSafeInteger(groupId)||groupId<=0)throw Error('Сообщество для сканера ещё не настроено.');
        if(typeof text!=='string'||!text.trim()||text.length>2000)throw Error('Сканер не получил корректный QR.');
        text=text.trim();
        // Show the local route before asking VK to deliver the copy to the bot.
        onCode(text,repeat);
        if(!pending||pending.code_data!==text){pending={v:1,action:'nav_scan',code_data:text,request_id:requestId()};remember();}
        state('sending');
        const allowed=await bridge.send('VKWebAppAllowMessagesFromGroup',{group_id:groupId});
        if(allowed?.result!==true)throw Error('Разрешите сообщения сообщества, чтобы получить маршрут в боте.');
        method='VKWebAppSendPayload';
        const result=await bridge.send('VKWebAppSendPayload',{group_id:groupId,payload:pending});
        if(result?.result!==true)throw Error('VK не подтвердил передачу кода. Повторите отправку.');
        pending=null;remember();state('sent');
      }catch(error){state('error',bridgeError(error,method));}
      finally{busy=false;}
    }
    return {
      async scan(){
        if(busy)return;
        busy=true;
        state('scanning');
        try{const data=await bridge.send('VKWebAppOpenCodeReader');busy=false;await sendCode(data.code_data);}
        catch{state('error','Сканирование отменено или камера недоступна. Откройте сканер в мобильном приложении VK.');}
        finally{busy=false;}
      },
      sendCode,
      async retry(){if(pending)await sendCode(pending.code_data,true);},
      hasPending(){return !!pending;}
    };
  }
  root.LisenokScanner={createScanner,addToCommunity,bridgeError,chatLink};
  if(typeof module!=='undefined'&&module.exports)module.exports=root.LisenokScanner;
})(globalThis);

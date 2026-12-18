"""VK Mini App -> VKWebAppSendPayload -> authenticated app_payload -> bot.

The public scanner is static. It holds no bot/admin tokens and makes no direct
requests to a local laptop. User/app identity comes from VK's trusted event,
not from IDs claimed by JavaScript or by the QR contents.
"""
import json
import os
import re
import time
from urllib.parse import urlparse,parse_qs,unquote
from .domain import ValidationError

CODE=r'[A-Za-z0-9_-]{1,80}'


def app_id(c,settings=None):
    row=c.execute("SELECT value FROM app_settings WHERE key='vk_mini_app_id'").fetchone()
    value=row[0] if row else getattr(settings,'vk_mini_app_id',os.getenv('VK_MINI_APP_ID','0'))
    try:return max(0,int(value))
    except (ValueError,TypeError):return 0


def open_button(c,settings=None,*,room=None,accessible=False):
    from .bot import button
    key=app_id(c,settings)
    group=getattr(settings,'vk_group_id',int(os.getenv('VK_GROUP_ID','0')))
    if key>0 and group>0:
        fragment='scan&return=chat'
        if room:
            from .navigation import resolve_room
            from .navigation_photo_plan import public_destinations
            try:
                # Only a public destination key, never the group, student or lesson.
                node=resolve_room(c,room)['node_id']
                if node in public_destinations():
                    fragment+='&to='+node
            except ValidationError:
                pass
        if accessible:fragment+='&accessible=1'
        return {'action':{'type':'open_app','label':'Сканировать QR','app_id':key,'owner_id':-group,'hash':fragment}}
    return button('Сканировать QR',positive=True)


def checkpoint_text(text,group_id,mini_app_id,base_url=''):
    if not isinstance(text,str) or not 1<=len(text)<=2000:
        raise ValidationError('В сканере не получен корректный QR')
    if re.fullmatch('LISENOK:NAV:1:'+CODE,text):return text.split(':',3)[3]
    p=urlparse(text)
    if p.scheme not in ('http','https') or p.username or p.password:
        raise ValidationError('Это не навигационный QR колледжа')
    if p.hostname in ('vk.com','vk.ru','m.vk.com','m.vk.ru','vk.me','www.vk.com'):
        match=re.fullmatch(r'/app(\d+)(?:_-(\d+))?/?',p.path)
        if match:
            if int(match[1])!=mini_app_id or match[2] and int(match[2])!=group_id:
                raise ValidationError('QR другого приложения или сообщества')
            values=parse_qs(p.fragment).get('point',[])
            if len(values)==1 and re.fullmatch(CODE,values[0]):return values[0]
        if p.path.rstrip('/') in (f'/club{group_id}',f'/write-{group_id}'):
            refs=parse_qs(p.query).get('ref',[])
            if len(refs)==1 and re.fullmatch('qr_'+CODE,refs[0]):return refs[0][3:]
    if base_url:
        base=urlparse(base_url);prefix=base.path.rstrip('/')+'/n/'
        if (p.scheme,p.netloc)==(base.scheme,base.netloc) and p.path.startswith(prefix):
            code=unquote(p.path[len(prefix):])
            if re.fullmatch(CODE,code):return code
    raise ValidationError('В QR не найдена точка этого колледжа. Отсканируйте код с подписью места.')


def process_payload(db,settings,body):
    from .navigation import configured_base_url
    from .service import enqueue
    from .bot import keyboard_for
    from .access import membership,can_view
    from .wayfinding import arrive
    obj=body.get('object',{})
    if not isinstance(obj,dict) or body.get('group_id')!=settings.vk_group_id:return 'ok'
    uid=obj.get('user_id');source_app=obj.get('app_id');event=body.get('event_id')
    if type(uid) is not int or uid<=0 or not isinstance(event,str) or not 1<=len(event)<=200:return 'ok'
    with db.read() as c:expected=app_id(c,settings)
    if expected<=0 or type(source_app) is not int or source_app!=expected:return 'ok'
    data=obj.get('payload')
    try:
        if isinstance(data,str) and len(data)<=4000:data=json.loads(data)
    except (ValueError,TypeError):return 'ok'
    if not isinstance(data,dict) or set(data)!={'v','action','code_data','request_id'} or type(data.get('v')) is not int or data['v']!=1 or data.get('action')!='nav_scan':return 'ok'
    request_id=data.get('request_id')
    if not isinstance(request_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',request_id):return 'ok'
    receipt=f'miniapp:{uid}:{request_id}'
    with db.tx() as c:
        if c.execute('SELECT 1 FROM callback_events WHERE id IN (?,?)',(event,receipt)).fetchone():return 'ok'
        now=time.time();key=f'miniapp:{uid}'
        limit=c.execute('SELECT * FROM rate_limits WHERE key=?',(key,)).fetchone()
        if limit and now-limit['window']<60 and limit['count']>=20:return 'ok'
        if not limit or now-limit['window']>=60:c.execute('INSERT OR REPLACE INTO rate_limits VALUES(?,?,1)',(key,now))
        else:c.execute('UPDATE rate_limits SET count=count+1 WHERE key=?',(key,))
        c.execute('INSERT OR IGNORE INTO callback_events VALUES(?,?),(?,?)',(event,now,receipt,now))
        c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)',(uid,))
        # A trusted user-requested app action requests this reply. VK still
        # enforces message permission and the transport records 901/902.
        c.execute('UPDATE users SET allowed=1 WHERE id=?',(uid,))
        try:
            code=checkpoint_text(data.get('code_data'),settings.vk_group_id,expected,configured_base_url(c,settings))
            from datetime import datetime
            from zoneinfo import ZoneInfo
            answer=arrive(c,uid,code,method='miniapp',now=datetime.now(ZoneInfo(settings.timezone)))
        except ValidationError as e:
            answer='Не удалось определить начальную точку.\n'+str(e)
        member=membership(c,uid)
        enqueue(c,uid,receipt,answer,keyboard=keyboard_for(c,uid,timezone=settings.timezone,settings=settings),access_group=member['group_name'] if member and can_view(c,uid) else None)
    return 'ok'

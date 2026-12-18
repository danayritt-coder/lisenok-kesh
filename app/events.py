import time
import json
from fastapi import HTTPException
from .domain import ValidationError
from .bot import respond, keyboard_for, payload_text
from .service import enqueue


def qr_reference(body,message):
    """A VK dialog link is attribution on an event, not a scan webhook."""
    obj=body.get('object',{})
    for container in (message,obj,body):
        ref=container.get('ref')
        if isinstance(ref,str) and ref.startswith('qr_'):
            return ref[3:]
    return None


def text_with_qr(c,uid,body,message,text):
    code=qr_reference(body,message)
    if code is None:
        return text
    try:
        payload=json.loads(message.get('payload','{}')) if isinstance(message.get('payload'),str) else message.get('payload',{})
    except (ValueError,TypeError):
        payload={}
    previous=c.execute('SELECT last_qr_code FROM users WHERE id=?',(uid,)).fetchone()[0]
    # Repeated attribution must not replace subsequent destination/page buttons.
    explicit=isinstance(payload,dict) and payload.get('action') in ('ui','group','groups_page')
    if explicit and previous==code:
        return text
    if explicit and previous!=code:
        from .flow import state
        view,_,_=state(c,uid)
        if payload.get('action')=='ui' and view in ('rooms','lesson_destinations','teachers'):
            from .navigation import scan
            try:
                scan(c,uid,code)
            except ValidationError:
                # Show the invalid QR instead of using the previous position.
                return 'qr '+code
            return text
    if previous!=code or text.casefold() in ('начать','start','навигация',''):
        return 'qr '+code
    return text


def process_event(db, settings, body):
    """Process an event only after the caller authenticates its VK source."""
    kind = body.get('type')
    if kind=='app_payload':
        from .miniapp import process_payload
        return process_payload(db,settings,body)
    if kind not in ('message_new', 'message_allow', 'message_deny'):
        return 'ok'
    event_id = body.get('event_id')
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 200:
        raise HTTPException(422, 'event_id required')
    obj = body.get('object', {})
    if not isinstance(obj, dict):
        raise HTTPException(422)
    message = obj.get('message', {}) if kind == 'message_new' else obj
    if not isinstance(message, dict):
        raise HTTPException(422)
    user_id = message.get('from_id') if kind == 'message_new' else message.get('user_id')
    if type(user_id) is not int or user_id <= 0:
        raise HTTPException(422)
    # Ignore group chats and outgoing messages to avoid loops/spoofed peers.
    if kind == 'message_new' and (message.get('peer_id') != user_id or message.get('out', 0)):
        return 'ok'
    with db.tx() as c:
        if c.execute('SELECT 1 FROM callback_events WHERE id=?', (event_id,)).fetchone():
            return 'ok'
        c.execute('INSERT INTO callback_events VALUES(?,?)', (event_id, time.time()))
        c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)', (user_id,))
        if kind in ('message_allow', 'message_deny'):
            c.execute('UPDATE users SET allowed=? WHERE id=?', (int(kind == 'message_allow'), user_id))
            if kind=='message_allow':
                code=qr_reference(body,message)
                if code is not None:
                    answer=respond(c,user_id,'qr '+code,settings.timezone)
                    enqueue(c,user_id,'callback:'+event_id,answer,keyboard=keyboard_for(c,user_id,timezone=settings.timezone,settings=settings))
                else:
                    from .flow import start_message
                    start_message(c,user_id)
            return 'ok'
        # Per-user flood control; persist dedup receipt and drop excess replies.
        key, now = f'vk:{user_id}', time.time()
        r = c.execute('SELECT * FROM rate_limits WHERE key=?', (key,)).fetchone()
        if r and now-r['window'] < 60 and r['count'] >= 20:
            return 'ok'
        if not r or now-r['window'] >= 60:
            c.execute('INSERT OR REPLACE INTO rate_limits VALUES(?,?,1)', (key, now))
        else:
            c.execute('UPDATE rate_limits SET count=count+1 WHERE key=?', (key,))
        text = str(message.get('text', ''))[:2000]
        text = payload_text(c,message.get('payload'),text)
        text=text_with_qr(c,user_id,body,message,text)
        try:
            from .access import secret_context,can_view,membership
            with secret_context(settings.access_secret or settings.admin_token):
                answer = respond(c, user_id, text, settings.timezone)
        except (ValidationError, ValueError):
            answer = 'Проверьте дату, QR-код или маршрут. Нажмите «Помощь».'
        from .access import can_view,membership
        m=membership(c,user_id)
        enqueue(c, user_id, 'callback:' + event_id, answer, keyboard=keyboard_for(c,user_id,timezone=settings.timezone,settings=settings),access_group=m['group_name'] if m and can_view(c,user_id) else None)
    return 'ok'

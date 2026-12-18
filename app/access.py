"""Curator-issued, single-use invitations. Never persist raw activation codes."""
import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
import json
from contextlib import contextmanager
from contextvars import ContextVar
from .domain import ValidationError

_secret=ContextVar('activation_secret',default=None)


@contextmanager
def secret_context(value):
    token=_secret.set(value)
    try:
        yield
    finally:
        _secret.reset(token)


def digest(code,secret=None):
    key=secret or _secret.get() or os.getenv('ACCESS_CODE_SECRET') or os.getenv('ADMIN_TOKEN','')
    if len(key)<32:
        raise ValidationError('Секрет кодов доступа не настроен администратором')
    return hmac.new(key.encode(),code.encode(),hashlib.sha256).hexdigest()


def membership(c,uid):
    return c.execute('SELECT * FROM memberships WHERE user_id=? AND active=1 AND group_name IN (SELECT name FROM listed_groups)',(uid,)).fetchone()


def can_view(c,uid,group=None):
    m=membership(c,uid)
    user=c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()
    return bool(m and user and user[0]==m['role'] and (group is None or group==m['group_name']))


def bind(c,uid):
    m=membership(c,uid)
    if not m:
        return False
    c.execute('UPDATE users SET role=?,verified=1 WHERE id=?',(m['role'],uid))
    c.execute('DELETE FROM subscriptions WHERE user_id=?',(uid,))
    c.execute('INSERT INTO subscriptions VALUES(?,?)',(uid,m['group_name']))
    return True


def grant(c,uid,group,role,invite_id=None,now=None):
    from .service import audit
    now=time.time() if now is None else now
    if role not in ('student','teacher','parent') or not c.execute('SELECT 1 FROM listed_groups WHERE name=?',(group,)).fetchone():
        raise ValidationError('Укажите существующую группу и допустимую роль')
    c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)',(uid,))
    c.execute('INSERT INTO memberships VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET group_name=excluded.group_name,role=excluded.role,active=1,granted_at=excluded.granted_at,invite_id=excluded.invite_id',(uid,group,role,1,now,invite_id))
    bind(c,uid)
    audit(c,'access','membership.grant',{'user':uid,'group':group,'role':role,'invite':invite_id})


def issue(c,group,role='student',count=1,ttl_hours=168,target_vk_id=None,label='',secret=None,now=None,profile=None):
    from .service import audit
    now=time.time() if now is None else now
    if role not in ('student','teacher','parent') or type(count) is not int or not 1<=count<=50 or type(ttl_hours) is not int or not 1<=ttl_hours<=720:
        raise ValidationError('Роль student/teacher/parent, количество 1..50, срок 1..720 часов')
    if target_vk_id is not None and (type(target_vk_id) is not int or target_vk_id<=0 or count!=1):
        raise ValidationError('Привязка к VK ID допустима для одного кода')
    if not isinstance(group,str) or not c.execute('SELECT 1 FROM listed_groups WHERE name=?',(group,)).fetchone():
        raise ValidationError('Группа не найдена')
    if not isinstance(label,str) or len(label)>100:
        raise ValidationError('Пометка до 100 символов')
    from .profile import validate_profile
    profile=validate_profile({} if profile is None else profile)
    if profile and count!=1:
        raise ValidationError('Данные конкретного ученика указываются для одного приглашения')
    result=[]
    for _ in range(count):
        while True:
            code=f'{secrets.randbelow(10**12):012d}'
            hashed=digest(code,secret)
            if not c.execute('SELECT 1 FROM access_invites WHERE code_hash=?',(hashed,)).fetchone():
                break
        key=str(uuid.uuid4())
        expires=now+ttl_hours*3600
        c.execute('INSERT INTO access_invites(id,code_hash,group_name,role,target_vk_id,label,expires_at,created_at,profile_data) VALUES(?,?,?,?,?,?,?,?,?)',(key,hashed,group,role,target_vk_id,label,expires,now,json.dumps(profile,ensure_ascii=False)))
        result.append({'id':key,'code':code,'group':group,'role':role,'expires_at':expires})
    audit(c,'admin','invites.issue',{'count':count,'group':group,'role':role,'target_vk_id':target_vk_id})
    return result


def redeem(c,uid,text,secret=None,now=None):
    from .service import audit
    now=time.time() if now is None else now
    record=c.execute('SELECT * FROM activation_attempts WHERE user_id=?',(uid,)).fetchone()
    if record and record['locked_until']>now:
        return False,'Слишком много попыток. Повторите через 15 минут или обратитесь к куратору.'
    code=re.sub(r'[\s-]','',str(text))
    invite=None
    if re.fullmatch(r'[0-9]{12}',code):
        invite=c.execute('SELECT * FROM access_invites WHERE code_hash=?',(digest(code,secret),)).fetchone()
    if not invite or invite['revoked'] or invite['used_by'] is not None or invite['expires_at']<=now or invite['target_vk_id'] not in (None,uid):
        failures=record['failures'] if record and now-record['window_start']<900 else 0
        start=record['window_start'] if record and now-record['window_start']<900 else now
        failures+=1
        locked=now+900 if failures>=5 else 0
        c.execute('INSERT INTO activation_attempts VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET failures=excluded.failures,window_start=excluded.window_start,locked_until=excluded.locked_until',(uid,failures,start,locked))
        # No raw code, hash or recipient details in the audit.
        audit(c,'access','activation.failed',{'user':uid,'locked':bool(locked)})
        return False,'Код недействителен или больше не доступен. Проверьте код либо получите новый у куратора.'
    c.execute('UPDATE access_invites SET used_by=?,used_at=? WHERE id=? AND used_by IS NULL',(uid,now,invite['id']))
    grant(c,uid,invite['group_name'],invite['role'],invite['id'],now)
    if invite['profile_data']!='{}':
        from .profile import save_profile
        save_profile(c,uid,json.loads(invite['profile_data']))
    c.execute('DELETE FROM activation_attempts WHERE user_id=?',(uid,))
    return True,'Доступ подтверждён. Ваша группа: '+invite['group_name']+'\nТеперь выбирайте действия кнопками. Повторно вводить код не нужно.'


def revoke(c,uid):
    from .service import audit
    c.execute('UPDATE memberships SET active=0 WHERE user_id=?',(uid,))
    c.execute('UPDATE users SET verified=0 WHERE id=?',(uid,))
    c.execute('DELETE FROM subscriptions WHERE user_id=?',(uid,))
    c.execute("UPDATE notifications SET status='cancelled' WHERE user_id=? AND status='pending' AND (access_group IS NOT NULL OR kind='schedule')",(uid,))
    audit(c,'admin','membership.revoke',{'user':uid})

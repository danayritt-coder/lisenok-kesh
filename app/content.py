"""Admin publication lifecycle. All decisions and mutations share one DB transaction."""
import hashlib
import math
import re
import time
from datetime import datetime
from .domain import ValidationError,Conflict,clean,dumps
from .service import audit

KINDS={'announcements','events'}


def validate(kind,body):
    allowed={'title','body','operation_id','expected_revision'}|({'audience','publish_at'} if kind=='announcements' else {'starts_at'})
    if kind not in KINDS or not isinstance(body,dict) or set(body)-allowed:
        raise ValidationError('Неверные поля публикации')
    title,text=body.get('title'),body.get('body')
    if not isinstance(title,str) or not clean(title) or len(title)>200 or not isinstance(text,str) or not text.strip() or len(text)>20000:
        raise ValidationError('Заполните название до 200 и текст до 20000 символов')
    result={'title':clean(title),'body':text.strip()}
    if kind=='announcements':
        a=body.get('audience')
        if not isinstance(a,dict) or set(a)-{'kind','values'} or a.get('kind') not in ('all','groups','roles','users'):
            raise ValidationError('Выберите получателей объявления')
        values=a.get('values',[])
        if not isinstance(values,list) or len(values)>10000:
            raise ValidationError('Неверный список получателей')
        if a['kind']=='users' and any(type(v) is not int or v<=0 for v in values) or a['kind'] in ('groups','roles') and any(not isinstance(v,str) or not v.strip() for v in values):
            raise ValidationError('Неверные получатели')
        if a['kind']!='all' and not values:
            raise ValidationError('Выберите хотя бы одного получателя')
        if a['kind']=='roles' and set(values)-{'student','parent','teacher'}:
            raise ValidationError('Недопустимая роль получателя')
        result['audience']=dumps({'kind':a['kind'],'values':list(dict.fromkeys(values)) if a['kind']!='all' else []})
        at=body.get('publish_at',time.time())
        if type(at) not in (int,float) or not math.isfinite(at) or not 0<=at<=4102444800:
            raise ValidationError('Выберите корректную дату публикации')
        result['publish_at']=float(at)
    else:
        try:
            starts=datetime.fromisoformat(body['starts_at'])
            if starts.tzinfo is None:raise ValueError()
        except (KeyError,TypeError,ValueError):
            raise ValidationError('Укажите дату мероприятия с часовым поясом') from None
        result['starts_at']=starts.isoformat()
    return result


def save(c,kind,body,key=None,now=None):
    now=time.time() if now is None else now
    values=validate(kind,body)
    operation=body.get('operation_id')
    if operation is not None and (not isinstance(operation,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',operation)):
        raise ValidationError('Неверный идентификатор операции. Обновите форму.')
    fingerprint=hashlib.sha256(dumps(values).encode()).hexdigest()
    if key is None and operation:
        old=c.execute('SELECT * FROM admin_operations WHERE operation_id=?',(operation,)).fetchone()
        if old:
            if old['kind']!=kind or old['request_hash']!=fingerprint:
                raise Conflict('Этот запрос уже использован с другими данными. Обновите список публикаций.')
            row=c.execute(f'SELECT revision,cancelled FROM {kind} WHERE id=?',(old['result_id'],)).fetchone()
            return {'id':old['result_id'],'revision':row['revision'],'repeated':True,'cancelled':bool(row['cancelled'])}
    if key is None:
        columns=','.join(values)
        key=c.execute(f"INSERT INTO {kind}({columns}) VALUES({','.join('?' for _ in values)})",tuple(values.values())).lastrowid
        if operation:c.execute('INSERT INTO admin_operations VALUES(?,?,?,?)',(operation,kind,fingerprint,key))
        revision=1
    else:
        row=c.execute(f'SELECT * FROM {kind} WHERE id=?',(key,)).fetchone()
        if not row:raise ValidationError('Публикация не найдена')
        if row['cancelled']:raise Conflict('Публикация уже отменена')
        if all(row[field]==value for field,value in values.items()):
            return {'id':key,'revision':row['revision'],'repeated':True}
        if kind=='announcements' and (row['dispatched'] or row['publish_at']<=now):
            raise Conflict('Время публикации уже наступило. Изменить отправленное объявление нельзя.')
        expected=body.get('expected_revision')
        if type(expected) is not int or expected!=row['revision']:
            raise Conflict('Запись изменена в другой вкладке. Обновите список и проверьте изменения.')
        assignments=','.join(field+'=?' for field in values)
        c.execute(f'UPDATE {kind} SET {assignments},revision=revision+1 WHERE id=?',(*values.values(),key))
        revision=row['revision']+1
    audit(c,'admin',('announcement' if kind=='announcements' else 'event')+('.create' if revision==1 else '.update'),{'id':key})
    return {'id':key,'revision':revision,'repeated':False}


def cancel(c,kind,key,expected_revision,now=None):
    if kind not in KINDS:raise ValidationError('Неверный тип публикации')
    now=time.time() if now is None else now
    row=c.execute(f'SELECT * FROM {kind} WHERE id=?',(key,)).fetchone()
    if not row:raise ValidationError('Публикация не найдена')
    if row['cancelled']:return {'id':key,'revision':row['revision'],'cancelled':True}
    if kind=='announcements' and (row['dispatched'] or row['publish_at']<=now):
        raise Conflict('Рассылка уже могла начаться. Отменить полученные сообщения этим действием нельзя.')
    if type(expected_revision) is not int or expected_revision!=row['revision']:
        raise Conflict('Запись изменена. Обновите список перед отменой.')
    c.execute(f'UPDATE {kind} SET cancelled=1,revision=revision+1 WHERE id=?',(key,))
    audit(c,'admin',('announcement' if kind=='announcements' else 'event')+'.cancel',{'id':key})
    return {'id':key,'revision':row['revision']+1,'cancelled':True}

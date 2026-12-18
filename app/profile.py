import time
from datetime import datetime
from zoneinfo import ZoneInfo
from .domain import ValidationError,clean
from .access import membership,can_view

FIELDS=('full_name','student_number','course','specialty','curator')
ROLE_NAMES={'student':'Студент','parent':'Родитель','teacher':'Преподаватель','guest':'Гость'}


def validate_profile(body):
    if not isinstance(body,dict) or set(body)-set(FIELDS):
        raise ValidationError('Разрешены ФИО, номер студента, курс, специальность и куратор')
    result={}
    for key,value in body.items():
        if not isinstance(value,str) or len(value)>200:
            raise ValidationError('Поля профиля должны быть строками до 200 символов')
        result[key]=clean(value)
    return result


def save_profile(c,uid,body):
    from .service import audit
    values=validate_profile(body)
    if not c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone():
        raise ValidationError('Пользователь не найден')
    c.execute('INSERT INTO student_profiles(user_id,updated_at) VALUES(?,?) ON CONFLICT(user_id) DO NOTHING',(uid,time.time()))
    for key,value in values.items():
        c.execute(f'UPDATE student_profiles SET {key}=?,updated_at=? WHERE user_id=?',(value,time.time(),uid))
    audit(c,'admin','profile.update',{'user':uid,'fields':list(values)})


def format_profile(c,uid,timezone='Europe/Moscow'):
    user=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
    profile=c.execute('SELECT * FROM student_profiles WHERE user_id=?',(uid,)).fetchone()
    m=membership(c,uid)
    active=can_view(c,uid)
    value=lambda key: profile[key] if profile and profile[key] else 'Не заполнено'
    lines=['👤 ЛИЧНЫЙ КАБИНЕТ','', 'ДАННЫЕ УЧАСТНИКА',
           'ФИО: '+value('full_name'),
           'Студенческий номер: '+value('student_number'),'',
           'ОБУЧЕНИЕ','Роль: '+ROLE_NAMES.get(user['role'],'Не выбрана'),
           'Группа: '+(m['group_name'] if m else 'Не подтверждена'),
           'Курс: '+value('course'),'Специальность: '+value('specialty'),
           'Куратор: '+value('curator'),'', 'ДОСТУП']
    if active:
        method='личный код' if m['invite_id'] else 'подтверждение администратора'
        granted=datetime.fromtimestamp(m['granted_at'],ZoneInfo(timezone)).strftime('%d.%m.%Y')
        lines.extend(['Статус: подтверждён','Основание: '+method,'Подтверждён: '+granted])
    else:
        lines.extend(['Статус: не подтверждён в выбранной роли','Расписание откроется после активации личного кода.'])
    lines.extend(['','УВЕДОМЛЕНИЯ','Изменения расписания: '+('включены' if user['notifications'] else 'выключены'),'Сообщения VK: '+('разрешены' if user['allowed'] else 'запрещены')])
    if not profile or not profile['full_name']:
        lines.extend(['','Данные ученика заполняет администратор. Неуказанные сведения не подставляются автоматически.'])
    if user['role']=='guest':
        lines[2]='ПРОФИЛЬ ГОСТЯ'
    return '\n'.join(lines)

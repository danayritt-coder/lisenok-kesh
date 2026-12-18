import calendar
import hashlib
import json
import re
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from .domain import ValidationError, clean
from .navigation import route
from .service import snapshot, change_text
from .formatting import format_schedule
from .access import can_view

ROLES = {'студент': 'student', 'преподаватель': 'teacher', 'родитель': 'parent', 'гость': 'guest'}
MENU = ['Расписание', 'Изменения расписания', 'Навигация', 'Найти преподавателя', 'Объявления', 'Мероприятия', 'Личный кабинет', 'Настройки', 'Помощь']


def keyboard(role='guest'):
    labels = ['Сегодня', 'Завтра', 'Неделя'] + MENU[1:]
    if role != 'guest':
        labels += ['Моя группа']
    labels += ['Сменить роль']
    return {'one_time': False, 'buttons': [[{'action': {'type': 'text', 'label': label}, 'color': 'secondary'} for label in labels[i:i+2]] for i in range(0, len(labels), 2)]}


def dialog(c, user_id):
    row = c.execute('SELECT * FROM dialog_states WHERE user_id=?',(user_id,)).fetchone()
    if row:
        return row
    user = c.execute('SELECT role FROM users WHERE id=?',(user_id,)).fetchone()
    sub = c.execute('SELECT 1 FROM subscriptions WHERE user_id=?',(user_id,)).fetchone()
    stage = 'ready' if sub else 'group' if user and user[0] != 'guest' else 'role'
    c.execute('INSERT INTO dialog_states VALUES(?,?,0)',(user_id,stage))
    return c.execute('SELECT * FROM dialog_states WHERE user_id=?',(user_id,)).fetchone()


def set_stage(c,user_id,stage,page=0):
    c.execute('INSERT INTO dialog_states VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET stage=excluded.stage,page=excluded.page',(user_id,stage,page))


def button(label, payload=None, primary=False, positive=False):
    action = {'type':'text','label':label[:40]}
    if payload:
        action['payload'] = json.dumps(payload,ensure_ascii=False,separators=(',',':'))
    return {'action':action,'color':'positive' if positive else 'primary' if primary else 'secondary'}


def group_key(name):
    return hashlib.sha256(name.encode()).hexdigest()


def keyboard_for(c,user_id,now=None,timezone='Europe/Moscow',settings=None):
    from .flow import keyboard as flow_keyboard
    contextual=flow_keyboard(c,user_id,now=now or datetime.now(ZoneInfo(timezone)),settings=settings)
    if contextual is not None:
        return contextual
    state = dialog(c,user_id)
    role = c.execute('SELECT role FROM users WHERE id=?',(user_id,)).fetchone()[0]
    if state['stage']=='role':
        return {'one_time':False,'buttons':[[button('Студент',primary=True),button('Преподаватель')],[button('Родитель'),button('Гость')],[button('Назад')]]}
    if state['stage']=='group':
        names = [r[0] for r in c.execute('SELECT name FROM listed_groups ORDER BY name')]
        last = max(0,(len(names)-1)//8)
        page = min(state['page'],last)
        choices = names[page*8:page*8+8]
        rows = [[button(name,{'action':'group','key':group_key(name)},True)] for name in choices]
        nav = []
        if page:
            nav.append(button('← Назад',{'action':'groups_page','page':page-1}))
        if page<last:
            nav.append(button('Далее →',{'action':'groups_page','page':page+1}))
        if nav:
            rows.append(nav)
        footer = [button('Назад')]
        if not names:
            footer.append(button('Обновить список'))
        if role in ('teacher','guest'):
            footer.append(button('Без группы'))
        rows.append(footer)
        return {'one_time':False,'buttons':rows}
    if state['stage']=='settings':
        return {'one_time':False,'buttons':[[button('Сменить роль'),button('Сменить группу')],[button('Уведомления вкл'),button('Уведомления выкл')],[button('Меню')]]}
    result = keyboard(role)
    if role=='guest':
        result['buttons'] = [[button('Выбрать группу'),button('Навигация')],[button('Найти преподавателя')],[button('Объявления'),button('Мероприятия')],[button('Настройки'),button('Помощь')],[button('Сменить роль')]]
    return result


def group_prompt(c):
    count = c.execute('SELECT COUNT(*) FROM listed_groups').fetchone()[0]
    return 'Теперь выберите свою группу кнопкой ниже.' if count else 'Группы пока не добавлены. Администратору нужно загрузить расписание или добавить группы. После этого нажмите «Обновить список».'


def payload_text(c, payload, fallback):
    from .flow import command
    ui_command=command(payload)
    if ui_command:
        return ui_command
    try:
        obj=json.loads(payload) if isinstance(payload,str) else payload
    except (ValueError,TypeError):
        return fallback
    if not isinstance(obj,dict):
        return fallback
    if obj.get('action')=='group':
        for row in c.execute('SELECT name FROM listed_groups'):
            if group_key(row[0])==obj.get('key'):
                return 'группа '+row[0]
        return 'выбрать группу'
    if obj.get('action')=='groups_page' and type(obj.get('page')) is int:
        return '__groups_page:'+str(max(0,min(1250,obj['page'])))
    return fallback


def query_dates(text, today):
    if 'недел' in text:
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6), False
    if 'сейчас' in text:
        return today, today, True
    if 'завтра' in text:
        d = today + timedelta(days=1)
        return d, d, False
    weekdays = ['понедельник', 'вторник', 'сред', 'четверг', 'пятниц', 'суббот', 'воскресень']
    for n, word in enumerate(weekdays):
        if word in text:
            d = today + timedelta(days=(n-today.weekday()) % 7)
            return d, d, False
    match = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', text)
    if match:
        d = date.fromisoformat(match[1])
        return d, d, False
    match = re.search(r'\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\b', text)
    if match:
        d = date(int(match[3] or today.year), int(match[2]), int(match[1]))
        return d, d, False
    months = ['январ', 'феврал', 'март', 'апрел', 'мая', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр']
    for month, word in enumerate(months, 1):
        match = re.search(r'(\d{1,2})\s+' + word + r'\w*(?:\s+(\d{4}))?', text)
        if match:
            d = date(int(match[2] or today.year), month, int(match[1]))
            return d, d, False
    return today, today, False


def respond(c, user_id, text, timezone='Europe/Moscow', now=None):
    from .flow import handle
    return handle(c,user_id,text,timezone,now,_respond_text)


def _respond_text(c, user_id, text, timezone='Europe/Moscow', now=None):
    c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)', (user_id,))
    user = c.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
    state = dialog(c,user_id)
    text = clean(text)
    low = text.casefold()
    now = now or datetime.now(ZoneInfo(timezone))
    today = now.date()
    if low in ('начать', 'start'):
        if state['stage']=='ready':
            return '🦊 С возвращением! Выберите нужный раздел в меню ниже.'
        set_stage(c,user_id,'role')
        return '🦊 Привет! Я Лисёнок КЭШ. Кто вы? Выберите роль кнопкой ниже.'
    if low in ('выбрать роль','сменить роль'):
        set_stage(c,user_id,'role')
        return 'Кто вы? Выберите роль кнопкой ниже.'
    if low in ('выбрать группу','сменить группу','моя группа','обновить список'):
        if state['stage']=='role':
            return 'Сначала выберите роль кнопкой ниже.'
        set_stage(c,user_id,'group')
        return group_prompt(c)
    if low.startswith('__groups_page:'):
        if state['stage']!='group':
            return 'Откройте выбор группы через настройки.'
        set_stage(c,user_id,'group',max(0,min(1250,int(low.split(':',1)[1]))))
        return group_prompt(c)
    if low=='без группы' and user['role'] in ('guest','teacher') and state['stage']=='group':
        c.execute('DELETE FROM subscriptions WHERE user_id=?',(user_id,))
        c.execute('UPDATE users SET verified=0 WHERE id=?',(user_id,))
        set_stage(c,user_id,'ready')
        return 'Готово! Выберите нужный раздел. Группу можно выбрать позже в настройках.'
    if low=='меню':
        has_group=c.execute('SELECT 1 FROM subscriptions WHERE user_id=?',(user_id,)).fetchone()
        if user['role'] in ('student','parent') and not has_group:
            set_stage(c,user_id,'group')
            return group_prompt(c)
        set_stage(c,user_id,'ready')
        return 'Выберите нужный раздел в меню ниже.'
    if low in ROLES:
        c.execute('UPDATE users SET role=?,verified=0 WHERE id=?', (ROLES[low], user_id))
        if ROLES[low] != user['role']:
            c.execute('DELETE FROM subscriptions WHERE user_id=?',(user_id,))
        if ROLES[low]=='guest':
            set_stage(c,user_id,'ready')
            return 'Роль «Гость» сохранена. Выберите нужный раздел в меню ниже.'
        set_stage(c,user_id,'group')
        suffix = ' Можно продолжить без группы.' if ROLES[low]=='teacher' else ''
        return 'Роль сохранена. '+group_prompt(c)+suffix
    if state['stage']=='group' and any(r[0].casefold()==low for r in c.execute('SELECT name FROM listed_groups')):
        text='группа '+text
        low=text.casefold()
    if low.startswith('группа '):
        name = text[7:].strip()
        group = next((r for r in c.execute('SELECT name FROM listed_groups') if r[0].casefold() == name.casefold()), None)
        if not group:
            return 'Группа не найдена. Доступны: ' + ', '.join(r[0] for r in c.execute('SELECT name FROM listed_groups'))
        c.execute('DELETE FROM subscriptions WHERE user_id=?', (user_id,))
        c.execute('INSERT INTO subscriptions VALUES(?,?)', (user_id, group[0]))
        c.execute('UPDATE users SET verified=0 WHERE id=?', (user_id,))
        set_stage(c,user_id,'ready')
        return 'Группа сохранена: ' + group[0]+'\nГотово! Выберите нужный раздел в меню ниже.'
    if low in ('уведомления вкл', 'уведомления выкл'):
        c.execute('UPDATE users SET notifications=? WHERE id=?', (int(low.endswith('вкл')), user_id))
        return 'Настройки уведомлений сохранены.'
    groups = [r[0] for r in c.execute('SELECT group_name FROM subscriptions WHERE user_id=?', (user_id,)) if can_view(c,user_id,r[0])]
    if low=='настройки':
        set_stage(c,user_id,'settings')
    if low in ('личный кабинет', 'моя группа', 'настройки'):
        return f"Роль: {user['role']}. Группа: {', '.join(groups) or 'не выбрана'}. Подтверждение: {'да' if user['verified'] else 'нет'}. Уведомления: {bool(user['notifications'])}.\nКоманды: группа НАЗВАНИЕ; уведомления вкл; уведомления выкл."
    if 'изменени' in low:
        result = []
        for r in c.execute('SELECT data FROM schedule_changes ORDER BY id DESC LIMIT 500'):
            ch = json.loads(r[0])
            if any(x and x['group'] in groups for x in (ch['before'], ch['after'])):
                result.append(ch)
            if len(result) == 10:
                break
        return change_text(result) if result else 'Для выбранной группы изменений нет.'
    if low.startswith('qr '):
        from .navigation import scan
        try:
            point=scan(c,user_id,text[3:].strip())
        except ValidationError as e:
            return str(e)
        return ('🧪 ДЕМОНСТРАЦИЯ — вымышленная точка.\n' if point['is_test'] else '')+'Начальная точка сохранена: '+point['label']+'. Выберите кабинет кнопкой ниже.'
    if low.startswith('маршрут '):
        from .navigation import location,format_route,resolve_room
        room = re.sub(r'\s+без лестниц$', '', text[8:], flags=re.I).strip()
        try:
            node=resolve_room(c,room)
            r = route(c,location(c,user_id),node['node_id'],'без лестниц' in low)
        except ValidationError as e:
            return str(e)
        return format_route(r)
    if low.startswith('преподаватель ') or low.startswith('найти преподавателя '):
        term = text.split(' ', 2)[-1] if low.startswith('найти ') else text.split(' ', 1)[1]
        lessons = [r for r in snapshot(c, listed=True) if term.casefold() in r['teacher'].casefold() and r['date'] == today.isoformat() and can_view(c,user_id,r['group'])]
        if lessons:
            return format_schedule(lessons[:30],title='👤 Расписание преподавателя')
        teachers = [r for r in c.execute('SELECT * FROM listed_teachers') if term.casefold() in r['name'].casefold()]
        return '\n\n'.join(f"👤 Преподаватель: {r['name']}\n🚪 Кабинет: {r['classroom'] or 'не указан'}" for r in teachers) or 'Преподаватель не найден в доступных данных.'
    if low in ('объявления', 'мероприятия'):
        if low == 'мероприятия':
            rows = c.execute('SELECT title,body,starts_at FROM events WHERE cancelled=0 AND starts_at>=? ORDER BY starts_at LIMIT 15', (today.isoformat(),)).fetchall()
            from .formatting import format_event
            return '\n\n'.join(format_event(r,timezone) for r in rows) or 'Предстоящих мероприятий нет.'
        rows = c.execute('SELECT * FROM announcements WHERE cancelled=0 AND publish_at<=? ORDER BY id DESC LIMIT 100', (now.timestamp(),)).fetchall()
        visible = []
        for r in rows:
            a = json.loads(r['audience'])
            if a['kind'] in ('roles','groups') and not can_view(c,user_id):
                continue
            if a['kind'] == 'all' or a['kind'] == 'groups' and set(groups) & set(a['values']) or a['kind'] == 'roles' and user['role'] in a['values'] or a['kind'] == 'users' and user_id in a['values']:
                visible.append(r['title'] + '\n' + r['body'])
        return '\n\n'.join(visible[:15]) or 'Объявлений для вас нет.'
    if low == 'навигация':
        return 'Отсканируйте QR-код. Команды: qr КОД; маршрут КАБИНЕТ; маршрут КАБИНЕТ без лестниц.'
    if low == 'найти преподавателя':
        return 'Напишите: преподаватель ФАМИЛИЯ. Покажу доступное расписание на сегодня или закреплённый кабинет.'
    if low == 'помощь':
        return 'Сегодня · Завтра · Неделя · Расписание на пятницу · Расписание на 25 ноября · Расписание на 2026-11-25 группа НАЗВАНИЕ · Изменения · группа НАЗВАНИЕ · уведомления вкл/выкл · qr КОД · маршрут КАБИНЕТ.\nРоли выбираются самостоятельно; административные права так получить нельзя.'
    schedule_request = any(w in low for w in ['расписан', 'сегодня', 'завтра', 'недел', 'сейчас', 'пара', 'понедельник', 'вторник', 'пятниц', 'четверг', 'сред', 'суббот', 'воскресень'])
    if schedule_request:
        if state['stage']=='role':
            return 'Сначала выберите роль кнопкой ниже.'
        selected = re.search(r'\sгруппа\s+(.+)$', text, re.I)
        target_groups = [selected[1].strip()] if selected else groups
        if not target_groups:
            return 'Сначала выберите: группа НАЗВАНИЕ.'
        try:
            start, end, only_now = query_dates(low, today)
        except ValueError:
            return 'Такой даты нет в календаре. Укажите существующую дату.'
        from .flow import navigate,state as screen_state,title
        view,_,_=screen_state(c,user_id)
        context={'date':start.isoformat()}
        if only_now:context['mode']='now'
        elif start!=end:context['mode']='week'
        set_stage(c,user_id,'ready')
        navigate(c,user_id,'schedule',context,push=view!='schedule',preserve=True)
        return title(c,user_id,now)
    if state['stage']=='role':
        return 'Кто вы? Выберите роль кнопкой ниже.'
    if state['stage']=='group':
        return group_prompt(c)
    return 'Не удалось распознать запрос. Нажмите «Помощь» или «Сегодня».'

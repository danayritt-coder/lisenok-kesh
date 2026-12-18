"""Contextual VK screens. Text commands remain an optional compatibility path."""
import calendar
import json
import re
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from .domain import clean,ValidationError
from .navigation import route,location,format_route
from .access import can_view,membership,bind,redeem
from .lesson_navigation import PAGE_SIZE, next_day


def state(c,uid):
    c.execute('INSERT OR IGNORE INTO ui_views(user_id) VALUES(?)',(uid,))
    r=c.execute('SELECT * FROM ui_views WHERE user_id=?',(uid,)).fetchone()
    return r['view'],json.loads(r['context']),json.loads(r['history'])


def navigate(c,uid,view,ctx=None,push=True,preserve=False):
    old,context,history=state(c,uid)
    if push and (old!=view or context!=(ctx or {})):
        history=(history+[[old,context]])[-20:]
    c.execute('UPDATE ui_views SET view=?,context=?,history=? WHERE user_id=?',(view,json.dumps(ctx or {}),json.dumps(history if push or preserve else []),uid))


def items(c,uid,kind,now):
    from .bot import group_key
    if kind=='teachers':
        return [(group_key(r[0]),r[0]) for r in c.execute('SELECT name FROM listed_teachers ORDER BY name')]
    if kind=='nav_teachers':
        from .service import snapshot
        names={r[0] for r in c.execute('SELECT name FROM listed_teachers WHERE classroom IS NOT NULL AND classroom<>\'\'')}
        names|={r['teacher'] for r in snapshot(c, listed=True) if r['teacher'] and can_view(c,uid,r['group'])}
        return [(group_key(name),name) for name in sorted(names)]
    if kind=='rooms':
        from .navigation import destination_rooms
        return [(group_key(r['name']),r['display']) for r in destination_rooms(c)]
    if kind=='sources':
        from .navigation import active_nodes
        allowed=active_nodes(c)
        return [(r['code'],r['label']+(' · '+r['floor']+' этаж' if r['floor'] else '')) for r in c.execute('SELECT q.code,q.node_id,n.label,n.floor FROM qr_codes q JOIN navigation_nodes n ON n.id=q.node_id WHERE q.active=1 ORDER BY n.floor,n.label') if r['node_id'] in allowed]
    if kind=='lesson_days':
        from .lesson_navigation import days
        return days(c,uid)
    if kind=='lesson_destinations':
        from .lesson_navigation import choices,button_label
        _,ctx,_=state(c,uid)
        return [(r['key'],button_label(r,i+1)) for i,r in enumerate(choices(c,uid,ctx.get('date') or now.date().isoformat()))]
    if kind=='events':
        return [(str(r['id']),r['title']) for r in c.execute('SELECT * FROM events WHERE cancelled=0 AND starts_at>=? ORDER BY starts_at',(now.date().isoformat(),))]
    user=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
    groups={r[0] for r in c.execute('SELECT group_name FROM subscriptions WHERE user_id=?',(uid,))}
    result=[]
    for r in c.execute('SELECT * FROM announcements WHERE cancelled=0 AND publish_at<=? ORDER BY id DESC',(now.timestamp(),)):
        a=json.loads(r['audience'])
        if a['kind'] in ('roles','groups') and not can_view(c,uid):
            continue
        if a['kind']=='all' or a['kind']=='groups' and groups & set(a['values']) or a['kind']=='roles' and user['role'] in a['values'] or a['kind']=='users' and uid in a['values']:
            result.append((str(r['id']),r['title']))
    return result


def command(payload):
    try:
        p=json.loads(payload) if isinstance(payload,str) else payload
    except (ValueError,TypeError):
        return None
    if not isinstance(p,dict) or p.get('action')!='ui':
        return None
    cmd=p.get('cmd')
    if cmd not in ('page','pick','month','date','day','lesson_route'):
        return None
    value=p.get('value')
    if not isinstance(value,(str,int)) or isinstance(value,bool) or len(str(value))>80:
        return None
    return '__ui:'+json.dumps({'cmd':cmd,'value':value},ensure_ascii=False)


def keyboard(c,uid,now=None,settings=None):
    from .bot import button,dialog
    from .miniapp import open_button
    now=now or datetime.now().astimezone()
    stage=dialog(c,uid)['stage']
    view,ctx,_=state(c,uid)
    B=lambda label,cmd,value:button(label,{'action':'ui','cmd':cmd,'value':value})
    footer=[button('Назад'),button('Главное меню')]
    if view=='start':
        return {'one_time':False,'buttons':[[button('Начать',positive=True)]]}
    role=c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()[0]
    if stage=='group' and role!='guest':
        return {'one_time':False,'buttons':[[button('Как получить код')],[button('Назад')]]}
    if stage in ('role','group'):
        return None
    if stage=='settings':
        access_action='Сменить группу' if can_view(c,uid) else 'Войти по коду'
        rows=[[button('Сменить роль'),button(access_action)],[button('Уведомления вкл'),button('Уведомления выкл')],[button('Начать заново')],footer]
    elif view=='home':
        rows=[
            [button('Сегодня',primary=True),button('Завтра')],
            [button('Расписание'),button('Изменения расписания')],
            [button('Навигация'),button('Найти преподавателя')],
            [button('Объявления'),button('Мероприятия')],
            [button('Личный кабинет'),button('Настройки')],
            [button('Помощь'),button('Начать заново')],
        ]
        if not can_view(c,uid):
            rows=[[button('Войти по коду',positive=True)],[button('Навигация')],[button('Объявления'),button('Мероприятия')],[button('Личный кабинет'),button('Настройки')],[button('Помощь'),button('Начать заново')]]
    elif view=='schedule':
        rows=[[button('Сегодня'),button('Завтра')],[button('Неделя'),button('Какая сейчас пара?')],[button('Выбрать дату'),button('Сменить группу')],footer]
    elif view in ('calendar','lesson_calendar'):
        year,month=ctx['year'],ctx['month']
        first=date(year,month,1)
        prev=first-timedelta(days=1)
        nxt=(first+timedelta(days=32)).replace(day=1)
        rows=[[B('← Месяц','month',prev.strftime('%Y-%m')),B('Месяц →','month',nxt.strftime('%Y-%m'))]]
        days=calendar.monthrange(year,month)[1]
        choices=[B(str(d),'date',date(year,month,d).isoformat()) for d in range(1,days+1)]
        rows += [choices[i:i+4] for i in range(0,len(choices),4)]
        rows.append(footer)
    elif view=='date':
        d=date.fromisoformat(ctx['date'])
        rows=[[B('← День','day',(d-timedelta(days=1)).isoformat()),B('День →','day',(d+timedelta(days=1)).isoformat())],[button('Выбрать дату')],footer]
    elif view in ('teachers','nav_teachers','rooms','announcements','events','sources','lesson_destinations','lesson_days'):
        entries=items(c,uid,view,now)
        # Room/lesson lists reserve four rows: pagination, two action rows,
        # and Back/Home. VK accepts at most ten rows in this keyboard.
        page_size=PAGE_SIZE if view in ('rooms','lesson_days','lesson_destinations') else 8
        page=min(ctx.get('page',0),max(0,(len(entries)-1)//page_size))
        rows=[[B(label,'pick',key)] for key,label in entries[page*page_size:page*page_size+page_size]]
        nav=[]
        if page:
            nav.append(B('← Страница','page',page-1))
        if (page+1)*page_size<len(entries):
            nav.append(B('Страница →','page',page+1))
        if nav:
            rows.append(nav)
        if view=='rooms':
            rows.append([button('К моей паре'),button('К преподавателю')])
            rows.append([open_button(c,settings)])
        if view=='lesson_days':
            rows += [[button('Сегодня'),button('Завтра')],[button('Выбрать дату')]]
        if view=='lesson_destinations':
            rows += [[button('Другой день'),button('Выбрать дату')],[open_button(c,settings)]]
        rows.append(footer)
    elif view=='qr_scan':
        rows=[[open_button(c,settings)],[button('Выбрать кабинет'),button('К моей паре')],[button('К преподавателю')],[button('Указать точку')],footer]
    elif view=='navigation':
        rows=[[open_button(c,settings)],[button('Выбрать кабинет'),button('К моей паре')],[button('К преподавателю')],[button('Без лестниц')],[button('Указать точку'),button('Где я?')],[button('Как сканировать QR')],footer]
    elif view=='route':
        room=ctx.get('room')
        if ctx.get('target_teacher'):
            from .wayfinding import teacher_destination
            try:
                room,_=teacher_destination(c,uid,ctx['target_teacher'],now)
            except ValidationError:
                room=None
        if ctx.get('target_lesson'):
            from .lesson_navigation import find
            try:
                room=find(c,uid,ctx.get('target_day'),ctx['target_lesson'])['room']
            except ValidationError:
                room=None
        scan=open_button(c,settings,room=room,accessible=ctx.get('accessible',False))
        rows=[[button('Обычный маршрут'),button('Без лестниц')],[button('Другой кабинет'),button('К моей паре')],[button('К преподавателю'),scan],[button('Указать точку'),button('Где я?')],footer]
        from .navigation import configured_base_url,configured_qr_mode,qr_link
        from urllib.parse import urlencode
        base=configured_base_url(c)
        if configured_qr_mode(c)=='web' and base and ctx.get('room'):
            try:
                location(c,uid)
                code=c.execute('SELECT last_qr_code FROM users WHERE id=?',(uid,)).fetchone()[0]
                link=qr_link(0,code,base)+'?'+urlencode({'room':ctx['room'],'accessible':str(bool(ctx.get('accessible'))).lower()})
                rows.insert(0,[{'action':{'type':'open_link','label':'Открыть схему маршрута','link':link}}])
            except ValidationError:
                pass
    elif view=='teacher':
        rows=[[button('Маршрут к преподавателю')],footer]
    elif view=='profile':
        rows=[[button('Расписание'),button('Навигация')],[button('Настройки')],[button('Сменить группу')],footer]
        if not can_view(c,uid):
            rows=[[button('Войти по коду',positive=True)],[button('Навигация'),button('Настройки')],footer]
    else:
        rows=[footer]
    if view in ('schedule','date') and stage=='ready' and ctx.get('mode')!='week':
        from .lesson_navigation import visible
        day = now.date().isoformat() if ctx.get('mode')=='now' else ctx.get('date') or now.date().isoformat()
        if visible(c,uid,day):
            rows.insert(0,[B('Как пройти к паре','lesson_route',day)])
    return {'one_time':False,'buttons':rows}


def title(c,uid,now):
    view,ctx,_=state(c,uid)
    if view=='home':
        if can_view(c,uid):
            return 'Выберите день. Другие даты и вся неделя — в разделе «Расписание».'
        return 'Выберите раздел.'
    if view=='start':
        return '🦊 Лисёнок КЭШ. Нажмите «Начать».'
    if view in ('schedule','date'):
        from .formatting import current_lesson_text,date_label,format_schedule
        from .lesson_navigation import visible
        if not can_view(c,uid):
            return 'Для просмотра расписания подтвердите доступ к группе.'
        day = date.fromisoformat(ctx['date']) if ctx.get('date') else now.date()
        if ctx.get('mode')=='now':
            day = now.date()
        end = day+timedelta(days=6) if ctx.get('mode')=='week' else day
        lessons = visible(c,uid,day.isoformat(),end.isoformat())
        if not lessons:
            label = date_label(day.isoformat()) if day==end else day.strftime('%d.%m')+'–'+end.strftime('%d.%m.%Y')
            following = next_day(c, uid, end.isoformat())
            hint = 'Чтобы посмотреть другой день, нажмите «Выбрать дату».'
            if following:
                shortcut = 'Выбрать дату'
                if view == 'schedule':
                    if following == now.date().isoformat():
                        shortcut = 'Сегодня'
                    elif following == (now.date()+timedelta(days=1)).isoformat():
                        shortcut = 'Завтра'
                hint = f'Следующий день с занятиями — {date_label(following)}.\nНажмите «{shortcut}».'
            group = membership(c,uid)['group_name']
            return f'📅 {label}\n👥 Группа: {group}\n\nНа этот период загруженных занятий нет.\n{hint}'
        if ctx.get('mode')=='now':
            return current_lesson_text(lessons,now)
        return format_schedule(lessons)
    if view in ('calendar','lesson_calendar'):
        months=['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь']
        return f"{months[ctx['month']-1]} {ctx['year']}. Выберите число кнопкой ниже."+(' Покажу пары вашей группы на эту дату.' if view=='lesson_calendar' else '')
    if view=='lesson_days':
        if not can_view(c,uid):return 'Для выбора своей пары подтвердите доступ к группе.'
        if not items(c,uid,view,now):
            return 'Для вашей группы пока нет расписания. Если знаете номер кабинета, вернитесь в «Навигацию» и нажмите «Выбрать кабинет».'
        return '📅 На какой день выбрать пару?\nВ списке — дни с занятиями вашей группы. Для другого дня нажмите «Выбрать дату».'
    if view=='lesson_destinations':
        from .lesson_navigation import day_text
        return day_text(c,uid,ctx.get('date') or now.date().isoformat(),ctx.get('page',0))
    if view=='nav_teachers':
        return 'Выберите преподавателя. Покажу кабинет по расписанию вашей группы или закреплённый за преподавателем. Преподаватель может быть в другом месте.' if items(c,uid,view,now) else 'Кабинеты преподавателей пока не добавлены. Если знаете номер, выберите кабинет в «Навигации».'
    if view=='qr_scan':
        from .miniapp import app_id
        if not app_id(c):return 'Сканер пока не подключён. В «Навигации» нажмите «Указать точку» и выберите, где вы сейчас.'
        return ('1. Нажмите «Сканировать QR».\n'
                '2. Наведите камеру на код рядом с вами.\n'
                '3. На учебной карте выберите кабинет. Для поиска пары или преподавателя откройте чат.\n\n'
                'Если вы уже выбрали, куда идти, сразу покажу маршрут.')
    if view in ('teachers','rooms','announcements','events','sources'):
        if not items(c,uid,view,now):
            return {'teachers':'Преподаватели пока не добавлены.','rooms':'Точки кабинетов пока не настроены.','announcements':'Объявлений для вас нет.','events':'Предстоящих мероприятий нет.','sources':'Точки старта пока не настроены.'}[view]
        return {'teachers':'Выберите преподавателя.','rooms':'Выберите, куда идти.','announcements':'Выберите объявление.','events':'Выберите мероприятие.','sources':'У какой точки вы сейчас? Выберите её по подписи на QR-листе. Это ручной выбор позиции.'}[view]
    if view=='navigation':
        from .navigation import active_nodes
        if not active_nodes(c):return 'Маршруты по зданию пока не опубликованы. Кабинет своей пары можно посмотреть в расписании.'
        try:
            node=location(c,uid)
            point=c.execute('SELECT * FROM navigation_nodes WHERE id=?',(node,)).fetchone()
            method=c.execute('SELECT last_location_method FROM users WHERE id=?',(uid,)).fetchone()[0]
            origin=('🧪 Демонстрационная точка. ' if point['is_test'] else '')+({'qr':'Точка по QR: ','miniapp':'Точка из сканера VK: ','manual':'Выбрано вручную: '}.get(method,'Точка: '))+point['label']+'. '
        except ValidationError:
            origin='Отсканируйте QR рядом с вами или нажмите «Указать точку».'
        destination = 'Выберите кабинет, «К моей паре» или «К преподавателю».' if can_view(c,uid) else 'Нажмите «Выбрать кабинет», чтобы указать, куда идти.'
        if 'photo-v1-canteen' in active_nodes(c):
            destination = 'Нажмите «Выбрать кабинет». В начале списка — столовая, актовый зал и спортзал.'
            if can_view(c,uid):
                destination += ' Для поиска по расписанию нажмите «К моей паре» или «К преподавателю».'
        return origin.strip()+'\n\n'+destination
    return 'Выберите действие кнопкой ниже.'


def room_route(c,uid,room,accessible):
    from .navigation import resolve_room
    try:
        _,ctx,_=state(c,uid)
        if ctx.get('target_lesson'):
            from .lesson_navigation import find
            selected=find(c,uid,ctx.get('target_day'),ctx['target_lesson'])
            room=selected['room']
            if ctx.get('room')!=room:navigate(c,uid,'route',{**ctx,'room':room},push=False,preserve=True)
        row=resolve_room(c,room)
    except ValidationError as e:
        return str(e)
    try:
        start=location(c,uid)
    except ValidationError as e:
        return str(e)
    try:
        r=route(c,start,row['node_id'],accessible)
    except ValidationError as e:
        return str(e)
    return format_route(r)


def handle(c,uid,text,timezone,now,legacy):
    from .bot import dialog,set_stage,group_prompt,ROLES
    c.execute('INSERT OR IGNORE INTO users(id) VALUES(?)',(uid,))
    stage=dialog(c,uid)['stage']
    view,ctx,history=state(c,uid)
    now=now or datetime.now(ZoneInfo(timezone))
    low=clean(text).casefold()
    if low.startswith('qr '):
        from .wayfinding import arrive
        try:return arrive(c,uid,text[3:].strip(),now=now)
        except ValidationError as e:return str(e)
    if low=='сканировать qr':
        set_stage(c,uid,'ready')
        navigate(c,uid,'qr_scan',ctx)
        return title(c,uid,now)
    if low=='навигация':
        set_stage(c,uid,'ready')
        navigate(c,uid,'navigation',ctx)
        return title(c,uid,now)
    if low=='к преподавателю':
        set_stage(c,uid,'ready')
        navigate(c,uid,'nav_teachers',{'accessible':ctx.get('accessible',False)})
        return title(c,uid,now)
    if low=='указать точку':
        set_stage(c,uid,'ready')
        navigate(c,uid,'sources',{**ctx,'pending_room':ctx.get('room') or ctx.get('pending_room'),'accessible':ctx.get('accessible',False)})
        return title(c,uid,now)
    if low=='личный кабинет':
        set_stage(c,uid,'ready')
        navigate(c,uid,'profile')
        from .profile import format_profile
        return format_profile(c,uid,timezone)
    if low=='начать заново':
        set_stage(c,uid,'role')
        navigate(c,uid,'start',push=False)
        return title(c,uid,now)
    if low in ('начать','start'):
        if membership(c,uid):
            bind(c,uid)
            set_stage(c,uid,'ready')
            navigate(c,uid,'home',push=False)
            return '🦊 С возвращением! Доступ сохранён. '+title(c,uid,now)
        set_stage(c,uid,'role')
        navigate(c,uid,'home',push=False)
        return '🦊 Привет! Я Лисёнок КЭШ. Кто вы? Выберите роль кнопкой ниже.'
    if low in ROLES:
        role=ROLES[low]
        if role=='guest':
            answer=legacy(c,uid,text,timezone,now)
            navigate(c,uid,'home',push=False)
            return answer
        c.execute('UPDATE users SET role=?,verified=0 WHERE id=?',(role,uid))
        m=membership(c,uid)
        if m and m['role']==role:
            bind(c,uid)
            set_stage(c,uid,'ready')
            navigate(c,uid,'home',push=False)
            return 'Доступ подтверждён. Ваша группа: '+m['group_name']+'\n'+title(c,uid,now)
        c.execute('DELETE FROM subscriptions WHERE user_id=?',(uid,))
        return activation_prompt(c,uid)
    if low=='войти по коду':
        set_stage(c,uid,'role')
        navigate(c,uid,'home',push=False)
        return 'Сначала выберите роль. Затем подтвердите доступ персональным кодом.'
    if low=='назад':
        if stage=='role':
            navigate(c,uid,'start',push=False)
            return title(c,uid,now)
        if stage=='group':
            set_stage(c,uid,'role')
            navigate(c,uid,'home',push=False)
            return 'Кто вы? Выберите роль кнопкой ниже.'
        set_stage(c,uid,'ready')
        if history:
            back,context=history.pop()
            c.execute('UPDATE ui_views SET view=?,context=?,history=? WHERE user_id=?',(back,json.dumps(context),json.dumps(history),uid))
        else:
            navigate(c,uid,'home',push=False)
        return title(c,uid,now)
    if low in ('главное меню','меню'):
        role=c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()[0]
        sub=c.execute('SELECT 1 FROM subscriptions WHERE user_id=?',(uid,)).fetchone()
        if stage=='role':
            return 'Сначала выберите роль кнопкой ниже.'
        if role in ('student','parent') and not sub:
            return activation_prompt(c,uid)
        set_stage(c,uid,'ready')
        navigate(c,uid,'home',push=False)
        return title(c,uid,now)
    user_role=c.execute('SELECT role FROM users WHERE id=?',(uid,)).fetchone()[0]
    if low in ('ввести код','как получить код'):
        if user_role=='guest':
            set_stage(c,uid,'role')
            return 'Выберите роль перед подтверждением доступа.'
        if low=='как получить код':
            activation_prompt(c,uid)
            return 'Попросите у куратора личный код для вашей группы. Когда получите его, вставьте 12 цифр сюда в чат.'
        return activation_prompt(c,uid,True)
    if stage=='group' and user_role!='guest':
        digits=re.sub(r'[\s-]','',text)
        if (view=='activation' and ctx.get('await_code')) or re.fullmatch(r'[0-9]+',digits):
            ok,answer=redeem(c,uid,text,now=now.timestamp())
            if ok:
                set_stage(c,uid,'ready')
                navigate(c,uid,'home',push=False)
            return answer
        return activation_prompt(c,uid)
    protected=(any(w in low for w in ('расписан','сегодня','завтра','недел','сейчас','изменени','преподавател')) or low.startswith('группа ') or low in ('выбрать группу','сменить группу','моя группа','к моей паре','другой день') or low.startswith('__ui:') and view in ('schedule','date','calendar','teachers','teacher','changes','lesson_days','lesson_calendar','lesson_destinations'))
    if protected and not can_view(c,uid):
        if user_role=='guest':
            set_stage(c,uid,'role')
            return 'Расписание доступно подтверждённым участникам. Выберите роль и получите код у куратора.'
        return activation_prompt(c,uid)
    if low.startswith('группа ') or low in ('выбрать группу','сменить группу','моя группа'):
        if low in ('выбрать группу','сменить группу'):
            return activation_prompt(c,uid)
        m=membership(c,uid)
        return 'Ваша подтверждённая группа: '+m['group_name']+'. Смену группы подтверждает администратор новым кодом.' if m else activation_prompt(c,uid)
    requested_group=re.search(r'\sгруппа\s+(.+)$',text,re.I)
    if requested_group and not can_view(c,uid,requested_group[1].strip()):
        return 'Доступ разрешён только к вашей подтверждённой группе.'
    if low.startswith('__ui:'):
        if stage not in ('ready','settings'):
            return 'Продолжите выбор кнопками ниже.'
        try:
            p=json.loads(text[5:]); cmd,value=p['cmd'],p['value']
            if cmd=='lesson_route' and view in ('schedule','date') and ctx.get('mode')!='week':
                day = now.date().isoformat() if ctx.get('mode')=='now' else ctx.get('date') or now.date().isoformat()
                if value!=day:
                    return 'Теперь открыт другой день. Нажмите «Как пройти к паре» под нужным расписанием.'
                navigate(c,uid,'lesson_destinations',{'date':day,'accessible':ctx.get('accessible',False)})
                return title(c,uid,now)
            if cmd=='page' and view in ('teachers','nav_teachers','rooms','announcements','events','sources','lesson_destinations','lesson_days'):
                navigate(c,uid,view,{**ctx,'page':max(0,min(1250,int(value)))},push=False,preserve=True)
                return title(c,uid,now)
            if cmd=='month' and view in ('calendar','lesson_calendar'):
                d=date.fromisoformat(str(value)+'-01')
                if not 1900<=d.year<=2200:
                    raise ValueError()
                navigate(c,uid,view,{'year':d.year,'month':d.month,'accessible':ctx.get('accessible',False)},push=False,preserve=True)
                return title(c,uid,now)
            if cmd in ('date','day') and view in ('calendar','date','lesson_calendar'):
                d=date.fromisoformat(str(value))
                if not 1900<=d.year<=2200:raise ValueError()
                if view=='lesson_calendar':
                    navigate(c,uid,'lesson_destinations',{'date':d.isoformat(),'accessible':ctx.get('accessible',False)})
                    return title(c,uid,now)
                navigate(c,uid,'date',{'date':d.isoformat()},push=view=='calendar',preserve=True)
                return title(c,uid,now)
            if cmd=='pick' and view in ('teachers','nav_teachers','rooms','announcements','events','sources','lesson_destinations','lesson_days'):
                label=next((label for key,label in items(c,uid,view,now) if key==str(value)),None)
                if label is None:
                    return 'Запись больше недоступна. Выберите другой вариант.'
                if view=='lesson_days':
                    navigate(c,uid,'lesson_destinations',{'date':str(value),'accessible':ctx.get('accessible',False)})
                    return title(c,uid,now)
                if view=='nav_teachers':
                    from .wayfinding import teacher_destination
                    try:room,note=teacher_destination(c,uid,label,now)
                    except ValidationError as e:return str(e)
                    navigate(c,uid,'route',{'room':room,'accessible':ctx.get('accessible',False),'target_teacher':label})
                    return '👤 '+label+'\n'+note+'\n\n'+room_route(c,uid,room,ctx.get('accessible',False))
                if view=='teachers':
                    navigate(c,uid,'teacher',{'name':label,'accessible':ctx.get('accessible',False)})
                    return legacy(c,uid,'Преподаватель '+label,timezone,now)
                if view=='rooms':
                    from .navigation import destination_rooms
                    from .bot import group_key
                    room=next(r['name'] for r in destination_rooms(c) if group_key(r['name'])==str(value))
                    navigate(c,uid,'route',{'room':room,'accessible':ctx.get('accessible',False)})
                    return room_route(c,uid,room,ctx.get('accessible',False))
                if view=='sources':
                    from .wayfinding import arrive
                    return arrive(c,uid,str(value),method='manual',now=now)
                if view=='lesson_destinations':
                    from .lesson_navigation import find,card
                    day=ctx.get('date') or now.date().isoformat()
                    try:lesson=find(c,uid,day,str(value))
                    except ValidationError as e:return str(e)
                    navigate(c,uid,'route',{'room':lesson['room'],'accessible':ctx.get('accessible',False),
                                           'target_lesson':lesson['key'],'target_day':day})
                    return '📅 '+day[8:10]+'.'+day[5:7]+'.'+day[:4]+'\n'+card(lesson)+'\n\n'+room_route(c,uid,lesson['room'],ctx.get('accessible',False))
                table='events' if view=='events' else 'announcements'
                row=c.execute(f'SELECT * FROM {table} WHERE id=?',(int(value),)).fetchone()
                navigate(c,uid,'detail')
                if view=='events':
                    from .formatting import format_event
                    return format_event(row,timezone)
                return row['title']+'\n'+row['body']
        except (ValueError,TypeError,KeyError):
            return 'Этот выбор недоступен. Используйте кнопки текущего раздела.'
        return 'Этот выбор относится к другому разделу. Используйте кнопки ниже.'
    if stage in ('role','group'):
        answer=legacy(c,uid,text,timezone,now)
        if dialog(c,uid)['stage']=='ready':
            navigate(c,uid,'home',push=False)
        return answer
    if low=='настройки':
        navigate(c,uid,'settings')
        set_stage(c,uid,'settings')
        return 'Настройки. Выберите, что изменить.'
    if low in ('к моей паре','другой день'):
        # Open the page containing today or the next available date. Older days stay reachable.
        dates = items(c,uid,'lesson_days',now)
        anchor = ctx.get('date') if low=='другой день' else None
        anchor = anchor or now.date().isoformat()
        index = next((i for i,(day,_) in enumerate(dates) if day>=anchor), max(0,len(dates)-1))
        navigate(c,uid,'lesson_days',{'accessible':ctx.get('accessible',False),'page':index//PAGE_SIZE})
        return title(c,uid,now)
    if low in ('сегодня','завтра') and view in ('lesson_days','lesson_calendar','lesson_destinations'):
        day=(now.date()+timedelta(days=int(low=='завтра'))).isoformat()
        navigate(c,uid,'lesson_destinations',{'date':day,'accessible':ctx.get('accessible',False)})
        return title(c,uid,now)
    mapping={'найти преподавателя':'teachers','навигация':'navigation','выбрать кабинет':'rooms','другой кабинет':'rooms','объявления':'announcements','мероприятия':'events'}
    if low in mapping:
        navigate(c,uid,mapping[low],{'accessible':ctx.get('accessible',False)} if low in ('выбрать кабинет','другой кабинет') else {})
        return title(c,uid,now)
    if low=='выбрать дату':
        d=date.fromisoformat(ctx['date']) if view in ('schedule','date','lesson_destinations') and ctx.get('date') else now.date()
        goal='lesson_calendar' if view in ('lesson_days','lesson_destinations','lesson_calendar') else 'calendar'
        navigate(c,uid,goal,{'year':d.year,'month':d.month,'accessible':ctx.get('accessible',False)})
        return title(c,uid,now)
    if low=='без лестниц':
        if view=='route' and ctx.get('room'):
            navigate(c,uid,'route',{**ctx,'accessible':True},push=False,preserve=True)
            return room_route(c,uid,ctx['room'],True)
        navigate(c,uid,'rooms',{'accessible':True})
        return 'Выберите кабинет. Будет построен доступный маршрут без недоступных переходов.'
    if low=='обычный маршрут' and view=='route' and ctx.get('room'):
        navigate(c,uid,'route',{**ctx,'accessible':False},push=False,preserve=True)
        return room_route(c,uid,ctx['room'],False)
    if low=='где я?':
        navigate(c,uid,'navigation')
        return title(c,uid,now)
    if low=='как сканировать qr':
        navigate(c,uid,'qr_scan',ctx)
        return title(c,uid,now)
    if low=='маршрут к преподавателю':
        if view=='teacher':
            name=ctx.get('name')
            from .wayfinding import teacher_destination
            try:room,note=teacher_destination(c,uid,name,now)
            except ValidationError as e:return str(e)
            navigate(c,uid,'route',{'room':room,'target_teacher':name,'accessible':ctx.get('accessible',False)})
            return note+'\n\n'+room_route(c,uid,room,ctx.get('accessible',False))
        navigate(c,uid,'teachers')
        return title(c,uid,now)
    if low=='помощь':
        navigate(c,uid,'help')
        return 'Все основные действия доступны кнопками. «Назад» возвращает на предыдущий шаг, «Главное меню» — к разделам. Роль и группа меняются в настройках. Для навигации сначала отсканируйте QR-код в здании.'
    if 'изменени' in low:
        navigate(c,uid,'changes')
    return legacy(c,uid,text,timezone,now)


def start_message(c,uid):
    from .bot import button
    from .service import enqueue
    enqueue(c,uid,f'button-flow-v2:{uid}','🦊 Лисёнок КЭШ. Все основные действия теперь доступны кнопками. Нажмите «Начать».',keyboard={'one_time':False,'buttons':[[button('Начать',positive=True)]]})


def activation_prompt(c,uid,await_code=False):
    from .bot import set_stage
    set_stage(c,uid,'group')
    navigate(c,uid,'activation',{'await_code':await_code},push=False)
    return 'Вставьте сюда личный код из 12 цифр от куратора. Бот откроет расписание группы, указанной в приглашении.'


def bootstrap(db):
    with db.tx() as c:
        for row in c.execute('SELECT id FROM users WHERE allowed=1').fetchall():
            start_message(c,row[0])

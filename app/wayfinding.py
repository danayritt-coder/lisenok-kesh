"""Navigation intents independent of registration and link attribution."""
from .domain import ValidationError
from .access import can_view


def teacher_destination(c,uid,name,now):
    from .service import snapshot
    pinned=c.execute('SELECT classroom FROM teachers WHERE name=?',(name,)).fetchone()
    lessons=[r for r in snapshot(c, listed=True) if r['teacher']==name and can_view(c,uid,r['group']) and r['date']==now.date().isoformat() and r['end']>now.strftime('%H:%M')]
    lessons.sort(key=lambda r:r['start'])
    current=[r for r in lessons if r['start']<=now.strftime('%H:%M')<r['end']]
    chosen=current[0] if current else lessons[0] if lessons else None
    if chosen:
        simultaneous=[r for r in (current or lessons) if r['start']==chosen['start']]
        if len({r['room'] for r in simultaneous})>1:
            raise ValidationError('В расписании несколько параллельных кабинетов этого преподавателя. Выберите нужное занятие через «К моей паре».')
        return chosen['room'],'Кабинет '+('текущего' if current else 'ближайшего')+' занятия вашей группы по расписанию. Фактическое присутствие преподавателя не отслеживается.'
    if pinned and pinned['classroom']:
        return pinned['classroom'],'Закреплённый кабинет преподавателя. Его присутствие в кабинете не подтверждено.'
    raise ValidationError('Кабинет преподавателя не указан в доступных данных. Выберите номер кабинета напрямую.')


def arrive(c,uid,code,method='qr',now=None):
    from datetime import datetime
    from .bot import set_stage
    from .navigation import scan
    from .flow import state,navigate,room_route
    point=scan(c,uid,code,method=method)
    view,ctx,_=state(c,uid)
    set_stage(c,uid,'ready')
    notice='🧪 ДЕМОНСТРАЦИЯ — вымышленная точка.' if point['is_test'] else ''
    origin=point['label']
    if point['node_id'].startswith('photo-v1-'):
        from .photo_directions import BRIEF_NOTICE,label
        notice='🧪 '+BRIEF_NOTICE
        origin=label(point['node_id']) or origin
    answer=(notice+'\n' if notice else '')+'📍 Начальная точка сохранена: '+origin+'.'
    if method=='manual':answer+=' Начальная точка выбрана вручную.'
    pending=ctx.get('room') or ctx.get('pending_room')
    teacher=ctx.get('target_teacher')
    selected_lesson=ctx.get('target_lesson')
    if selected_lesson:
        from .formatting import date_label
        from .lesson_navigation import find,card
        try:lesson=find(c,uid,ctx.get('target_day'),selected_lesson)
        except ValidationError as e:
            navigate(c,uid,'lesson_destinations' if ctx.get('target_day') else 'lesson_days',
                     {**({'date':ctx['target_day']} if ctx.get('target_day') else {}),'accessible':ctx.get('accessible',False)},push=False,preserve=True)
            return answer+'\n\n'+str(e)
        pending=lesson['room']
        answer+='\n\n📅 '+date_label(lesson['date'])+'\n'+card(lesson)
    if teacher:
        try:pending,note=teacher_destination(c,uid,teacher,now or datetime.now().astimezone())
        except ValidationError as e:return answer+'\n\n'+str(e)
        answer+='\n'+note
    if pending:
        navigate(c,uid,'route',{'room':pending,'accessible':ctx.get('accessible',False),**({'target_teacher':teacher} if teacher else {}),
                              **({'target_lesson':selected_lesson,'target_day':ctx.get('target_day')} if selected_lesson else {})},push=False,preserve=True)
        directions=room_route(c,uid,pending,ctx.get('accessible',False))
        if notice:
            directions=directions.removeprefix(notice+'\n\n')
        return answer+'\n\n'+directions
    if view in ('lesson_days','lesson_calendar','lesson_destinations') and can_view(c,uid):
        from .flow import title
        from datetime import datetime
        return answer+'\n\n'+title(c,uid,now or datetime.now().astimezone())
    navigate(c,uid,'rooms',{'accessible':ctx.get('accessible',False)},push=False)
    return answer+'\n\nВыберите, куда идти. Для поиска по расписанию нажмите «К моей паре» или «К преподавателю».'

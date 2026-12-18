"""Public, read-only QR navigator. No student data, tokens or admin endpoints."""
from html import escape
from urllib.parse import quote
from .domain import ValidationError
from .navigation import route,resolve_room,destination_rooms,active_nodes

STYLE='''body{font:17px/1.5 system-ui,sans-serif;background:#f4f5f7;color:#222;margin:0}main{max-width:720px;margin:auto;padding:20px}section{background:white;border:1px solid #ddd;border-radius:16px;padding:22px;margin:16px 0}h1{font-size:25px;margin:8px 0}h2{font-size:20px}label{display:block;margin:18px 0 8px}select,button{width:100%;font:inherit;padding:13px;border-radius:10px;border:1px solid #aaa;background:white}button,.button{background:#247b49;color:white;border:0;cursor:pointer;text-decoration:none;display:block;text-align:center;padding:13px;border-radius:10px}input{width:22px;height:22px;vertical-align:middle}.warning{background:#fff0d6;border:1px solid #db941d;padding:14px;border-radius:10px}.muted{color:#606674}ol{padding-left:28px}li{padding:10px 0}.trail{display:flex;flex-direction:column;gap:0}.point{border-left:4px solid #247b49;padding:9px 16px;margin-left:10px}.error{color:#9b241e}small{font-size:14px}'''


def page(c,code,room=None,teacher=None,accessible=False,group_id=0):
    q=c.execute('SELECT n.* FROM qr_codes q JOIN navigation_nodes n ON n.id=q.node_id WHERE q.code=? AND q.active=1',(code,)).fetchone()
    allowed=active_nodes(c)
    if not q or q['id'] not in allowed:
        raise ValidationError('Этот QR-код отключён или не существует. Отсканируйте другой код.')
    esc=lambda x:escape(str(x),quote=True)
    start=q['id']
    rooms=destination_rooms(c)
    teachers=[r for r in c.execute('SELECT t.name,t.classroom,r.node_id FROM listed_teachers t JOIN classrooms r ON r.name=t.classroom WHERE r.node_id IS NOT NULL ORDER BY t.name') if r['node_id'] in allowed]
    teacher_options='<option value="">Выберите преподавателя</option>'+''.join('<option value="'+esc(t['name'])+'"'+(' selected' if teacher==t['name'] else '')+'>'+esc(t['name'])+' — '+esc(t['classroom'])+'</option>' for t in teachers)
    warning='<p class="warning">🧪 ДЕМОНСТРАЦИЯ. Схема вымышленная, не план настоящего колледжа.</p>' if q['is_test'] else ''
    content=warning+'<section><h1>🦊 Куда пройти?</h1><p>📍 Вы у точки: <strong>'+esc(q['label'])+'</strong></p><p>Этаж: '+esc(q['floor'] or 'не указан')+'</p><p class="muted">Начало пути взято из этого QR. Если вы уже ушли отсюда, отсканируйте код у новой точки.</p></section>'
    result=None;error=None;target=None
    if room or teacher:
        if room and teacher:
            error='Выберите кабинет или преподавателя, один вариант.'
        elif teacher:
            row=next((r for r in teachers if r['name']==teacher),None)
            if row:
                try:
                    target=resolve_room(c,row['classroom'])['node_id']
                except ValidationError as e:
                    error=str(e)
            else:
                error='Кабинет этого преподавателя не настроен. Выберите кабинет из списка.'
        else:
            try:
                target=resolve_room(c,room)['node_id']
            except ValidationError as e:
                error='Такой кабинет не настроен. '+str(e)
        if target:
            try:
                result=route(c,start,target,accessible)
            except ValidationError as e:
                error=str(e)
    room_options='<option value="">Выберите номер кабинета</option>'+''.join('<option value="'+esc(r['name'])+'"'+(' selected' if room and target==r['node_id'] else '')+'>'+esc(r['display'])+'</option>' for r in rooms)
    action='/n/'+quote(code,safe='')
    mode='<label><input type="checkbox" name="accessible" value="true"'+(' checked' if accessible else '')+'> Без лестниц</label>'
    forms='<section><h2>До кабинета</h2><form action="'+action+'#route" method="get"><label for="room">Выберите нужный кабинет</label><select id="room" name="room" required>'+room_options+'</select>'+mode+'<button type="submit">Показать маршрут</button></form></section>'
    if teachers:
        forms+='<section><h2>До кабинета преподавателя</h2><form action="'+action+'#route" method="get"><label for="teacher">Преподаватель</label><select id="teacher" name="teacher" required>'+teacher_options+'</select><small class="muted">Только закреплённый кабинет из справочника. Это не подтверждение, что преподаватель сейчас находится там.</small>'+mode+'<button type="submit">Показать путь к кабинету</button></form></section>'
    if error:
        content+='<section id="route" role="alert"><h2>Маршрут пока недоступен</h2><p class="error">'+esc(error)+'</p><p>Проверьте выбранный кабинет и режим. Не ориентируйтесь по неподтверждённым инструкциям.</p></section>'
    if result:
        if result['is_test'] and not q['is_test']:
            content+='<p class="warning">Маршрут содержит демонстрационные точки.</p>'
        content+='<section id="route"><h2>Маршрут до '+esc(result['to'])+'</h2><p>Режим: '+('без лестниц' if accessible else 'обычный')+'</p>'
        if result.get('orientation'):
            content+='<p><strong>Перед началом:</strong> '+esc(result['orientation'])+'</p>'
        if result['steps']:
            content+='<ol>'+''.join('<li>'+esc(step)+'</li>' for step in result['steps'])+'</ol>'
        else:
            content+='<p>Вы уже у выбранной точки.</p>'
        content+='<h2>Схема пути</h2><p class="muted">Последовательность точек, не масштабный план здания.</p><div class="trail">'+''.join('<div class="point">'+esc(point['label'])+'<br><small>Этаж '+esc(point['floor'] or 'не указан')+'</small></div>' for point in result['points'])+'</div><p><a href="'+action+'">Выбрать другой кабинет</a></p></section>'
    content+=forms
    if group_id:
        content+='<section><h2>Кабинет вашей пары</h2><p>Своё расписание откройте в боте под подтверждённым аккаунтом. В навигации выберите «К моей паре». Если VK не сохранил точку, кнопкой «Указать точку» выберите «'+esc(q['label'])+'».</p><a class="button" href="https://vk.me/club'+str(int(group_id))+'?ref=qr_'+quote(code,safe='')+'">Открыть бота VK</a></section>'
    return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Лисёнок КЭШ — маршрут</title><style>'+STYLE+'</style></head><body><main>'+content+'<p class="muted">QR показывает точку, где он размещён, а не отслеживает движение телефона.</p></main></body></html>'

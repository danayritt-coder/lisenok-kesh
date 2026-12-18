import hashlib
import heapq
import html
import io
import math
import re
import time
import uuid
import zipfile
import os
from urllib.parse import urlparse
from .domain import ValidationError

LOCATION_TTL=2*60*60


def active_nodes(c):
    setting=c.execute("SELECT value FROM app_settings WHERE key='navigation_active_set'").fetchone()
    mode=setting[0] if setting else 'all'
    rows=[dict(r) for r in c.execute('SELECT * FROM navigation_nodes')]
    if mode=='college':rows=[r for r in rows if not r['is_test']]
    elif mode=='photo-plan-v1':rows=[r for r in rows if r['id'].startswith('photo-v1-')]
    elif mode=='legacy':rows=[r for r in rows if not r['id'].startswith('photo-v1-')]
    return {r['id']:r for r in rows}


def room_number(value):
    parts=re.findall(r'(?<!\d)\d{1,4}[А-Яа-яA-Za-z]?(?!\d)',str(value))
    return parts[0].upper() if len(parts)==1 else None


def resolve_room(c,value):
    """Exact alias first; a bare number must identify one physical point."""
    if not isinstance(value,str) or not value.strip():
        raise ValidationError('Выберите номер кабинета')
    allowed=active_nodes(c)
    rows=[r for r in c.execute('SELECT r.name,r.node_id,n.label,n.floor,n.is_test FROM classrooms r JOIN navigation_nodes n ON n.id=r.node_id ORDER BY r.name') if r['node_id'] in allowed]
    exact=next((dict(r) for r in rows if r['name'].casefold()==value.strip().casefold()),None)
    if exact:
        return exact
    number=room_number(value)
    candidates=[dict(r) for r in rows if number and room_number(r['name'])==number]
    points={r['node_id'] for r in candidates}
    if len(points)>1:
        raise ValidationError('Кабинет '+number+' найден в нескольких местах. Выберите полное название кабинета/корпуса из списка.')
    if not candidates:
        raise ValidationError('Кабинет '+value.strip()+' не привязан к точке на схеме. Администратору нужно добавить его в навигацию.')
    return candidates[0]


def destination_rooms(c):
    allowed=active_nodes(c)
    rows=[r for r in c.execute('SELECT r.name,r.node_id,n.label,n.floor,n.is_test FROM classrooms r JOIN navigation_nodes n ON n.id=r.node_id ORDER BY r.name') if r['node_id'] in allowed]
    result=[];seen=set()
    for row in rows:
        if row['node_id'] in seen:
            continue
        seen.add(row['node_id']);item=dict(row)
        number=room_number(row['name'])
        item['display']='Кабинет '+number if number else row['name']
        if row['floor']:
            item['display']+=' · этаж '+row['floor']
        same=[r for r in rows if r['node_id']!=row['node_id'] and number and room_number(r['name'])==number]
        if same:
            item['display']+=' · '+row['label']
        result.append(item)
    # Named places in the teaching scheme would otherwise be buried under
    # six pages of classroom numbers. Keep the order of custom maps intact.
    if result and all(r['node_id'].startswith('photo-v1-') for r in result):
        result.sort(key=lambda r: (r['name'].isdigit(), r['floor'], r['name']))
    return result


def scan(c,uid,code,now=None,method='qr'):
    now=time.time() if now is None else now
    row=c.execute('SELECT q.*,n.label,n.is_test FROM qr_codes q JOIN navigation_nodes n ON n.id=q.node_id WHERE q.code=? AND q.active=1',(code,)).fetchone()
    if not row:
        raise ValidationError('QR-код не найден или отключён. Отсканируйте действующий код.')
    if row['node_id'] not in active_nodes(c):
        raise ValidationError('Этот QR относится к другой схеме здания. Используйте QR действующей схемы.')
    if method not in ('qr','manual','miniapp'):
        raise ValidationError('Неизвестный способ выбора точки')
    c.execute('UPDATE users SET last_node=?,last_scanned_at=?,last_qr_code=?,last_location_method=? WHERE id=?',(row['node_id'],now,code,method,uid))
    return dict(row)


def location(c,uid,now=None):
    now=time.time() if now is None else now
    user=c.execute('SELECT last_node,last_scanned_at,last_qr_code FROM users WHERE id=?',(uid,)).fetchone()
    if not user or not user['last_node'] or user['last_scanned_at'] is None or not 0<=now-user['last_scanned_at']<LOCATION_TTL:
        raise ValidationError('Отсканируйте QR-код у вашей текущей точки. Предыдущая позиция действует два часа.')
    if user['last_node'] not in active_nodes(c):
        raise ValidationError('Схема здания изменилась. Отсканируйте QR действующей схемы.')
    code=c.execute('SELECT active,node_id FROM qr_codes WHERE code=?',(user['last_qr_code'],)).fetchone()
    if not code or not code['active'] or code['node_id']!=user['last_node']:
        raise ValidationError('QR начальной точки отключён или изменён. Отсканируйте новый код.')
    return user['last_node']


def route(c,start,target,accessible=False):
    nodes=active_nodes(c)
    if start not in nodes or target not in nodes:
        raise ValidationError('Неизвестная начальная или конечная точка')
    graph={}
    for edge in c.execute('SELECT * FROM navigation_edges WHERE closed=0'):
        if edge['source'] not in nodes or edge['target'] not in nodes:continue
        if accessible and not edge['accessible']:
            continue
        if not math.isfinite(edge['cost']) or edge['cost']<=0:
            raise ValidationError('У перехода недопустимая стоимость')
        graph.setdefault(edge['source'],[]).append(dict(edge))
    queue=[(0,start)]
    distances={start:0}
    parent={}
    while queue:
        cost,node=heapq.heappop(queue)
        if cost!=distances[node]:
            continue
        if node==target:
            path=[target]; steps=[]
            while path[-1]!=start:
                previous,instruction=parent[path[-1]]
                path.append(previous);steps.append(instruction)
            path.reverse();steps.reverse()
            result={'from':nodes[start]['label'],'to':nodes[target]['label'],'cost':cost,'steps':steps,'path':path,'points':[nodes[p] for p in path],'accessible':accessible,'is_test':any(nodes[p]['is_test'] for p in path)}
            if all(p.startswith('photo-v1-') for p in path):
                from .navigation_photo_plan import NOTICE
                result['notice']=NOTICE
                from .photo_directions import describe
                # An administrator's explicit directions must take precedence
                # over geometric descriptions of the original teaching preset.
                from .navigation_photo_plan import build
                preset=build();original={(e['source'],e['target']):e['instruction'] for e in preset['passages']}
                original.update({(e['target'],e['source']):e['reverse_instruction'] for e in preset['passages']})
                original_points={p['id']:p for p in preset['points']}
                unchanged=all(original.get((a,b))==instruction for a,b,instruction in zip(path,path[1:],steps))
                unchanged=unchanged and all(key in original_points and all(nodes[key][field]==original_points[key][field] for field in ('label','floor','kind')) for key in path)
                room=original_points.get(target,{}).get('classroom')
                if room:
                    mapped=c.execute('SELECT node_id FROM classrooms WHERE name=?',(room,)).fetchone()
                    unchanged=unchanged and mapped is not None and mapped[0]==target
                instructions=describe(path) if unchanged else None
                if instructions:result.update(instructions)
            return result
        for edge in graph.get(node,[]):
            new=cost+edge['cost']
            if new<distances.get(edge['target'],float('inf')):
                distances[edge['target']]=new
                parent[edge['target']]=(node,edge['instruction'])
                heapq.heappush(queue,(new,edge['target']))
    raise ValidationError('Доступный маршрут не найден. Попробуйте другой режим или обратитесь к сотруднику колледжа.')


def format_route(result):
    lines=[]
    if result['is_test']:
        lines.append('🧪 '+result.get('brief_notice',result.get('notice','ДЕМОНСТРАЦИЯ — вымышленная схема, не маршрут реального колледжа.'))+'\n')
    lines += ['📍 Откуда: '+result['from'],'🚪 Куда: '+result['to'],'Режим: '+('Без лестниц' if result['accessible'] else 'Обычный')]
    if not result['steps']:
        lines.append('\nВы уже находитесь у выбранной точки.')
    else:
        if result.get('orientation'):lines.append('\nПеред началом: '+result['orientation'])
        lines.append('\nКак пройти:')
        lines.extend(f'{i}. {step}' for i,step in enumerate(result['steps'],1))
    lines.append('\nЕсли вы переместились, отсканируйте QR у новой точки.')
    return '\n'.join(lines)


def save_point(c,body):
    from .service import audit
    if not isinstance(body,dict) or set(body)-{'id','label','floor','kind','is_test','classroom','qr_code'}:
        raise ValidationError('Неверные поля точки')
    label=body.get('label','')
    if not isinstance(label,str) or not label.strip() or len(label)>150:
        raise ValidationError('Введите название точки до 150 символов')
    setting=c.execute("SELECT value FROM app_settings WHERE key='navigation_active_set'").fetchone()
    photo=bool(setting and setting[0]=='photo-plan-v1')
    key=body.get('id') or ('photo-v1-custom-' if photo else 'point-')+uuid.uuid4().hex[:16]
    code=body.get('qr_code') or key
    if not all(isinstance(s,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',s) for s in (key,code)):
        raise ValidationError('ID и QR-код: латиница, цифры, дефис или подчёркивание, до 80 символов')
    if key.startswith('photo-v1-') and body.get('is_test',False) is not True:
        raise ValidationError('Точки учебной схемы с условными номерами должны оставаться помеченными как демонстрационные')
    floor=body.get('floor','')
    kind=body.get('kind','checkpoint')
    if not isinstance(floor,str) or len(floor)>40 or kind not in ('checkpoint','entrance','corridor','stairs','elevator','classroom') or type(body.get('is_test',False)) is not bool:
        raise ValidationError('Неверный этаж, тип или признак демонстрации')
    room=body.get('classroom')
    if room is not None and (not isinstance(room,str) or len(room)>100):
        raise ValidationError('Введите номер или название кабинета')
    existing=c.execute('SELECT node_id FROM qr_codes WHERE code=?',(code,)).fetchone()
    if existing and existing[0]!=key:
        raise ValidationError('Этот QR-код уже закреплён за другой точкой')
    c.execute('INSERT INTO navigation_nodes(id,label,floor,kind,is_test) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label,floor=excluded.floor,kind=excluded.kind,is_test=excluded.is_test',(key,label.strip(),floor,kind,int(body.get('is_test',False))))
    c.execute('INSERT INTO qr_codes(code,node_id) VALUES(?,?) ON CONFLICT(code) DO NOTHING',(code,key))
    if 'classroom' in body and room is not None:
        # Retain referenced classroom records in historical schedules, but
        # unlink a former room number when this point is renamed or repurposed.
        c.execute('UPDATE classrooms SET node_id=NULL WHERE node_id=? AND name<>?',(key,room.strip()))
    if room and room.strip():
        c.execute('INSERT INTO classrooms(name,node_id) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET node_id=excluded.node_id',(room.strip(),key))
    audit(c,'admin','navigation.point',{'id':key,'test':body.get('is_test',False)})
    return {'id':key,'qr_code':code,'classroom':room}


def save_passage(c,body):
    from .service import audit
    if not isinstance(body,dict) or set(body)-{'source','target','cost','instruction','reverse_instruction','accessible','closed','bidirectional'}:
        raise ValidationError('Неверные поля перехода')
    source,target=body.get('source'),body.get('target')
    if not isinstance(source,str) or not isinstance(target,str) or source==target:
        raise ValidationError('Выберите две разные точки')
    if any(not c.execute('SELECT 1 FROM navigation_nodes WHERE id=?',(key,)).fetchone() for key in (source,target)):
        raise ValidationError('Одна из точек не существует')
    cost=body.get('cost',1)
    if type(cost) not in (int,float) or not math.isfinite(cost) or not 0<cost<=100000:
        raise ValidationError('Длина перехода должна быть числом больше нуля')
    for key,default in [('accessible',True),('closed',False),('bidirectional',True)]:
        if type(body.get(key,default)) is not bool:
            raise ValidationError('Настройки перехода должны быть включены или выключены')
    text=body.get('instruction','');reverse=body.get('reverse_instruction','')
    if any(not isinstance(t,str) or not t.strip() or len(t)>500 for t in ([text,reverse] if body.get('bidirectional',True) else [text])):
        raise ValidationError('Введите инструкцию для каждого выбранного направления')
    edges=[(source,target,text)]
    if body.get('bidirectional',True):
        edges.append((target,source,reverse))
    else:
        c.execute('UPDATE navigation_edges SET closed=1 WHERE source=? AND target=?',(target,source))
    for a,b,instruction in edges:
        c.execute('INSERT INTO navigation_edges VALUES(?,?,?,?,?,?) ON CONFLICT(source,target) DO UPDATE SET cost=excluded.cost,instruction=excluded.instruction,accessible=excluded.accessible,closed=excluded.closed',(a,b,cost,instruction.strip(),int(body.get('accessible',True)),int(body.get('closed',False))))
    audit(c,'admin','navigation.passage',{'source':source,'target':target,'directions':len(edges),'closed':body.get('closed',False)})
    return {'saved':len(edges)}


def validate_base_url(base_url):
    try:
        p=urlparse(base_url)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or p.fragment or p.port is not None and not 1<=p.port<=65535:
            raise ValueError()
    except (TypeError,ValueError) as e:
        raise ValidationError('Укажите полный адрес навигатора: https://ваш-домен или http://IP-ноутбука:8001') from e
    return base_url.rstrip('/')


def configured_base_url(c,settings=None):
    row=c.execute("SELECT value FROM app_settings WHERE key='navigation_base_url'").fetchone()
    return row[0] if row else getattr(settings,'navigation_base_url',os.getenv('NAVIGATION_BASE_URL',''))


def configured_qr_mode(c,settings=None):
    row=c.execute("SELECT value FROM app_settings WHERE key='navigation_qr_mode'").fetchone()
    mode=row[0] if row else getattr(settings,'navigation_qr_mode',os.getenv('NAVIGATION_QR_MODE','vk'))
    if mode not in ('vk','web','miniapp'):
        raise ValidationError('Выберите, где показывать маршрут: в боте VK или в браузере')
    return mode


def configured_qr_base_url(c,settings=None):
    if configured_qr_mode(c,settings) in ('vk','miniapp'):
        return None
    base=configured_base_url(c,settings)
    if not base:
        raise ValidationError('Для QR в браузере укажите доступный адрес навигатора')
    return validate_base_url(base)


def qr_link(group_id,code,base_url=None,mini_app_id=0):
    if mini_app_id:
        if type(mini_app_id) is not int or mini_app_id<=0 or type(group_id) is not int or group_id<=0 or not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',code):
            raise ValidationError('Настройте ID мини-приложения и сообщества')
        return f'https://vk.com/app{mini_app_id}_-{group_id}#point={code}'
    if base_url:
        if not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',code):
            raise ValidationError('Некорректный QR-код')
        return validate_base_url(base_url)+'/n/'+code
    if type(group_id) is not int or group_id<=0 or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',code):
        raise ValidationError('Настройте VK_GROUP_ID и корректный код точки')
    return f'https://vk.me/club{group_id}?ref=qr_{code}'


def qr_pack(c,group_id,demo_only=False,base_url=None,mini_app_id=0,codes=None):
    import qrcode
    allowed=active_nodes(c)
    rows=c.execute('SELECT q.code,q.node_id,n.label,n.floor,n.is_test FROM qr_codes q JOIN navigation_nodes n ON q.node_id=n.id WHERE q.active=1 ORDER BY n.floor,n.label').fetchall()
    rows=[r for r in rows if r['node_id'] in allowed and (not demo_only or r['is_test'])]
    if codes is not None:
        if not isinstance(codes,list) or not 1<=len(codes)<=500 or any(not isinstance(code,str) for code in codes):
            raise ValidationError('Выберите от 1 до 500 QR-кодов')
        selected=set(codes)
        if selected-{r['code'] for r in rows}:raise ValidationError('Один из выбранных QR отключён или не относится к активной схеме')
        rows=[r for r in rows if r['code'] in selected]
    if not rows:
        raise ValidationError('Нет действующих QR-кодов для печати')
    output=io.BytesIO();cards=[]
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for row in rows:
            link=qr_link(group_id,row['code'],base_url,mini_app_id)
            filename='qr-'+hashlib.sha256(row['code'].encode()).hexdigest()[:20]+'.png'
            image=io.BytesIO();qrcode.make(link).save(image,format='PNG')
            z.writestr(filename,image.getvalue())
            warning='<p class="warning">ДЕМОНСТРАЦИЯ: вымышленная точка</p>' if row['is_test'] else ''
            if row['node_id'].startswith('photo-v1-'):
                from .navigation_photo_plan import NOTICE
                warning='<p class="warning">'+html.escape(NOTICE)+'</p>'
            caption='Откроется мини-приложение VK. Оно передаст начальную точку боту; маршрут и выбор кабинета появятся в сообщениях сообщества.' if mini_app_id else 'Отсканируйте: откроется выбор кабинета и пошаговый маршрут.' if base_url else 'Откроется диалог VK. Эта старая ссылка зависит от передачи ref и может не сообщить боту о сканировании. Для независимого сканера подключите мини-приложение.'
            if row['node_id'].startswith('photo-v1-'):
                from .photo_directions import pose
                initial=pose(row['node_id'])
                if initial:caption+=' Перед началом: '+initial[1]
            cards.append('<section>'+warning+'<h2>'+html.escape(row['label'])+'</h2><p>Этаж: '+html.escape(row['floor'] or 'не указан')+'</p><img alt="QR" src="'+filename+'"><p>'+caption+'</p><p><a href="'+html.escape(link,quote=True)+'">Открыть маршрут</a></p><small>'+html.escape(row['code'])+'</small></section>')
        page='<!doctype html><html lang="ru"><meta charset="utf-8"><title>QR-точки Лисёнок КЭШ</title><style>body{font-family:Arial,sans-serif}section{border:2px solid #333;padding:24px;margin:16px;break-inside:avoid;text-align:center;max-width:500px}img{width:250px;height:250px}.warning{color:#9c291b;font-weight:bold}@media print{section{page-break-after:always}}</style><h1>QR-точки навигации</h1><p>Распакуйте архив. Печатайте эту страницу вместе с изображениями. QR должен физически находиться в указанной точке.</p>'+''.join(cards)+'</html>'
        z.writestr('PRINT.html',page)
        if mini_app_id:
            z.writestr('READ-ME.txt','QR открывает зарегистрированное мини-приложение VK с начальной точкой. Оно должно быть установлено в сообществе; включите app_payload в Long Poll/Callback и оставьте бот/worker запущенными. После передачи точки маршрут или выбор кабинета придёт в чат. Успех VKWebAppSendPayload не является подтверждением доставки ответа бота.\nДля локальной проверки откройте tools/START-MINIAPP-LOCAL.cmd и tools/START-MINIAPP-TUNNEL.cmd. Укажите временный HTTPS-адрес в настройках приложения. Собственный домен не нужен. При смене адреса туннеля меняется URL в настройках VK, ссылки QR с постоянным ID приложения сохраняются.\n')
        elif base_url:
            z.writestr('READ-ME.txt','QR открывают страницу маршрута по адресу '+base_url+'\n\nВыберите режим веб-страницы в панели и перезапустите START-VK.cmd в папке проекта. Административная панель остаётся локальной, на порт 8001 выходит только навигатор.\nТелефон должен иметь доступ к этому адресу. Для локального IP телефон и ноутбук должны быть в одной сети.\nСтарые QR, открывающие только чат VK, замените новыми.\nЕсли IP ноутбука изменился, обновите адрес в панели и скачайте новые коды.\n')
        else:
            z.writestr('READ-ME.txt','QR открывают сообщения сообщества VK и передают начальную точку боту.\n\n1. Запустите START-VK.cmd на ноутбуке. Окно оставьте открытым.\n2. Отсканируйте QR и откройте диалог VK. Если ответа ещё нет, нажмите «Начать» или «Навигация» на клавиатуре бота: VK передаёт метку с входящим событием, само открытие камеры не является сообщением.\n3. Бот подтвердит начальную точку и покажет кабинеты кнопками. Выберите кабинет — инструкции придут прямо в чат. Можно также выбрать «К моей паре» или «Маршрут к преподавателю»; личные данные требуют подтверждённого доступа.\n4. Если перед сканированием кабинет уже выбран в боте, после подтверждения новой точки маршрут будет рассчитан сразу к нему.\n5. Телефон и ноутбук могут быть в разных сетях: обоим нужен интернет. Порт 8001, публичный сайт и общая Wi-Fi сеть не требуются.\n6. Если точка не передалась, выберите «Указать точку» — бот явно отметит ручной выбор. Автоматическая передача ref зависит от клиента VK и требует проверки на вашем телефоне.\n\nQR обозначает точку, где размещена табличка.\n')
    return output.getvalue()

"""Teaching preset based on supplied photos; classroom numbers are invented.

No distances, door widths, ordinary access, or stair connections were surveyed.
The first-floor main entrance was confirmed by the user. Everything remains
test data until classroom positions and transitions are checked on site.
"""
from functools import lru_cache

from .navigation import save_point, save_passage
from .domain import ValidationError

PREFIX = 'photo-v1-'
NOTICE = 'УЧЕБНАЯ НАВИГАЦИЯ: основа — фотографии планов. Номера кабинетов условные; переходы и размещение дверей не проверены на месте. Не использовать для эвакуации.'

# The numbers and canteen position are provisional. Each pair faces the
# same landing in the west wing of the first-floor photo, nearest pair first.
# (first room number, door x on photo, x in cutaway)
WEST_DOORS = ((111, .312, -3), (113, .211, -6.25), (115, .134, -9.5))


def build():
    points, passages, layout = [], [], {}

    def point(key, label, floor, kind, x, y, room=None):
        key = PREFIX + key
        points.append({'id': key, 'label': 'УЧЕБНАЯ: ' + label, 'floor': str(floor), 'kind': kind,
                       'is_test': True, **({'classroom': room} if room else {})})
        layout[key] = {'x': x, 'y': y, 'floor': str(floor)}
        return key

    def passage(a, b, instruction, reverse, cost=1, stairs=False):
        passages.append({'source': a, 'target': b, 'instruction': instruction,
                         'reverse_instruction': reverse, 'cost': cost,
                         'accessible': not stairs, 'bidirectional': True})

    # Coordinates locate proposed landmarks on the original, unmodified photos.
    # А / Б mean left / right on the drawing, never a person's current heading.
    geometry = {
        1: ([.145, .282, .338, .413, .490, .548, .705], .600, .562, .645),
        2: ([.190, .356, .418, .488, .552, .623, .787], .541, .510, .578),
        3: ([.183, .286, .350, .408, .459, .519, .653], .700, .645, .768),
    }
    corridors = {}
    names = [('left-end', 'западная часть коридора'), ('stairs-a', 'лестница А — слева на плане'),
             ('left-middle', 'коридор между лестницей А и центром'), ('center', 'центральная часть коридора'),
             ('right-middle', 'коридор между центром и лестницей Б'), ('stairs-b', 'лестница Б — справа на плане'),
             ('right-end', 'восточная часть коридора')]
    for floor, (xs, y, north_y, south_y) in geometry.items():
        row = []
        for i, (key, label) in enumerate(names):
            row.append(point(f'f{floor}-{key}', label + f', этаж {floor}', floor,
                             'stairs' if key.startswith('stairs') else 'corridor', xs[i], y))
        corridors[floor] = row
        left_doors=point(f'f{floor}-left-doors',f'коридор у кабинетов {floor}09/{floor}10',floor,
                         'corridor',xs[1]-.045,y)
        chain=[row[0],left_doors,*row[1:]]
        for a,b in zip(chain,chain[1:]):
            passage(a,b,'Идите прямо по коридору.','Идите прямо по коридору.',
                    cost=.5 if (a,b) in ((row[0],left_doors),(left_doors,row[1])) else 1)
        # These are selected teaching door locations, not a room inventory.
        slots = [(1,0,'north'), (2,0,'south'), (3,2,'north'), (4,2,'south'),
                 (5,4,'north'), (6,4,'south'), (7,6,'north'), (8,6,'south'),
                 (9,1,'north'), (10,1,'south')]
        for number, anchor, side in slots:
            room = str(floor*100 + number)
            x = xs[anchor]
            if number in (9,10):
                x -= .045
            key = point('room-' + room, f'кабинет {room} — условный номер', floor, 'classroom',
                        x, north_y if side=='north' else south_y, room)
            passage(left_doors if number in (9,10) else row[anchor], key,
                    f'На учебной схеме найдите дверь с условным номером {room}. Реальный номер и положение двери нужно сверить на месте.',
                    'Выйдите из учебного кабинета к ближайшему отмеченному ориентиру коридора.', cost=.4)

    entry = point('entry', 'главный вход, этаж 1', 1, 'entrance', .413, .671)
    passage(entry, corridors[1][3], 'От главного входа пройдите прямо в центральный коридор учебного блока.',
            'Вернитесь к главному входу на первом этаже.')
    floor_names = {1:'первый', 2:'второй', 3:'третий'}
    for floor in (1,2):
        for index, stair in ((1,'А'),(5,'Б')):
            passage(corridors[floor][index], corridors[floor+1][index],
                    f'Поднимитесь по лестнице {stair} на {floor_names[floor+1]} этаж.',
                    f'Спуститесь по лестнице {stair} на {floor_names[floor]} этаж.', cost=2, stairs=True)

    # The photos show a connecting corridor on floor 1 only. Never draw an
    # ordinary passage across the blank gap on floors 2/3.
    link = point('f1-connector', 'соединительный коридор между блоками, этаж 1', 1, 'corridor', .408, .477)
    # Mark the junction in front of В, where the west corridor meets the landing.
    # The opening into the east room is slightly lower on the photograph.
    hall1 = point('f1-hall-stairs', 'лестница В у блока залов, этаж 1', 1, 'stairs', .405, .376)
    hall2 = point('f2-hall-stairs', 'лестница В у блока залов, этаж 2', 2, 'stairs', .489, .326)
    passage(corridors[1][3], link, 'Из центрального коридора первого этажа пройдите по соединительному коридору к блоку залов.',
            'По соединительному коридору вернитесь в учебный блок первого этажа.', cost=2)
    passage(link, hall1, 'Продолжайте по соединительному коридору к лестнице В в блоке залов.',
            'От лестницы В вернитесь в соединительный коридор.', cost=2)
    # This junction is in front of the staircase. Staying on floor 1
    # does not require using the stairs, even in the step-free mode.
    canteen = point('canteen', 'столовая, этаж 1 — условное место', 1, 'classroom', .515, .399, 'Столовая')
    passage(hall1, canteen, 'Перед лестницей В поверните направо ко входу в столовую. Останьтесь на первом этаже.',
            'От столовой выйдите к лестнице В на первом этаже.')
    previous = hall1
    for first, x, _ in WEST_DOORS:
        landing = point(f'f1-wing-{first}', f'коридор у кабинетов {first}/{first+1}, этаж 1',
                        1, 'corridor', x, .375)
        passage(previous, landing,
                ('Перед лестницей В поверните налево. ' if previous == hall1 else '') +
                f'Пройдите до кабинетов {first} и {first+1}.',
                'Вернитесь по коридору к лестнице В.' if previous == hall1 else
                f'Пройдите к кабинетам {first-2} и {first-1}.')
        for number, y in ((first, .346), (first+1, .399)):
            room = point(f'room-{number}', f'кабинет {number} — условный номер', 1, 'classroom', x, y, str(number))
            passage(landing, room, f'Подойдите к двери кабинета {number}.',
                    f'Выйдите из кабинета {number} в коридор.', cost=.4)
        previous = landing
    passage(hall1, hall2, 'По учебной схеме поднимитесь по лестнице В на второй этаж блока залов. Этот переход требует проверки на месте.',
            'По учебной схеме спуститесь по лестнице В на первый этаж блока залов.', cost=2, stairs=True)
    gym = point('gym', 'спортзал — подпись на плане 2-го этажа', 2, 'classroom', .324, .303, 'Спортзал')
    assembly = point('assembly', 'актовый зал — подпись на плане 2-го этажа', 2, 'classroom', .640, .303, 'Актовый зал')
    passage(hall2, gym, 'От площадки лестницы В найдите вход в спортзал, отмеченный слева на плане. Фактический доступ проверьте на месте.',
            'Из спортзала вернитесь к площадке лестницы В.')
    passage(hall2, assembly, 'От площадки лестницы В найдите вход в актовый зал, отмеченный справа на плане. Фактический доступ проверьте на месте.',
            'Из актового зала вернитесь к площадке лестницы В.')
    return {'schema':'lisenok.teaching-photo-plan.v1', 'notice':NOTICE,
            'source_address':'Учебная схема',
            'entrance_confirmed_by_user':True, 'room_numbers':'invented_with_user_authorization',
            'surveyed_on_site':False, 'elevator_present':None,
            'points':points, 'passages':passages, 'layout':layout}


@lru_cache(maxsize=1)
def public_destinations():
    """Only destinations embedded in the public map may leave the bot."""
    return frozenset(p['id'] for p in build()['points'] if p.get('classroom'))


def seed(c):
    data = build()
    for p in data['points']:
        existing = c.execute('SELECT is_test FROM navigation_nodes WHERE id=?', (p['id'],)).fetchone()
        if existing and not existing['is_test']:
            raise ValidationError('ID учебной точки уже занят реальными данными')
        if p.get('classroom'):
            occupied = c.execute('SELECT n.id,n.is_test FROM classrooms r JOIN navigation_nodes n ON n.id=r.node_id WHERE r.name=?', (p['classroom'],)).fetchone()
            if occupied and not occupied['is_test'] and not occupied['id'].startswith(PREFIX):
                raise ValidationError('Кабинет уже привязан к реальной точке: ' + p['classroom'])
        save_point(c, p)
    # Retire the old shortcut that bypassed the actual corridor projection of
    # the teaching doors 109/110 (and 209/210, 309/310). Keep IDs/QR unchanged.
    for floor in (1,2,3):
        stairs=f'{PREFIX}f{floor}-stairs-a'
        obsolete=[(f'{PREFIX}f{floor}-left-end',stairs)]
        obsolete += [(stairs,f'{PREFIX}room-{floor*100+n}') for n in (9,10)]
        for a,b in obsolete:
            c.execute('UPDATE navigation_edges SET closed=1 WHERE (source=? AND target=?) OR (source=? AND target=?)',(a,b,b,a))
    for edge in data['passages']:
        save_passage(c, edge)
    c.execute("INSERT INTO app_settings VALUES('navigation_active_set','photo-plan-v1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
    return {'test_data':True, 'points':len(data['points']), 'directed_passages':len(data['passages'])*2,
            'start_qr':PREFIX+'entry', 'notice':NOTICE}

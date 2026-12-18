"""Turn-by-turn instructions in a declared visitor frame, not map jargon.

Screen axes are used only inside this module. The printed QR and the message
state how the visitor should stand, because a QR identifies a place, not gaze.
"""
from .navigation_photo_plan import build, PREFIX

BRIEF_NOTICE='УЧЕБНЫЙ МАРШРУТ. Номера кабинетов условные. Место столовой и проходы требуют проверки.'


def direction(a,b):
    dx,dy=b['x']-a['x'],b['y']-a['y']
    if abs(dx)>abs(dy):return 1 if dx>0 else 3  # right / left on image
    return 2 if dy>0 else 0                    # down / up on image


def stair(key):
    if key.endswith('-stairs-a'):return 'А'
    if key.endswith('-stairs-b'):return 'Б'
    if key.endswith('-hall-stairs'):return 'В'
    return None


def label(key,data=None):
    data=data or build();point=next((p for p in data['points'] if p['id']==key),None)
    if point is None:return None
    floor=point['floor']
    if stair(key):return f'Лестница {stair(key)}, {floor} этаж, у двери'
    if point.get('classroom'):
        name=point['classroom']
        return (f'Кабинет {name}' if name.isdigit() else name)+f', {floor} этаж'
    if point['kind']=='entrance':return 'Главный вход, 1 этаж'
    if key.endswith('-connector'):return 'Соединительный коридор, 1 этаж'
    if '-wing-' in key:
        first=int(key.rsplit('-',1)[-1])
        return f'У кабинетов {first} и {first+1}, 1 этаж'
    return f'Коридор, {floor} этаж'


def pose(key,data=None):
    data=data or build();points={p['id']:p for p in data['points']}
    point=points.get(key)
    if point is None:return None
    if stair(key):return 2,f'Встаньте спиной к двери лестницы {stair(key)}, лицом в коридор.'
    if point['kind']=='entrance':return 0,'Встаньте спиной к главному входу, лицом в здание.'
    neighbours=[]
    for edge in data['passages']:
        if edge['source']==key:neighbours.append(edge['target'])
        elif edge['target']==key:neighbours.append(edge['source'])
    if point.get('classroom') and neighbours:
        heading=direction(data['layout'][key],data['layout'][neighbours[0]])
        room=point['classroom']
        if room.isdigit():
            text=f'Встаньте спиной к двери кабинета {room}, лицом в коридор.'
        elif key==PREFIX+'canteen':
            text='Встаньте спиной ко входу в столовую, лицом к лестнице В.'
        else:
            text=f'Встаньте спиной ко входу в {room.lower()}, лицом к лестничной площадке.'
        return heading,text
    if '-wing-' in key:return 1,'Встаньте лицом к лестнице В.'
    if key==PREFIX+'f1-connector':return 0,'Встаньте лицом к блоку залов, спиной к главному входу.'
    # Other corridor QR use an explicit, visible reference instead of assuming
    # the phone's compass or an unrecorded heading.
    floor=point['floor'];right=f'{PREFIX}f{floor}-stairs-b'
    if right in points and data['layout'][key]['x']<data['layout'][right]['x']:
        return 1,'Встаньте лицом в сторону двери лестницы Б.'
    return 3,'Встаньте лицом в сторону двери лестницы А.'


def turn(heading,wanted):
    return {0:'',1:'Поверните направо',2:'Развернитесь',3:'Поверните налево'}[(wanted-heading)%4]


def describe(path):
    data=build();points={p['id']:p for p in data['points']};layout=data['layout']
    if not path or any(key not in points for key in path):return None
    start_pose=pose(path[0],data);heading=start_pose[0];steps=[];i=0
    while i<len(path)-1:
        a,b=path[i:i+2];pa,pb=points[a],points[b]
        if pa['floor']!=pb['floor']:
            # Merge consecutive flights on the same staircase; re-establish
            # visitor orientation after exiting, never carry map deltas across
            # photographs or assume how many turns the flight itself contains.
            letter=stair(a)
            if not letter or letter!=stair(b):return None
            enter=turn(heading,0)
            steps.append((enter+' и войдите' if enter else 'Войдите')+f' в дверь лестницы {letter}.')
            j=i+1
            while j+1<len(path) and stair(path[j+1])==letter and points[path[j+1]]['floor']!=points[path[j]]['floor'] and (int(points[path[j+1]]['floor'])-int(points[path[j]]['floor']))*(int(pb['floor'])-int(pa['floor']))>0:j+=1
            end=points[path[j]]['floor']
            steps.append(('Поднимитесь' if int(end)>int(pa['floor']) else 'Спуститесь')+f' по лестнице {letter} на {end}-й этаж.')
            steps.append(f'На {end}-м этаже выйдите в коридор и встаньте спиной к двери лестницы.')
            heading=2;i=j;continue
        if pa.get('classroom'):
            heading=direction(layout[a],layout[b])
            room=pa['classroom']
            if a==PREFIX+'canteen':
                steps.append('От столовой пройдите к лестнице В на первом этаже.')
            else:
                steps.append(f'От двери кабинета {room} пройдите в коридор.' if room.isdigit() else 'От входа в зал пройдите к лестничной площадке.')
            i+=1;continue
        if pb.get('classroom'):
            wanted=direction(layout[a],layout[b]);relative=(wanted-heading)%4
            room=pb['classroom']
            name=f'Кабинет {room}' if room.isdigit() else room
            if relative==2:steps.append('Развернитесь. '+name+' — прямо перед вами.')
            else:steps.append(name+' — '+{0:'прямо перед вами',1:'дверь справа',3:'дверь слева'}[relative]+'.')
            i+=1;continue
        wanted=direction(layout[a],layout[b]);j=i+1
        while j+1<len(path):
            p,q=points[path[j]],points[path[j+1]]
            if p['floor']!=q['floor'] or p.get('classroom') or q.get('classroom') or direction(layout[path[j]],layout[path[j+1]])!=wanted:break
            j+=1
        motion=turn(heading,wanted)
        instruction=(motion+' и идите прямо' if motion else 'Идите прямо')+' по коридору'
        end=path[j]
        if end==PREFIX+'f1-hall-stairs' and wanted==0:
            instruction=(motion+' и пройдите' if motion else 'Пройдите')+' по переходу до лестницы В'
            if j+1<len(path) and points[path[j+1]]['floor']=='1':
                instruction+='. Оставайтесь на первом этаже'
        elif stair(end):instruction+=f' до двери лестницы {stair(end)}'
        elif end==PREFIX+'f1-center':
            instruction+=' до перехода напротив главного входа' if wanted in (1,3) else ' до пересечения коридоров'
        elif '-wing-' in end:
            first=int(end.rsplit('-',1)[-1])
            instruction+=f' до кабинетов {first} и {first+1}'
        steps.append(instruction+'.');heading=wanted;i=j
    return {'steps':steps,'orientation':start_pose[1] if len(path)>1 else '',
            'from':label(path[0],data),'to':label(path[-1],data),'brief_notice':BRIEF_NOTICE}

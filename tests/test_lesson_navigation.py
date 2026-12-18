from datetime import datetime
from zoneinfo import ZoneInfo
import json
from app.access import grant,revoke
from app.bot import respond,keyboard_for,payload_text,group_key
from app.config import Settings
from app.events import process_event
from app.flow import state,navigate,items
from app.lesson_navigation import choices,card
from app.navigation_photo_plan import seed,PREFIX
from app.service import preview,publish
from app.domain import normalize
from app.db import Database

NOW=datetime(2026,11,26,15,tzinfo=ZoneInfo('Europe/Moscow'))
SETTINGS=Settings(vk_group_id=12345,vk_mini_app_id=98765)


def lesson(key,day='2026-11-26',number=1,room='205',group='TEST-101',**extra):
    return {'lesson_id':key,'group':group,'date':day,'number':number,'start':f'{7+number:02d}:00',
            'end':f'{7+number:02d}:45','subject':'TEST предмет '+key,'teacher':'TEST преподаватель',
            'room':room,**extra}


def put(db,rows):
    payload={'mode':'full','scope':{'groups':['TEST-101','TEST-OTHER'],'from':'2026-11-01','to':'2026-12-31'},'lessons':[normalize(r) for r in rows]}
    publish(db,preview(db,payload,'TEST-only.json')['id'])


def setup(db,rows):
    put(db,rows)
    with db.tx() as c:
        seed(c);grant(c,42,'TEST-101','student');respond(c,42,'Начать',now=NOW)


def click(c,label):
    action=next(b['action'] for row in keyboard_for(c,42,now=NOW,settings=SETTINGS)['buttons'] for b in row if b['action']['label']==label)
    return respond(c,42,payload_text(c,action.get('payload'),label),now=NOW)


def pick_first(c):
    action=keyboard_for(c,42,now=NOW)['buttons'][0][0]['action']
    return respond(c,42,payload_text(c,action.get('payload'),action['label']),now=NOW)


def scan_event(db,index,code=PREFIX+'f2-stairs-a'):
    process_event(db,SETTINGS,{'type':'app_payload','group_id':12345,'event_id':f'TEST-LESSON-{index}',
        'object':{'user_id':42,'app_id':98765,'payload':json.dumps({'v':1,'action':'nav_scan','code_data':'LISENOK:NAV:1:'+code,'request_id':f'TEST-lesson-request-{index:08d}'})}})
    with db.read() as c:
        return c.execute("SELECT message FROM notifications WHERE dedupe_key LIKE 'miniapp:%' ORDER BY id DESC LIMIT 1").fetchone()[0]


def test_days_today_calendar_and_past_lessons_are_selectable_only_for_own_group(db):
    setup(db,[lesson('TEST-yesterday','2026-11-25'),lesson('TEST-today'),lesson('TEST-tomorrow','2026-11-27'),lesson('TEST-hidden','2026-12-03',group='TEST-OTHER')])
    with db.tx() as c:
        assert 'На какой день' in respond(c,42,'К моей паре',now=NOW)
        assert state(c,42)[0]=='lesson_days'
        available=items(c,42,'lesson_days',NOW)
        assert [d for d,_ in available]==['2026-11-25','2026-11-26','2026-11-27']
        text=click(c,'Сегодня')
        assert 'TEST-today' in text and 'TEST-tomorrow' not in text
        assert 'Кабинет: 205' in text and '08:00–08:45' in text
        click(c,'Другой день');click(c,'Завтра')
        assert state(c,42)[1]['date']=='2026-11-27'
        click(c,'Выбрать дату')
        assert state(c,42)[0]=='lesson_calendar'
        click(c,'25')
        assert 'TEST-yesterday' in __import__('app.flow',fromlist=['title']).title(c,42,NOW)
        assert state(c,42)[1]['date']=='2026-11-25'
        click(c,'Назад');assert state(c,42)[0]=='lesson_calendar'
        click(c,'Месяц →');assert state(c,42)[1]['month']==12
        click(c,'3')
        assert 'TEST-hidden' not in __import__('app.flow',fromlist=['title']).title(c,42,NOW)
        assert items(c,42,'lesson_destinations',NOW)==[]


def test_pair_choice_without_qr_is_retained_and_reroutes_after_each_scan(db):
    setup(db,[lesson('TEST-target')])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Сегодня')
        reply=pick_first(c)
        assert 'TEST-target' in reply and 'Отсканируйте' in reply
        assert state(c,42)[1]['target_day']=='2026-11-26'
        assert scanner_hash(c)=='scan&return=chat&to=photo-v1-room-205'
    first=scan_event(db,1)
    second=scan_event(db,2,PREFIX+'f2-stairs-b')
    assert 'Кабинет 205' in first and 'Поверните налево' in first
    assert 'Кабинет 205' in second and 'Поверните направо' in second
    assert 'TEST-target' in first and 'TEST-target' in second
    with db.tx() as c:
        click(c,'Назад')
        assert state(c,42)[0]=='lesson_destinations' and state(c,42)[1]['date']=='2026-11-26'


def scanner_hash(c):
    rows = keyboard_for(c,42,now=NOW,settings=SETTINGS)['buttons']
    return next(b['action']['hash'] for row in rows for b in row if b['action']['type']=='open_app')


def test_fresh_miniapp_link_never_discloses_lesson_details_or_revoked_target(db):
    setup(db,[lesson('SENSITIVE')])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW)
        click(c,'Сегодня')
        pick_first(c)
        click(c,'Без лестниц')
        assert scanner_hash(c)=='scan&return=chat&to=photo-v1-room-205&accessible=1'
        revoke(c,42)
        assert 'to=' not in scanner_hash(c)


def test_teacher_miniapp_link_uses_public_room_only_and_refreshes_when_changed(db):
    setup(db,[lesson('TEACHER-ROOM')])
    with db.tx() as c:
        c.execute("UPDATE teachers SET classroom='301' WHERE name='TEST преподаватель'")
        navigate(c,42,'route',{'room':'105','target_teacher':'TEST преподаватель'})
        assert scanner_hash(c)=='scan&return=chat&to=photo-v1-room-301'
        c.execute("UPDATE teachers SET classroom='107' WHERE name='TEST преподаватель'")
        assert scanner_hash(c)=='scan&return=chat&to=photo-v1-room-107'


def test_scanning_while_choosing_a_day_keeps_the_date_picker(db):
    setup(db,[lesson('TEST-target')])
    with db.tx() as c:respond(c,42,'К моей паре',now=NOW)
    text=scan_event(db,3)
    assert 'На какой день' in text
    with db.tx() as c:assert state(c,42)[0]=='lesson_days'


def test_missing_room_has_explicit_message_and_does_not_set_a_route(db):
    setup(db,[lesson('TEST-no-room',room='')])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Сегодня')
        text=pick_first(c)
        assert 'не указан кабинет' in text and 'Как пройти' not in text
        assert state(c,42)[0]=='lesson_destinations' and 'target_lesson' not in state(c,42)[1]


def test_unknown_room_is_not_silently_replaced_with_a_demo_classroom(db):
    setup(db,[lesson('TEST-unknown',room='999')])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Сегодня')
        text=pick_first(c)
        assert '999' in text and 'не привязан' in text and 'Как пройти' not in text


def test_current_published_room_is_rechecked_and_cancelled_lesson_does_not_use_old_room(db):
    rows=[lesson('TEST-target')];setup(db,rows)
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Сегодня');pick_first(c)
    rows[0]['room']='206';put(db,rows)
    text=scan_event(db,4)
    assert 'Кабинет 206' in text and 'Кабинет: 206' in text
    put(db,[])
    text=scan_event(db,5)
    assert 'изменилась или удалена' in text and 'Как пройти' not in text


def test_revoked_access_and_forged_foreign_lesson_cannot_reveal_a_schedule(db):
    foreign=lesson('TEST-HIDDEN',group='TEST-OTHER');setup(db,[lesson('TEST-visible'),foreign])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Сегодня')
        reply=respond(c,42,'__ui:'+json.dumps({'cmd':'pick','value':group_key(foreign['lesson_id'])}),now=NOW)
        assert 'недоступна' in reply and 'TEST-HIDDEN' not in reply
        pick_first(c);revoke(c,42)
        reply=respond(c,42,'К моей паре',now=NOW)
        assert 'TEST-visible' not in reply
        assert items(c,42,'lesson_days',NOW)==[]


def test_dates_and_lesson_pages_stay_within_vk_keyboard_limits(db):
    rows=[lesson(f'TEST-many-{i}',number=i) for i in range(1,17)]
    rows += [lesson(f'TEST-day-{i}',day=f'2026-12-{i:02d}') for i in range(1,15)]
    setup(db,rows)
    with db.tx() as c:
        for view,context,pages in [('lesson_days',{},3),('lesson_destinations',{'date':'2026-11-26'},3)]:
            seen=[]
            for page in range(pages):
                navigate(c,42,view,{**context,'page':page},push=False)
                keyboard=keyboard_for(c,42,now=NOW,settings=SETTINGS)
                assert len(keyboard['buttons'])<=10 and all(len(row)<=4 for row in keyboard['buttons'])
                for row in keyboard['buttons']:
                    for button in row:
                        payload=json.loads(button['action'].get('payload','{}'))
                        if payload.get('cmd')=='pick':seen.append(payload['value'])
            assert len(seen)==len(set(seen))==len(items(c,42,view,NOW))


def test_matching_halves_merge_but_changed_room_or_subgroup_remains_separate(db):
    one=lesson('TEST-half-1',number=1,pair_number='1',part_number='1',subject='TEST same')
    two=lesson('TEST-half-2',number=2,pair_number='1',part_number='2',subject='TEST same')
    setup(db,[one,two])
    with db.read() as c:
        values=choices(c,42,'2026-11-26')
        assert len(values)==1 and len(values[0]['rows'])==2
        assert values[0]['start']=='08:00' and values[0]['end']=='09:45'
        assert 'Части: 08:00–08:45, 09:00–09:45' in card(values[0])
    two['room']='206';put(db,[one,two])
    with db.read() as c:
        values=choices(c,42,'2026-11-26')
        assert len(values)==2 and {v['room'] for v in values}=={'205','206'}
    two['room']='205';two['subgroup']='TEST subgroup';put(db,[one,two])
    with db.read() as c:assert len(choices(c,42,'2026-11-26'))==2


def test_chosen_future_day_pair_and_accessible_mode_survive_reopening_database(db):
    setup(db,[lesson('TEST-future','2026-12-01')])
    with db.tx() as c:
        navigate(c,42,'navigation',{'accessible':True})
        respond(c,42,'К моей паре',now=NOW)
        click(c,'Вт · 01.12.2026');pick_first(c)
    reopened=Database(db.path)
    with reopened.tx() as c:
        assert state(c,42)[1]['target_day']=='2026-12-01'
        assert state(c,42)[1]['accessible'] is True
    reply=scan_event(reopened,6)
    assert 'TEST-future' in reply and 'Режим: Без лестниц' in reply
    with reopened.tx() as c:
        click(c,'Назад')
        assert state(c,42)[0]=='lesson_destinations'
        assert state(c,42)[1]['date']=='2026-12-01'
        assert state(c,42)[1]['accessible'] is True


def test_old_calendar_buttons_cannot_select_invalid_dates_or_bypass_revocation(db):
    setup(db,[lesson('TEST-private')])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW);click(c,'Выбрать дату')
        for value in ('not-a-date','9999-12-31','2026-02-30'):
            answer=respond(c,42,'__ui:'+json.dumps({'cmd':'date','value':value}),now=NOW)
            assert 'недоступен' in answer and state(c,42)[0]=='lesson_calendar'
        revoke(c,42)
        answer=respond(c,42,'__ui:'+json.dumps({'cmd':'date','value':'2026-11-26'}),now=NOW)
        assert 'TEST-private' not in answer


def test_schedule_to_lesson_uses_displayed_day_and_rechecks_room_after_scan(db):
    rows = [lesson('TEST-today'),lesson('TEST-future','2026-11-27',room='206')]
    setup(db,rows)
    with db.tx() as c:
        assert 'TEST-today' in click(c,'Расписание')
        action = next(b['action'] for row in keyboard_for(c,42,now=NOW)['buttons'] for b in row
                      if b['action']['label'] == 'Как пройти к паре')
        assert 'TEST-future' in click(c,'Завтра')
        assert 'другой день' in respond(c,42,payload_text(c,action['payload'],action['label']),now=NOW)
        choices_text = click(c,'Как пройти к паре')
        assert 'TEST-future' in choices_text and 'TEST-today' not in choices_text
        pick_first(c)
        assert state(c,42)[1]['target_day'] == '2026-11-27'
    rows[1]['room'] = '207'
    put(db,rows)
    route = scan_event(db,209)
    assert 'Как пройти' in route and 'Кабинет: 207' in route and 'Кабинет: 206' not in route
    assert '27 ноября 2026' in route and route.count('Номера кабинетов условные')==1
    with db.tx() as c:
        click(c,'Назад')
        reply = click(c,'Назад')
        assert 'TEST-future' in reply and state(c,42)[1]['date'] == '2026-11-27'


def test_verified_home_opens_the_selected_day_and_its_route_in_one_flow(db):
    setup(db, [lesson('TEST-today'), lesson('TEST-next','2026-11-27',room='206')])
    with db.tx() as c:
        def home_labels():
            return [[button['action']['label'] for button in row]
                    for row in keyboard_for(c,42,now=NOW)['buttons']]
        assert home_labels()[0] == ['Сегодня','Завтра']
        assert 'TEST-today' in click(c,'Сегодня')
        click(c,'Назад')
        assert state(c,42)[0]=='home'
        text=click(c,'Завтра')
        assert 'TEST-next' in text and 'TEST-today' not in text
        assert 'Кабинет: 206' in click(c,'Как пройти к паре')
        click(c,'Главное меню')
        revoke(c,42)
        assert not {'Сегодня','Завтра'}.intersection(label for row in home_labels() for label in row)
        assert 'TEST-next' not in respond(c,42,'Завтра',now=NOW)


def test_empty_day_suggests_only_the_next_day_in_this_group(db):
    setup(db,[lesson('TEST-other','2026-11-27',group='TEST-OTHER'),lesson('TEST-next','2026-11-30')])
    with db.tx() as c:
        reply=click(c,'Сегодня')
        assert '26 ноября' in reply and 'TEST-101' in reply and '30 ноября' in reply
        assert '27 ноября' not in reply and 'Выбрать дату' in reply
    put(db,[lesson('TEST-next','2026-11-27')])
    with db.tx() as c:
        assert 'Нажмите «Завтра»' in click(c,'Сегодня')
        assert 'TEST-next' in click(c,'Завтра')


def test_lesson_calendar_starts_near_today_without_losing_earlier_pages(db):
    setup(db,[lesson(f'TEST-{n}',day=f'2026-11-{n:02d}') for n in range(10,30)])
    with db.tx() as c:
        respond(c,42,'К моей паре',now=NOW)
        assert state(c,42)[1]['page']==2
        assert 'TEST-26' in click(c,'Чт · 26.11.2026')
        click(c,'Другой день')
        click(c,'← Страница')
        assert 'TEST-16' in click(c,'Пн · 16.11.2026')
        click(c,'Другой день')
        assert state(c,42)[1]['page']==1


def test_continuous_pair_shows_one_interval_and_counts_down_to_its_end(db):
    rows=[lesson('TEST-half-a',number=1,subject='Математика',pair_number='1',part_number='1',room_description='Аудитория'),
          lesson('TEST-half-b',number=2,subject='Математика',pair_number='1',part_number='2',room_description='Аудитория')]
    rows[1].update(start='08:45',end='09:30')
    setup(db,rows)
    with db.tx() as c:
        day=click(c,'Сегодня')
        assert '08:00–09:30' in day and '08:45' not in day and 'Аудитория: Аудитория' not in day
        route=click(c,'Как пройти к паре')
        assert '08:00–09:30' in route and 'Части:' not in route
        for hour,minute,remaining in [(8,0,'1 ч 30 мин'),(8,45,'45 мин'),(9,29,'1 мин')]:
            text=respond(c,42,'Какая сейчас пара?',now=NOW.replace(hour=hour,minute=minute))
            assert 'до конца занятия '+remaining in text and '08:00–09:30' in text
    rows[1]['room']='206'
    put(db,rows)
    with db.tx() as c:
        text=respond(c,42,'Какая сейчас пара?',now=NOW.replace(hour=8,minute=0))
        assert 'до конца занятия 45 мин' in text and '206' not in text


def test_current_time_explains_breaks_day_end_and_missing_data(db):
    setup(db,[lesson('TEST-early'),lesson('TEST-next',number=2,room='210')])
    with db.tx() as c:
        def at(hour,minute):
            return respond(c,42,'Какая сейчас пара?',now=NOW.replace(hour=hour,minute=minute))
        assert 'ещё не начались' in at(7,30) and 'TEST-early' in at(7,30)
        assert 'Сейчас по расписанию' in at(8,0)
        assert 'через 1 ч 30 мин' in at(6,30)
        assert 'до конца занятия 12 мин' in at(8,33)
        gap = at(8,45)
        assert 'через 15 мин' in gap
        assert 'перерыв' in gap and '09:00' in gap and 'TEST-next' in gap and '210' in gap
        assert 'закончились' in at(9,45)
        assert 'загруженных занятий нет' in respond(c,42,'Какая сейчас пара?',now=NOW.replace(day=27))

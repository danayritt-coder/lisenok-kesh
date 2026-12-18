import json
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app.access import grant,issue,redeem,can_view
from app.profile import format_profile,save_profile
from app.navigation import scan,qr_link,configured_base_url
from app.navigation import resolve_room,destination_rooms
from app.navigation_demo import seed
from app.navigation_web import page
from app.navigation_server import create_navigation_app
from app.config import Settings
from app.bot import respond,keyboard_for,payload_text
from app.events import process_event
from app.domain import ValidationError
from app.service import preview,publish

SECRET='TEST-profile-secret-'*3
NOW=datetime(2026,11,25,9,tzinfo=ZoneInfo('Europe/Moscow'))


def test_profile_card_is_structured_and_never_invents_student_data(db):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        grant(c,42,'ТЕСТ-101','student',now=NOW.timestamp())
        empty=format_profile(c,42)
        assert 'ФИО: Не заполнено' in empty and '\n\nОБУЧЕНИЕ\n' in empty
        save_profile(c,42,{'full_name':'ТЕСТ Ученик','student_number':'TEST-001','course':'2','specialty':'ТЕСТ Специальность','curator':'ТЕСТ Куратор'})
        card=respond(c,42,'Личный кабинет',now=NOW)
        for line in ('ФИО: ТЕСТ Ученик','Студенческий номер: TEST-001','Группа: ТЕСТ-101','Курс: 2','Специальность: ТЕСТ Специальность','Куратор: ТЕСТ Куратор','Статус: подтверждён'):
            assert line in card
        assert 'True' not in card and 'student' not in card and '\n\nУВЕДОМЛЕНИЯ\n' in card


def test_profile_follows_invitation_and_is_not_recorded_in_audit(db):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        c.execute('INSERT INTO users(id,role) VALUES(42,\'student\')')
        invitation=issue(c,'ТЕСТ-101',secret=SECRET,profile={'full_name':'ТЕСТ ЛичноеИмя','student_number':'TEST-123'},now=1000)[0]
        assert redeem(c,42,invitation['code'],SECRET,1001)[0]
        assert 'ТЕСТ ЛичноеИмя' in format_profile(c,42)
        assert 'ТЕСТ ЛичноеИмя' not in ' '.join(r[0] for r in c.execute('SELECT detail FROM audit_logs'))
        with pytest.raises(ValidationError):
            issue(c,'ТЕСТ-101',count=2,secret=SECRET,profile={'full_name':'ТЕСТ'})
        with pytest.raises(ValidationError):
            save_profile(c,42,{'role':'admin'})


def test_qr_page_builds_route_without_vk_event_and_hides_student_records(db):
    with db.tx() as c:
        seed(c)
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        grant(c,42,'ТЕСТ-101','student')
        save_profile(c,42,{'full_name':'ТЕСТ ПриватноеИмя'})
        normal=page(c,'demo-entry',room='ДЕМО-205')
        assert 'Поднимитесь по лестнице' in normal and 'Схема пути' in normal
        assert 'ТЕСТ ПриватноеИмя' not in normal and 'ТЕСТ-101' not in normal
        accessible=page(c,'demo-entry',room='ДЕМО-205',accessible=True)
        assert 'Поднимитесь на лифте' in accessible
        teacher=page(c,'demo-entry',teacher='ДЕМО Преподаватель')
        assert '<section id="route">' in teacher
        c.execute("UPDATE qr_codes SET active=0 WHERE code='demo-entry'")
        with pytest.raises(ValidationError):
            page(c,'demo-entry',room='ДЕМО-205')


def test_qr_page_escapes_labels_and_rejects_unknown_destination(db):
    with db.tx() as c:
        seed(c)
        c.execute("UPDATE navigation_nodes SET label='<script>TEST</script>' WHERE id='demo-entry'")
        rendered=page(c,'demo-entry',room='<script>BAD</script>')
        assert '&lt;script&gt;TEST' in rendered and '<script>' not in rendered
        assert 'Такой кабинет не настроен' in rendered


def test_qr_url_targets_navigator_and_does_not_contain_secrets():
    assert qr_link(0,'demo-entry','http://192.168.1.2:8001')=='http://192.168.1.2:8001/n/demo-entry'
    with pytest.raises(ValidationError):
        qr_link(0,'demo-entry','javascript:alert(1)')
    with pytest.raises(ValidationError):
        qr_link(0,'demo-entry','https://user:password@example.invalid')


def test_web_qr_print_pack_includes_route_links_and_start_instructions(db):
    import io,zipfile
    from app.navigation import qr_pack
    with db.tx() as c:
        seed(c)
        content=qr_pack(c,0,True,base_url='http://192.168.1.2:8001')
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        instructions = z.read('READ-ME.txt').decode()
        assert 'START-VK.cmd' in instructions and 'START-ALL.cmd' not in instructions
        assert '/n/demo-entry' in z.read('PRINT.html').decode()


def test_public_navigator_has_no_admin_or_student_endpoints(tmp_path):
    settings=Settings(db_path=str(tmp_path/'TEST-public.db'),vk_group_id=12345)
    app=create_navigation_app(settings)
    paths={r.path for r in app.routes}
    assert paths=={'/health','/n/{code}'}
    endpoint=next(r.endpoint for r in app.routes if r.path=='/n/{code}')
    assert endpoint('missing').status_code==404


def test_public_route_endpoint_renders_result_with_no_network(db):
    with db.tx() as c:
        seed(c)
    app=create_navigation_app(Settings(db_path=db.path,vk_group_id=12345))
    endpoint=next(r.endpoint for r in app.routes if r.path=='/n/{code}')
    result=endpoint('demo-entry',room='ДЕМО-205',teacher='',accessible=True)
    assert result.status_code==200
    assert 'лифте' in result.body.decode('utf-8')
    assert 'form-action' in result.headers['content-security-policy']


def test_web_qr_generation_does_not_require_vk_group_id(db):
    from app.api import create_app
    with db.tx() as c:
        seed(c)
    app=create_app(Settings(db_path=db.path,admin_token=SECRET,vk_group_id=0,navigation_base_url='http://192.168.1.2:8001',navigation_qr_mode='web'))
    endpoint=next(r.endpoint for r in app.routes if r.path=='/api/qr/{code}')
    assert endpoint('demo-entry').body.startswith(b'\x89PNG')


def test_number_205_resolves_aliases_to_one_room_and_route_is_visible_first(db):
    with db.tx() as c:
        seed(c)
        c.execute("INSERT INTO classrooms(name,node_id) VALUES('ТЕСТ-205','demo-room-205')")
        assert resolve_room(c,'205')['node_id']=='demo-room-205'
        assert resolve_room(c,'каб. 205')['node_id']=='demo-room-205'
        assert len([r for r in destination_rooms(c) if r['node_id']=='demo-room-205'])==1
        result=page(c,'demo-entry',room='205')
        assert 'Поднимитесь по лестнице' in result
        assert result.index('<section id="route">')<result.index('<h2>До кабинета</h2>')
        assert 'Кабинет 205 · этаж 2' in result


def test_room_number_never_guesses_between_buildings(db):
    from app.navigation import save_point
    with db.tx() as c:
        seed(c)
        save_point(c,{'id':'TEST-other-building','label':'ТЕСТ Второй корпус','classroom':'205 корпус Б','floor':'2','is_test':True})
        with pytest.raises(ValidationError,match='нескольких'):
            resolve_room(c,'205')
        assert resolve_room(c,'205 корпус Б')['node_id']=='TEST-other-building'


def test_reference_does_not_override_destination_button(db):
    with db.tx() as c:
        seed(c)
        respond(c,42,'Гость')
    settings=Settings(vk_group_id=12345,admin_token=SECRET)
    def event(key,text,payload=None,ref=None):
        message={'from_id':42,'peer_id':42,'text':text}
        if payload:message['payload']=payload
        if ref:message['ref']=ref
        process_event(db,settings,{'group_id':12345,'type':'message_new','event_id':key,'object':{'message':message}})
    event('TEST-scan','Начать',ref='qr_demo-entry')
    with db.tx() as c:
        action=next(b['action'] for row in keyboard_for(c,42)['buttons'] for b in row if b['action']['label']=='Кабинет 205 · этаж 2')
    event('TEST-target',action['label'],action['payload'],ref='qr_demo-entry')
    with db.read() as c:
        answer=c.execute('SELECT message FROM notifications ORDER BY id DESC LIMIT 1').fetchone()[0]
        assert 'Как пройти' in answer and 'лестнице' in answer


def test_manual_point_recovers_a_pending_destination_without_granting_schedule(db):
    with db.tx() as c:
        seed(c);respond(c,42,'Гость')
        respond(c,42,'Навигация');respond(c,42,'Выбрать кабинет')
        def click(label):
            action=next(b['action'] for row in keyboard_for(c,42)['buttons'] for b in row if b['action']['label']==label)
            return respond(c,42,payload_text(c,action.get('payload'),action['label']))
        assert 'Отсканируйте' in click('Кабинет 205 · этаж 2')
        click('Указать точку')
        source=next(b['action']['label'] for row in keyboard_for(c,42)['buttons'] for b in row if b['action']['label'].startswith('ДЕМО: вход'))
        result=click(source)
        assert 'выбрана вручную' in result and 'Как пройти' in result
        assert c.execute('SELECT last_location_method FROM users WHERE id=42').fetchone()[0]=='manual'
        assert not can_view(c,42)


def test_route_to_own_lesson_uses_assigned_group_and_demo_classroom(db,full):
    publish(db,preview(db,full,'TEST.json')['id'])
    with db.tx() as c:
        seed(c);grant(c,42,'ТЕСТ-101','student')
        respond(c,42,'Начать',now=NOW);scan(c,42,'demo-entry')
        respond(c,42,'К моей паре',now=NOW)
        respond(c,42,'Сегодня',now=NOW)
        k=keyboard_for(c,42,now=NOW)
        action=k['buttons'][0][0]['action']
        reply=respond(c,42,payload_text(c,action.get('payload'),action['label']),now=NOW)
        assert 'ТЕСТ-205' in reply and 'Как пройти' in reply
        assert 'ДЕМОНСТРАЦИЯ' in reply

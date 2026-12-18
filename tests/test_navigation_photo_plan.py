import io
import zipfile
import pytest
from app.navigation_photo_plan import build, seed, PREFIX, NOTICE
from app.navigation_demo import seed as seed_legacy
from app.navigation import route, resolve_room, destination_rooms, scan, location, qr_pack, format_route, save_point
from app.domain import ValidationError
from app.events import process_event
from app.config import Settings


def test_three_floors_have_only_marked_teaching_rooms_and_no_invented_lift(db):
    data=build()
    assert all(p['is_test'] for p in data['points'])
    assert not any(p['kind']=='elevator' for p in data['points'])
    assert {p['classroom'] for p in data['points'] if p.get('classroom','').isdigit()} == {str(f*100+i) for f in (1,2,3) for i in range(1,17 if f==1 else 11)}
    assert all(0<=xy['x']<=1 and 0<=xy['y']<=1 for xy in data['layout'].values())
    with db.tx() as c:
        seed(c)
        for floor in (1,2,3):
            result=route(c,PREFIX+'entry',resolve_room(c,str(floor*100+5))['node_id'])
            assert result['is_test'] and result['notice']==NOTICE
            assert 'Номера кабинетов условные' in format_route(result)
        assert resolve_room(c,'Каб. 205')['node_id']==PREFIX+'room-205'


def test_no_stairs_mode_never_invents_vertical_access(db):
    with db.tx() as c:
        seed(c)
        assert route(c,PREFIX+'entry',PREFIX+'room-105',True)['steps']
        with pytest.raises(ValidationError):route(c,PREFIX+'entry',PREFIX+'room-205',True)
        with pytest.raises(ValidationError):route(c,PREFIX+'entry',PREFIX+'gym',True)


def test_teaching_points_cannot_silently_lose_the_test_label(db):
    with db.tx() as c:
        seed(c)
        with pytest.raises(ValidationError):
            save_point(c,{'id':PREFIX+'room-205','label':'TEST unnamed','floor':'2','kind':'classroom','is_test':False})
        assert c.execute('SELECT is_test FROM navigation_nodes WHERE id=?',(PREFIX+'room-205',)).fetchone()[0]==1


def test_upper_halls_connect_to_teaching_block_only_via_first_floor(db):
    with db.tx() as c:
        seed(c)
        path=route(c,PREFIX+'room-205',PREFIX+'gym')['path']
        assert PREFIX+'f1-connector' in path and PREFIX+'f1-hall-stairs' in path
        assert not any('второй свет' in p['label'].lower() for p in build()['points'])


def test_switching_presets_preserves_old_data_but_isolates_aliases_and_qr(db):
    with db.tx() as c:
        seed_legacy(c);c.execute('INSERT INTO users(id) VALUES(42)')
        scan(c,42,'demo-entry',100)
        seed(c)
        assert resolve_room(c,'205')['node_id']==PREFIX+'room-205'
        assert len(destination_rooms(c))==39
        with pytest.raises(ValidationError):location(c,42,101)
        with pytest.raises(ValidationError):scan(c,42,'demo-entry',102)
        assert c.execute("SELECT 1 FROM navigation_nodes WHERE id='demo-entry'").fetchone()
        with zipfile.ZipFile(io.BytesIO(qr_pack(c,12345,True,mini_app_id=98765))) as z:
            text=z.read('PRINT.html').decode()
            assert '#point=photo-v1-entry' in text and '#point=demo-entry' not in text
            assert 'Номера кабинетов условные' in text
        seed_legacy(c)
        assert resolve_room(c,'205')['node_id']=='demo-room-205'
        scan(c,42,'demo-entry',103)


def test_west_classrooms_canteen_and_gym_take_different_paths_at_landing(db):
    from app.miniapp import open_button
    settings=Settings(vk_group_id=12345,vk_mini_app_id=98765)
    with db.tx() as c:
        seed(c)
        assert resolve_room(c,'Столовая')['floor']=='1'
        assert resolve_room(c,'Спортзал')['floor']=='2'
        for name in ['Столовая',*(str(n) for n in range(111,117))]:
            target=resolve_room(c,name)['node_id']
            result=route(c,PREFIX+'entry',target,True)
            assert PREFIX+'f1-hall-stairs' in result['path']
            assert all(p['floor']=='1' for p in result['points'])
            assert name in result['to']
            assert open_button(c,settings,room=name)['action']['hash'].endswith('&to='+target)
            assert 'актовый зал' not in format_route(route(c,target,PREFIX+'entry')).lower()
            if name=='Столовая':
                assert 'справа' in result['steps'][-1]
                assert 'Столовая' in result['steps'][-1]
            else:
                assert 'налево' in result['steps'][-2]
                assert ('справа' if int(name)%2 else 'слева') in result['steps'][-1]
        gym=route(c,PREFIX+'entry',PREFIX+'gym')
        assert gym['path'][-3:]==[PREFIX+'f1-hall-stairs',PREFIX+'f2-hall-stairs',PREFIX+'gym']
        assert any('лестнице В на 2-й этаж' in s for s in gym['steps'])
        assert PREFIX+'canteen' not in gym['path']


def test_real_room_mapping_is_not_overwritten_and_transaction_rolls_back(db):
    with db.tx() as c:
        save_point(c,{'id':'REAL-known','label':'TEST fixed real placeholder','floor':'2','kind':'classroom','classroom':'205','is_test':False})
    with pytest.raises(ValidationError):
        with db.tx() as c:seed(c)
    with db.read() as c:
        assert c.execute("SELECT node_id FROM classrooms WHERE name='205'").fetchone()[0]=='REAL-known'
        assert not c.execute("SELECT 1 FROM navigation_nodes WHERE id LIKE 'photo-v1-%'").fetchone()


def test_native_miniapp_event_saves_new_plan_origin_and_pending_destination(db):
    import json
    from app.bot import respond
    settings=Settings(vk_group_id=12345,vk_mini_app_id=98765)
    with db.tx() as c:
        seed(c);c.execute('INSERT INTO users(id) VALUES(42)')
        respond(c,42,'Гость')
    body={'type':'app_payload','group_id':12345,'event_id':'TEST-PHOTO-EVENT','object':{
        'user_id':42,'app_id':98765,'payload':json.dumps({'v':1,'action':'nav_scan','code_data':'LISENOK:NAV:1:photo-v1-entry','request_id':'TEST-photo-request-00001'})}}
    process_event(db,settings,body)
    with db.read() as c:
        assert c.execute('SELECT last_node FROM users WHERE id=42').fetchone()[0]==PREFIX+'entry'
        message=c.execute("SELECT message FROM notifications WHERE dedupe_key LIKE 'miniapp:%'").fetchone()[0]
        assert 'Номера кабинетов условные' in message and 'Начальная точка сохранена' in message

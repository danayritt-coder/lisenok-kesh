import io
import json
import zipfile
import pytest
from app.navigation import route,scan,location,format_route,save_point,save_passage,qr_pack
from app.navigation_demo import seed
from app.domain import ValidationError
from app.bot import respond,keyboard_for,payload_text


def test_demo_shortest_accessible_and_reverse_routes(db):
    with db.tx() as c:
        result=seed(c)
        assert result['test_data'] and result['points']==9
        short=route(c,'demo-entry','demo-room-205')
        accessible=route(c,'demo-entry','demo-room-205',True)
        assert short['cost']<accessible['cost']
        assert 'demo-stairs-2' in short['path']
        assert 'demo-lift-2' in accessible['path'] and 'demo-stairs-2' not in accessible['path']
        assert 'ДЕМОНСТРАЦИЯ' in format_route(short)
        assert 'Спуститесь' in format_route(route(c,'demo-room-205','demo-entry'))


def test_closed_passage_reroutes_or_reports_no_path(db):
    with db.tx() as c:
        seed(c)
        c.execute("UPDATE navigation_edges SET closed=1 WHERE source='demo-stairs-1' AND target='demo-stairs-2'")
        assert 'demo-lift-2' in route(c,'demo-entry','demo-room-205')['path']
        c.execute("UPDATE navigation_edges SET closed=1 WHERE source='demo-lift-1' AND target='demo-lift-2'")
        with pytest.raises(ValidationError):
            route(c,'demo-entry','demo-room-205')
        assert not route(c,'demo-entry','demo-entry')['steps']


def test_scan_expiry_disabled_qr_and_changed_mapping(db):
    with db.tx() as c:
        seed(c);c.execute('INSERT INTO users(id) VALUES(42)')
        scan(c,42,'demo-entry',1000)
        assert location(c,42,1001)=='demo-entry'
        with pytest.raises(ValidationError):
            location(c,42,8200)
        c.execute("UPDATE qr_codes SET active=0 WHERE code='demo-entry'")
        with pytest.raises(ValidationError):
            location(c,42,1001)
        with pytest.raises(ValidationError):
            scan(c,42,'demo-entry',1002)
        c.execute("UPDATE qr_codes SET active=1,node_id='demo-hall-1' WHERE code='demo-entry'")
        with pytest.raises(ValidationError):
            location(c,42,1003)
        scan(c,42,'demo-entry',1004)
        assert location(c,42,1005)=='demo-hall-1'


def test_multiple_scans_replace_position_and_survive_restart(db):
    with db.tx() as c:
        seed(c);c.execute('INSERT INTO users(id) VALUES(42)')
        scan(c,42,'demo-entry',1000);scan(c,42,'demo-room-205',1001)
    db.migrate()
    with db.read() as c:
        assert location(c,42,1002)=='demo-room-205'


def test_print_pack_contains_valid_png_and_escaped_labels(db):
    with db.tx() as c:
        seed(c)
        c.execute("UPDATE navigation_nodes SET label='<script>TEST</script>' WHERE id='demo-entry'")
        data=qr_pack(c,12345,True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            assert z.testzip() is None
            page=z.read('PRINT.html').decode()
            assert 'ДЕМОНСТРАЦИЯ' in page and '&lt;script&gt;' in page and '<script>TEST' not in page
            images=[n for n in z.namelist() if n.endswith('.png')]
            assert len(images)==9 and all(z.read(n).startswith(b'\x89PNG') for n in images)
        with pytest.raises(ValidationError):
            qr_pack(c,0)


def test_point_and_bidirectional_passage_validation(db):
    with db.tx() as c:
        a=save_point(c,{'label':'ТЕСТ Вход','floor':'1','is_test':True})
        b=save_point(c,{'label':'ТЕСТ Кабинет','classroom':'ТЕСТ-999','floor':'2','is_test':True})
        assert a['id']!=b['id']
        with pytest.raises(ValidationError):
            save_point(c,{'id':b['id'],'label':'ТЕСТ','qr_code':a['qr_code']})
        with pytest.raises(ValidationError):
            save_passage(c,{'source':a['id'],'target':b['id'],'instruction':'ТЕСТ Вперёд'})
        assert save_passage(c,{'source':a['id'],'target':b['id'],'instruction':'ТЕСТ Вперёд','reverse_instruction':'ТЕСТ Назад'})['saved']==2
        for cost in (-1,float('nan'),float('inf'),True):
            with pytest.raises(ValidationError):
                save_passage(c,{'source':a['id'],'target':b['id'],'cost':cost,'instruction':'ТЕСТ','bidirectional':False})


def test_demo_idempotent_preserves_other_points(db):
    with db.tx() as c:
        save_point(c,{'id':'real-point','label':'Предоставленная оператором точка'})
        seed(c);seed(c)
        assert c.execute('SELECT COUNT(*) FROM navigation_nodes').fetchone()[0]==10
        assert c.execute('SELECT COUNT(*) FROM navigation_edges').fetchone()[0]==18
        assert not c.execute("SELECT is_test FROM navigation_nodes WHERE id='real-point'").fetchone()[0]


def test_demo_scan_to_route_with_only_buttons(db):
    with db.tx() as c:
        seed(c)
        respond(c,42,'Гость')
        answer=respond(c,42,'qr demo-entry')
        assert 'ДЕМОНСТРАЦИЯ' in answer and 'сохранена' in answer
        k=keyboard_for(c,42)
        action=next(b['action'] for row in k['buttons'] for b in row if b['action']['label']=='Кабинет 205 · этаж 2')
        text=payload_text(c,action['payload'],action['label'])
        assert 'лестнице' in respond(c,42,text)
        respond(c,42,'Главное меню');respond(c,42,'Навигация');respond(c,42,'Без лестниц')
        assert 'лифте' in respond(c,42,text)


def test_qr_during_activation_is_public_navigation_not_code_guess(db):
    from app.access import can_view
    with db.tx() as c:
        seed(c)
        respond(c,42,'Студент');respond(c,42,'Ввести код')
        assert 'сохранена' in respond(c,42,'qr demo-entry')
        assert not can_view(c,42)
        assert not c.execute('SELECT 1 FROM activation_attempts WHERE user_id=42').fetchone()
        labels=[b['action']['label'] for row in keyboard_for(c,42)['buttons'] for b in row]
        assert 'Кабинет 205 · этаж 2' in labels
        assert 'код' in respond(c,42,'Расписание на завтра')


def test_navigation_api_auth_pack_and_qr_disable(client):
    assert client.post('/api/navigation/demo',json={},headers={'Authorization':'bad'}).status_code==401
    assert client.post('/api/navigation/demo',json={}).json()['test_data']
    assert len(client.get('/api/navigation').json()['navigation_nodes'])==9
    assert client.get('/navigation.js').status_code==200
    assert client.get('/api/navigation/qr-pack?demo_only=true').content.startswith(b'PK')
    assert client.post('/api/navigation/qr/demo-entry',json={'active':False}).status_code==200
    assert client.get('/api/qr/demo-entry').status_code==422
    assert client.post('/api/navigation/points',json={'label':'ТЕСТ Новый вход','floor':'1','is_test':True}).status_code==200

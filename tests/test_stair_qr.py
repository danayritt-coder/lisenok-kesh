import json
import zipfile
import pytest
from app.stair_qr import export,archive
from app.navigation_photo_plan import seed,PREFIX
from app.navigation import route
from app.photo_directions import pose
from app.bot import respond,keyboard_for,payload_text
from app.flow import navigate,state
from app.events import process_event
from app.config import Settings


def test_each_stair_door_and_floor_has_its_own_code_and_print_file(tmp_path):
    data=export(tmp_path,12345,98765)
    assert len(data['doorways'])==10
    assert len({d['url'] for d in data['doorways']})==10
    assert [(d['filename'],d['code']) for d in data['doorways'][:4]]==[
        ('1-entrance.png',PREFIX+'entry'),('1-canteen.png',PREFIX+'canteen'),
        ('1-V.png',PREFIX+'f1-hall-stairs'),('2-V.png',PREFIX+'f2-hall-stairs')]
    assert {(d['floor'],d['stair']) for d in data['doorways'] if d['stair']}==(
        {(f,s) for f in (1,2,3) for s in ('А','Б')} | {(1,'В'),(2,'В')})
    page=(tmp_path/'PRINT.html').read_text(encoding='utf-8')
    assert page.count('<article class="card">')==10
    for door in data['doorways']:
        assert door['side']==('inside' if door['code']==PREFIX+'entry' else 'corridor')
        assert door['start_pose']==pose(door['code'])[1]
        assert door['start_pose'] in page
        assert f"{door['floor']} ЭТАЖ · {door['title'].upper()}" in page
        assert page.count(f'src="{door["filename"]}"')==1
        assert door['url']==f"https://vk.com/app98765_-12345#point={door['code']}"
        assert (tmp_path/door['filename']).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    assert json.loads((tmp_path/'PLACEMENT.json').read_text(encoding='utf-8'))==data
    archive(tmp_path,tmp_path/'bundle.zip')
    with zipfile.ZipFile(tmp_path/'bundle.zip') as z:
        assert len(z.namelist())==13 and 'bundle.zip' not in z.namelist()
        for door in data['doorways']:
            assert z.read(door['filename'])==(tmp_path/door['filename']).read_bytes()


@pytest.mark.parametrize('group,app',[(0,98765),(12345,0)])
def test_no_placeholder_app_or_community_is_encoded(tmp_path,group,app):
    with pytest.raises(ValueError):export(tmp_path,group,app)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('scan_format',['printed_url','embedded_code'])
def test_repeated_native_scans_route_from_each_door_and_keep_chosen_classroom(db,tmp_path,scan_format):
    settings=Settings(vk_group_id=12345,vk_mini_app_id=98765)
    with db.tx() as c:
        seed(c);c.execute('INSERT INTO users(id) VALUES(42)');respond(c,42,'Гость')
        # Follow the same pagination as the student, even as the inventory grows.
        navigate(c,42,'rooms')
        for _ in range(7):
            actions={b['action']['label']:b['action'] for row in keyboard_for(c,42,settings=settings)['buttons'] for b in row}
            if 'Кабинет 205 · этаж 2' in actions:
                action=actions['Кабинет 205 · этаж 2']
                break
            page=actions['Страница →']
            respond(c,42,payload_text(c,page['payload'],page['label']))
        else:
            pytest.fail('Кабинет 205 отсутствует в списке')
        respond(c,42,payload_text(c,action['payload'],action['label']))
    paths={}
    for i,door in enumerate(export(tmp_path,12345,98765)['doorways']):
        raw=door['url'] if scan_format=='printed_url' else f'LISENOK:NAV:1:{door["code"]}'
        body={'type':'app_payload','group_id':12345,'event_id':f'TEST-STAIR-{i}','object':{
            'user_id':42,'app_id':98765,'payload':json.dumps({'v':1,'action':'nav_scan',
            'code_data':raw,'request_id':f'TEST-stair-request-{i:08d}'})}}
        assert process_event(db,settings,body)=='ok'
        with db.read() as c:
            user=c.execute('SELECT last_node,last_qr_code FROM users WHERE id=42').fetchone()
            assert user['last_node']==door['code'] and user['last_qr_code']==door['code']
            saved=c.execute('SELECT context FROM ui_views WHERE user_id=42').fetchone()[0]
            assert json.loads(saved)['room']=='205'
            answer=c.execute('SELECT message FROM notifications ORDER BY id DESC LIMIT 1').fetchone()[0]
            path=route(c,door['code'],PREFIX+'room-205')
            assert path['from'] in answer and path['to'] in answer
            assert path['path'][0]==door['code'] and PREFIX+'entry' not in path['path'][1:]
            assert door['start_pose'] in answer
            if door['floor']==2 and door['stair'] in ('А','Б'):
                assert all(p['floor']=='2' for p in path['points'])
            paths[door['filename']]=path['path']
    assert paths['2-A.png']!=paths['2-B.png']
    assert paths['1-canteen.png'][1:]==paths['1-V.png']
    assert paths['2-V.png'][1:]==paths['1-V.png']
    assert PREFIX+'f1-connector' in paths['1-V.png']
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM notifications WHERE dedupe_key LIKE 'miniapp:%'").fetchone()[0]==10

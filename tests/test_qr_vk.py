"""Synthetic VK events: no live accounts, API requests or messages."""
import io
import json
import zipfile
from urllib.parse import urlparse,parse_qs
import pytest
from app.api import create_app
from app.bot import respond,keyboard_for
from app.config import Settings
from app.domain import ValidationError
from app.events import process_event
from app.navigation import configured_qr_base_url,configured_qr_mode,qr_link,qr_pack
from app.navigation_demo import seed
from app.access import can_view
from app.worker import deliver_one

SECRET='TEST-qr-settings-'*3


def event(db,key,text='Начать',ref='qr_demo-entry',payload=None,placement='message',kind='message_new'):
    message={'from_id':42,'peer_id':42,'text':text} if kind=='message_new' else {'user_id':42}
    body={'type':kind,'event_id':key,'group_id':12345,'object':{'message':message} if kind=='message_new' else message}
    container=message if placement=='message' else body['object'] if placement=='object' else body
    if ref is not None:
        container['ref']=ref
    if payload:
        message['payload']=payload
    return process_event(db,Settings(vk_group_id=12345,admin_token=SECRET),body)


def button(db,label):
    with db.tx() as c:
        return next(b['action'] for row in keyboard_for(c,42)['buttons'] for b in row if b['action']['label']==label)


def reply(db):
    with db.read() as c:
        row=c.execute('SELECT * FROM notifications ORDER BY id DESC LIMIT 1').fetchone()
        return dict(row)


@pytest.mark.parametrize('placement',['message','object','body'])
def test_qr_to_classroom_delivers_route_in_bot_without_web(db,placement):
    with db.tx() as c:
        seed(c)
    # The event carries the actual ref encoded by the QR link.
    ref=parse_qs(urlparse(qr_link(12345,'demo-entry')).query)['ref'][0]
    event(db,'TEST-scan',ref=ref,placement=placement)
    assert 'сохранена' in reply(db)['message']
    action=button(db,'Кабинет 205 · этаж 2')
    event(db,'TEST-room',action['label'],ref=ref,payload=action['payload'],placement=placement)
    answer=reply(db)
    assert 'Как пройти:' in answer['message'] and 'лестнице' in answer['message']
    assert 'Откуда: ДЕМО: вход' in answer['message'] and '205' in answer['message']
    assert 'ДЕМОНСТРАЦИЯ' in answer['message']
    with db.read() as c:
        assert not can_view(c,42)
    class FakeVK:
        def __init__(self):self.messages=[]
        def send(self,uid,text,random_id,keyboard):self.messages.append((uid,text,json.loads(keyboard)))
    vk=FakeVK()
    while deliver_one(db,vk):
        pass
    assert any('Как пройти:' in msg for _,msg,_ in vk.messages)
    # No website request or open_link button is needed for this delivery.
    assert all(b['action']['type']=='text' for _,_,k in vk.messages for row in k['buttons'] for b in row)


def test_new_qr_recalculates_selected_room_then_repeated_ref_preserves_choice(db):
    with db.tx() as c:seed(c)
    event(db,'TEST-start')
    action=button(db,'Кабинет 205 · этаж 2')
    event(db,'TEST-dest',action['label'],payload=action['payload'])
    event(db,'TEST-new-origin','Навигация',ref='qr_demo-hall-2')
    answer=reply(db)['message']
    assert 'Как пройти:' in answer and '205' in answer and 'лестнице' not in answer
    event(db,'TEST-change-room','Другой кабинет',ref='qr_demo-hall-2')
    action=button(db,'Кабинет 210 · этаж 2')
    event(db,'TEST-dest2',action['label'],ref='qr_demo-hall-2',payload=action['payload'])
    assert '210' in reply(db)['message'] and 'Как пройти:' in reply(db)['message']


def test_first_opt_in_ref_and_event_replay(db):
    with db.tx() as c:seed(c)
    event(db,'TEST-allow',kind='message_allow')
    first=reply(db)
    assert 'сохранена' in first['message']
    assert 'Кабинет 205' in first['keyboard']
    event(db,'TEST-allow',kind='message_allow')
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1


def test_disabled_new_qr_never_routes_from_previous_position(db):
    with db.tx() as c:seed(c)
    event(db,'TEST-first')
    action=button(db,'Кабинет 205 · этаж 2')
    with db.tx() as c:c.execute("UPDATE qr_codes SET active=0 WHERE code='demo-hall-2'")
    event(db,'TEST-bad-scan',action['label'],ref='qr_demo-hall-2',payload=action['payload'])
    assert 'отключён' in reply(db)['message'] and 'Как пройти:' not in reply(db)['message']


def test_vk_qr_is_default_even_with_old_lan_address_and_room_aliases(db,monkeypatch):
    with db.tx() as c:
        seed(c)
        c.execute("INSERT INTO app_settings VALUES('navigation_base_url','http://192.168.1.2:8001')")
        c.execute("INSERT INTO classrooms VALUES('ТЕСТ-205','demo-room-205')")
        assert configured_qr_mode(c,Settings())=='vk'
        assert configured_qr_base_url(c,Settings()) is None
        data=qr_pack(c,12345,True,configured_qr_base_url(c))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            page=z.read('PRINT.html').decode()
            assert 'https://vk.me/club12345?ref=qr_demo-entry' in page
            assert '192.168.' not in page and 'START-VK.cmd' in z.read('READ-ME.txt').decode()
        respond(c,42,'qr demo-entry')
        labels=[b['action']['label'] for row in keyboard_for(c,42)['buttons'] for b in row]
        assert len([s for s in labels if s.startswith('Кабинет 205')])==1
        assert 'К моей паре' in labels and 'К преподавателю' in labels
    app=create_app(Settings(db_path=db.path,admin_token=SECRET,vk_group_id=12345))
    endpoint=next(r.endpoint for r in app.routes if r.path=='/api/qr/{code}')
    import qrcode
    original=qrcode.make;links=[]
    def capture(link):links.append(link);return original(link)
    monkeypatch.setattr(qrcode,'make',capture)
    assert endpoint('demo-entry').body.startswith(b'\x89PNG')
    assert links==['https://vk.me/club12345?ref=qr_demo-entry']


def test_web_qr_requires_explicit_mode_and_valid_address(db):
    with db.tx() as c:
        c.execute("INSERT INTO app_settings VALUES('navigation_qr_mode','web')")
        with pytest.raises(ValidationError,match='адрес'):
            configured_qr_base_url(c,Settings(navigation_base_url=''))
        c.execute("INSERT INTO app_settings VALUES('navigation_base_url','https://example.invalid')")
        assert configured_qr_base_url(c,Settings())=='https://example.invalid'

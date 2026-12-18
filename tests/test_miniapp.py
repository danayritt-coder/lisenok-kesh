"""Synthetic, authenticated VK app_payload contract; no live VK calls."""
import io
import json
import zipfile
import pytest
from app.config import Settings
from app.events import process_event
from app.navigation_demo import seed
from app.navigation import qr_link,qr_pack,configured_qr_mode,configured_qr_base_url
from app.miniapp import checkpoint_text,open_button
from app.bot import respond,keyboard_for,payload_text
from app.access import can_view
from app.worker import deliver_one

SETTINGS=Settings(vk_group_id=12345,vk_mini_app_id=98765,admin_token='TEST-miniapp-secret-'*3)


def event(code='demo-entry',event_id='TEST-app-1',request_id='TEST-request-00000001'):
    return {'type':'app_payload','group_id':12345,'event_id':event_id,'object':{'user_id':42,'app_id':98765,
      'payload':json.dumps({'v':1,'action':'nav_scan','code_data':qr_link(12345,code,mini_app_id=98765),'request_id':request_id})}}


def click(c,label):
    action=next(b['action'] for row in keyboard_for(c,42)['buttons'] for b in row if b['action']['label']==label)
    return respond(c,42,payload_text(c,action.get('payload'),label))


def test_miniapp_scan_reaches_bot_without_message_new_ref_or_image(db):
    with db.tx() as c:seed(c)
    body=event()
    assert process_event(db,SETTINGS,body)=='ok'
    with db.tx() as c:
        assert c.execute('SELECT last_node,last_location_method FROM users WHERE id=42').fetchone()['last_location_method']=='miniapp'
        text=click(c,'Кабинет 205 · этаж 2')
        assert 'Как пройти:' in text and 'лестнице' in text and not can_view(c,42)
    process_event(db,SETTINGS,event('demo-hall-2','TEST-app-2','TEST-request-00000002'))
    with db.read() as c:
        message=c.execute('SELECT message FROM notifications ORDER BY id DESC LIMIT 1').fetchone()[0]
        assert 'Как пройти:' in message and '205' in message and 'лестнице' not in message


def test_destination_before_scan_is_retained_and_route_enters_delivery_queue(db):
    with db.tx() as c:
        seed(c);respond(c,42,'Гость');respond(c,42,'Навигация');click(c,'Выбрать кабинет')
        assert 'Отсканируйте' in click(c,'Кабинет 205 · этаж 2')
    process_event(db,SETTINGS,event())
    class FakeVK:
        def __init__(self):self.sent=[]
        def send(self,*args):self.sent.append(args)
    vk=FakeVK()
    while deliver_one(db,vk):pass
    assert len(vk.sent)==1 and vk.sent[0][0]==42 and 'Как пройти:' in vk.sent[0][1]


@pytest.mark.parametrize('field,value',[('app_id',999),('user_id','42'),('user_id',-1)])
def test_other_apps_or_claimed_identity_do_not_change_users(db,field,value):
    with db.tx() as c:seed(c)
    body=event();body['object'][field]=value
    process_event(db,SETTINGS,body)
    with db.read() as c:assert not c.execute('SELECT 1 FROM users').fetchone()


def test_other_community_rejected_and_no_unconfigured_app_bypass(db):
    body=event();body['group_id']=54321
    process_event(db,SETTINGS,body)
    process_event(db,Settings(vk_group_id=12345,admin_token=SETTINGS.admin_token),event())
    with db.read() as c:assert not c.execute('SELECT 1 FROM users').fetchone()


def test_event_and_client_request_retries_do_not_duplicate_reply(db):
    with db.tx() as c:seed(c)
    process_event(db,SETTINGS,event())
    process_event(db,SETTINGS,event())
    process_event(db,SETTINGS,event(event_id='TEST-replayed-new-event'))
    with db.read() as c:assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1


def test_unknown_qr_produces_explicit_failure_not_a_fake_route(db):
    process_event(db,SETTINGS,event(code='TEST-unknown'))
    with db.read() as c:
        message=c.execute('SELECT message FROM notifications').fetchone()[0]
        assert 'Не удалось определить' in message and 'Как пройти:' not in message


def test_native_scanner_button_and_miniapp_print_links(db):
    with db.tx() as c:
        seed(c)
        action=open_button(c,SETTINGS)['action']
        assert action=={'type':'open_app','label':'Сканировать QR','app_id':98765,'owner_id':-12345,'hash':'scan&return=chat'}
        c.execute("INSERT INTO app_settings VALUES('navigation_qr_mode','miniapp')")
        assert configured_qr_mode(c,SETTINGS)=='miniapp' and configured_qr_base_url(c,SETTINGS) is None
        data=qr_pack(c,12345,True,mini_app_id=98765)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            assert 'https://vk.com/app98765_-12345#point=demo-entry' in z.read('PRINT.html').decode()
    assert checkpoint_text(qr_link(12345,'demo-entry',mini_app_id=98765),12345,98765)=='demo-entry'
    assert checkpoint_text(qr_link(12345,'demo-entry'),12345,98765)=='demo-entry'
    with pytest.raises(ValueError):checkpoint_text(qr_link(12345,'demo-entry',mini_app_id=999),12345,98765)


def test_public_teacher_path_stays_public_and_re_resolves_after_next_scan(db):
    with db.tx() as c:
        seed(c);respond(c,42,'qr demo-entry');click(c,'К преподавателю')
        reply=click(c,'ДЕМО Преподаватель')
        assert 'Закреплённый кабинет' in reply and 'Как пройти:' in reply
        c.execute("UPDATE teachers SET classroom='ДЕМО-210' WHERE name='ДЕМО Преподаватель'")
        reply=respond(c,42,'qr demo-hall-2')
        assert '210' in reply and 'Как пройти:' in reply and not can_view(c,42)

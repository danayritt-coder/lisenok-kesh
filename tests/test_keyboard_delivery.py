import json
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app.bot import respond, keyboard_for, payload_text
from app.flow import navigate
from app.navigation_photo_plan import seed
from app.config import Settings
from app.service import enqueue
from app.worker import repair_keyboard_errors, deliver_one
from app.vk import VKTransport, DeliveryError, keyboard_fits_rows

SETTINGS=Settings(vk_group_id=12345,vk_mini_app_id=98765,vk_token='TEST_ONLY_TOKEN')


def prepare(c):
    seed(c)
    c.execute('INSERT INTO users(id) VALUES(42)')
    respond(c,42,'Гость')
    navigate(c,42,'rooms')


def test_all_photo_plan_room_pages_fit_vk_and_every_room_remains_selectable(db):
    with db.tx() as c:
        prepare(c);seen=[]
        for page in range(7):
            navigate(c,42,'rooms',{'page':page},push=False)
            keyboard=keyboard_for(c,42,settings=SETTINGS)
            assert len(keyboard['buttons'])<=10
            assert all(len(row)<=4 for row in keyboard['buttons'])
            for row in keyboard['buttons']:
                for button in row:
                    action=button['action'];payload=json.loads(action.get('payload','{}'))
                    if payload.get('cmd')=='pick':seen.append(payload['value'])
            labels=[b['action']['label'] for row in keyboard['buttons'] for b in row]
            assert 'Назад' in labels and 'Главное меню' in labels and 'Сканировать QR' in labels
            if not page:
                assert 'Столовая · этаж 1' in labels and 'Спортзал · этаж 2' in labels
        assert len(seen)==39 and len(set(seen))==39
        navigate(c,42,'rooms',{'page':1},push=False)
        first=keyboard_for(c,42)['buttons'][0][0]['action']
        answer=respond(c,42,payload_text(c,first['payload'],first['label']))
        assert 'Отсканируйте' in answer


def test_repair_reuses_unsent_reply_id_and_dedupe_key_without_touching_delivered(db):
    old={'one_time':False,'buttons':[[{'action':{'type':'text','label':'TEST'}}]]*12}
    with db.tx() as c:
        prepare(c)
        enqueue(c,42,'TEST-miniapp','TEST point received',keyboard=old)
        c.execute("UPDATE notifications SET last_error='911',status='dead',attempts=10 WHERE dedupe_key='TEST-miniapp:0'")
        enqueue(c,42,'TEST-already-sent','TEST older reply',keyboard=old)
        c.execute("UPDATE notifications SET status='sent',last_error='911' WHERE dedupe_key='TEST-already-sent:0'")
        original=dict(c.execute("SELECT * FROM notifications WHERE dedupe_key='TEST-miniapp:0'").fetchone())
    assert repair_keyboard_errors(db,SETTINGS)==1
    assert repair_keyboard_errors(db,SETTINGS)==0
    with db.read() as c:
        repaired=dict(c.execute('SELECT * FROM notifications WHERE id=?',(original['id'],)).fetchone())
        for key in ('id','user_id','dedupe_key','message','access_group'):
            assert repaired[key]==original[key]
        assert repaired['status']=='pending' and repaired['attempts']==0 and repaired['last_error'] is None
        assert keyboard_fits_rows(repaired['keyboard'])
        assert len(json.loads(c.execute("SELECT keyboard FROM notifications WHERE dedupe_key='TEST-already-sent:0'").fetchone()[0])['buttons'])==12
    class FakeVK:
        def __init__(self):self.ids=[]
        def send(self,uid,message,random_id,keyboard):
            assert keyboard_fits_rows(keyboard)
            self.ids.append(random_id)
    vk=FakeVK();assert deliver_one(db,vk)
    assert vk.ids==[original['id']]


def test_transport_rejects_oversize_keyboard_before_network_call(monkeypatch):
    def unexpected(*args,**kwargs):raise AssertionError('No HTTP call expected')
    monkeypatch.setattr('httpx.post',unexpected)
    with pytest.raises(DeliveryError) as caught:
        VKTransport(SETTINGS).send(42,'TEST',1,json.dumps({'buttons':[[]]*12}))
    assert caught.value.code=='911' and caught.value.permanent


def test_repaired_reply_still_respects_revoked_group_access(db):
    with db.tx() as c:
        prepare(c)
        c.execute("INSERT INTO groups VALUES('TEST-private-group')")
        enqueue(c,42,'TEST-protected','TEST protected response',keyboard={'buttons':[[]]*12},access_group='TEST-private-group')
        c.execute("UPDATE notifications SET last_error='911' WHERE dedupe_key='TEST-protected:0'")
    assert repair_keyboard_errors(db,SETTINGS)==1
    class NoDelivery:
        def send(self,*args):raise AssertionError('Revoked access must prevent sending')
    assert deliver_one(db,NoDelivery())
    with db.read() as c:
        row=c.execute("SELECT status,access_group FROM notifications WHERE dedupe_key='TEST-protected:0'").fetchone()
        assert row['status']=='cancelled' and row['access_group']=='TEST-private-group'

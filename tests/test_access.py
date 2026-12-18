import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.access import issue,redeem,grant,revoke,can_view
from app.bot import respond
from app.service import preview,publish,enqueue
from app.worker import deliver_one
from app.domain import ValidationError

SECRET='TEST-only-activation-secret-'*3

def fixture(c):
    c.execute("INSERT INTO groups VALUES('ТЕСТ-101'),('ТЕСТ-202')")
    for uid in (42,43):
        c.execute('INSERT INTO users(id,role) VALUES(?,?)',(uid,'student'))

def test_code_once_hashed_expired_bound_and_authoritative_group(db):
    with db.tx() as c:
        fixture(c)
        invite=issue(c,'ТЕСТ-101',secret=SECRET,now=1000,target_vk_id=42)[0]
        stored=c.execute('SELECT code_hash FROM access_invites').fetchone()[0]
        assert invite['code'] not in stored and len(stored)==64
        assert not redeem(c,43,invite['code'],SECRET,1001)[0]
        assert redeem(c,42,invite['code'],SECRET,1002)[0]
        assert can_view(c,42,'ТЕСТ-101') and not can_view(c,42,'ТЕСТ-202')
        assert not redeem(c,43,invite['code'],SECRET,1003)[0]
        expired=issue(c,'ТЕСТ-202',secret=SECRET,now=1000,ttl_hours=1)[0]
        assert not redeem(c,43,expired['code'],SECRET,5000)[0]
        logs=' '.join(r[0] for r in c.execute('SELECT detail FROM audit_logs'))
        assert invite['code'] not in logs and stored not in logs

def test_bruteforce_lock_survives_restart(db):
    with db.tx() as c:
        fixture(c)
        valid=issue(c,'ТЕСТ-101',secret=SECRET,now=1000)[0]['code']
        for i in range(5):
            assert not redeem(c,42,'invalid',SECRET,1001+i)[0]
    db.migrate()
    with db.tx() as c:
        assert not redeem(c,42,valid,SECRET,1010)[0]
        assert redeem(c,42,valid,SECRET,2000)[0]

def test_concurrent_redemption_exactly_one_account(db):
    with db.tx() as c:
        fixture(c)
        code=issue(c,'ТЕСТ-101',secret=SECRET,now=1000)[0]['code']
    def claim(uid):
        with db.tx() as c:
            return redeem(c,uid,code,SECRET,1001)[0]
    with ThreadPoolExecutor(max_workers=2) as executor:
        result=list(executor.map(claim,[42,43]))
    assert result.count(True)==1 and result.count(False)==1

def test_revocation_blocks_schedule_old_buttons_and_queue(db,full):
    class Transport:
        def send(self,*args):
            raise AssertionError('Revoked private data must not be delivered')
    with db.tx() as c:
        fixture(c)
        grant(c,42,'ТЕСТ-101','student')
    publish(db,preview(db,full,'TEST.json')['id'])
    with db.tx() as c:
        revoke(c,42)
        assert not can_view(c,42)
        assert 'код' in respond(c,42,'Расписание на 2026-11-25')
        assert 'код' in respond(c,42,'Изменения расписания')
        enqueue(c,42,'TEST-stale-queue','ТЕСТ private',access_group='ТЕСТ-101')
    assert deliver_one(db,Transport(),1000)
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM notifications WHERE status='sent'").fetchone()[0]==0

def test_invite_revoked_and_no_admin_invites(db):
    with db.tx() as c:
        fixture(c)
        invitation=issue(c,'ТЕСТ-101',secret=SECRET,now=1000)[0]
        c.execute('UPDATE access_invites SET revoked=1 WHERE id=?',(invitation['id'],))
        assert not redeem(c,42,invitation['code'],SECRET,1001)[0]
        with pytest.raises(ValidationError):
            issue(c,'ТЕСТ-101',role='admin',secret=SECRET)

def test_new_code_changes_group_and_old_queue_is_denied(db):
    from app.access import secret_context
    from app.bot import keyboard_for
    class Transport:
        def send(self,*args):
            raise AssertionError('Old-group message cannot be delivered')
    with db.tx() as c:
        fixture(c)
        grant(c,42,'ТЕСТ-101','student')
        respond(c,42,'Начать')
        code=issue(c,'ТЕСТ-202',secret=SECRET)[0]['code']
        assert 'код' in respond(c,42,'Сменить группу')
        labels=[b['action']['label'] for row in keyboard_for(c,42)['buttons'] for b in row]
        assert 'Как получить код' in labels and 'ТЕСТ-202' not in labels
        respond(c,42,'Ввести код')
        with secret_context(SECRET):
            assert 'ТЕСТ-202' in respond(c,42,code)
        assert can_view(c,42,'ТЕСТ-202') and not can_view(c,42,'ТЕСТ-101')
        enqueue(c,42,'TEST-old','ТЕСТ private',access_group='ТЕСТ-101')
    assert deliver_one(db,Transport())

def test_security_upgrade_does_not_deliver_old_unscoped_messages(tmp_path):
    from pathlib import Path
    from app.db import Database
    db=Database(tmp_path/'TEST-legacy.db')
    with db.connect() as c:
        c.executescript((Path(__file__).parent.parent/'migrations/001.sql').read_text(encoding='utf-8'))
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        c.execute('INSERT INTO users(id,verified) VALUES(42,1)')
        c.execute("INSERT INTO subscriptions VALUES(42,'ТЕСТ-101')")
        c.execute("INSERT INTO notifications(user_id,dedupe_key,message,kind) VALUES(42,'TEST-old-private','ТЕСТ old','announcement')")
    c.close()
    db.migrate()
    with db.read() as c:
        assert c.execute('SELECT verified FROM users').fetchone()[0]==0
        assert not can_view(c,42)
        assert c.execute('SELECT status FROM notifications').fetchone()[0]=='cancelled'

def test_unverified_users_get_no_schedule_notifications(db,full):
    with db.tx() as c:
        fixture(c)
        c.execute("INSERT INTO subscriptions VALUES(42,'ТЕСТ-101')")
    publish(db,preview(db,full,'TEST.json')['id'])
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==0

def test_code_api_vk_flow_and_no_code_disclosure_in_state(client,full):
    db=client.app.state.db
    publish(db,preview(db,full,'TEST.json')['id'])
    assert client.post('/api/access/invites',json={'group':'ТЕСТ-101'},headers={'Authorization':'bad'}).status_code==401
    issued=client.post('/api/access/invites',json={'group':'ТЕСТ-101','target_vk_id':42}).json()['invites'][0]
    def send(key,text):
        result=client.post('/vk/callback',json={'type':'message_new','event_id':key,'group_id':12345,'secret':'TEST-secret','object':{'message':{'from_id':42,'peer_id':42,'text':text}}})
        assert result.status_code==200
        with db.read() as c:
            return c.execute('SELECT message FROM notifications ORDER BY id DESC LIMIT 1').fetchone()[0]
    send('TEST-select','Студент')
    assert 'код' in send('TEST-locked','Сегодня')
    send('TEST-enter','Ввести код')
    assert 'подтверждён' in send('TEST-claim',issued['code'])
    assert 'ТЕСТ Предмет' in send('TEST-read','Расписание на 2026-11-25')
    assert 'подтверждённой группе' in send('TEST-other','Расписание на 2026-11-25 группа ТЕСТ-202')
    assert issued['code'] not in client.get('/api/state').text
    assert 'code_hash' not in client.get('/api/state').text
    client.post('/api/access/users/42/revoke',json={})
    assert 'код' in send('TEST-revoked','Расписание на 2026-11-25')

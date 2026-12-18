import json
import pytest
from app.domain import Conflict
from app.service import preview, publish, rollback, snapshot, current, dispatch_announcements, dumps, enqueue
from app.worker import deliver_one
from app.vk import DeliveryError, VKTransport
from app.config import Settings


def apply(db, payload):
    return publish(db, preview(db, payload, 'TEST.json')['id'])


def subscribe(db, user, group):
    with db.tx() as c:
        c.execute('INSERT OR IGNORE INTO groups VALUES(?)', (group,))
        c.execute('INSERT INTO users(id) VALUES(?)', (user,))
        c.execute('INSERT INTO subscriptions VALUES(?,?)', (user,group))
        from app.access import grant
        grant(c,user,group,'student')


def test_publish_dedup_target_and_restart(db, full, lesson):
    subscribe(db, 1, 'ТЕСТ-101'); subscribe(db, 2, 'ТЕСТ-202')
    result = apply(db, full)
    assert result['changed']
    assert not apply(db, full)['changed']
    changed = {**full, 'lessons':[{**lesson,'start':'10:01'}]}
    result2 = apply(db, changed)
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM schedule_versions').fetchone()[0] == 2
        assert [r[0] for r in c.execute('SELECT user_id FROM notifications')] == [1,1]
        assert snapshot(c)[0]['start'] == '10:01'
    db.migrate()  # restart leaves state intact
    with db.read() as c:
        assert current(c) == result2['version']
    restore = rollback(db, result['version'])
    assert restore['version'] > result2['version']
    with db.read() as c:
        assert snapshot(c)[0]['start'] == '10:00'


def test_stale_preview(db, full, lesson):
    a = preview(db, full, 'a.json')
    b = preview(db, {**full,'lessons':[{**lesson,'room':'ТЕСТ-X'}]}, 'b.json')
    publish(db, a['id'])
    with pytest.raises(Conflict):
        publish(db, b['id'])
    assert publish(db, a['id'])['already_published']


def test_transaction_rollback_on_queue_failure(db, full):
    subscribe(db,1,'ТЕСТ-101')
    job = preview(db, full, 'TEST.json')
    with db.tx() as c:
        c.execute("CREATE TRIGGER test_abort BEFORE INSERT ON notifications BEGIN SELECT RAISE(ABORT,'TEST failure'); END")
    with pytest.raises(Exception):
        publish(db, job['id'])
    with db.read() as c:
        assert current(c) is None
        assert c.execute('SELECT COUNT(*) FROM schedule_versions').fetchone()[0] == 0
        assert c.execute('SELECT status FROM import_jobs').fetchone()[0] == 'preview'


class FakeTransport:
    def __init__(self, error=None):
        self.error=error; self.calls=[]
    def send(self,*args):
        self.calls.append(args)
        if self.error:
            raise self.error


def test_worker_retry_lease_and_random_id(db):
    subscribe(db,1,'ТЕСТ-101')
    with db.tx() as c:
        enqueue(c,1,'TEST','test')
    transport=FakeTransport(DeliveryError('6'))
    assert deliver_one(db, transport, 100)
    assert not deliver_one(db, transport, 101)
    transport.error=None
    assert deliver_one(db, transport, 200)
    assert transport.calls[0][2] == transport.calls[1][2]
    assert not deliver_one(db, transport, 300)
    with db.tx() as c:
        enqueue(c,1,'TEST-crash','test')
        c.execute("UPDATE notifications SET status='sending',lease_until=350 WHERE status='pending'")
    assert not deliver_one(db, transport, 349)
    assert deliver_one(db, transport, 351)


def test_blocked_and_opt_out(db):
    subscribe(db,1,'ТЕСТ-101')
    with db.tx() as c:
        enqueue(c,1,'TEST','test','schedule')
    t=FakeTransport(DeliveryError('901',permanent=True,blocked=True))
    deliver_one(db,t,100)
    with db.read() as c:
        assert c.execute('SELECT allowed FROM users').fetchone()[0] == 0
        assert c.execute('SELECT status FROM notifications').fetchone()[0] == 'dead'
    with db.tx() as c:
        c.execute('UPDATE users SET allowed=1,notifications=0')
        enqueue(c,1,'TEST-optout','test','schedule')
    deliver_one(db,t,200)
    assert len(t.calls) == 1


def test_announcements_audience_and_once(db):
    subscribe(db,1,'ТЕСТ-101'); subscribe(db,2,'ТЕСТ-202')
    with db.tx() as c:
        c.execute('INSERT INTO announcements(title,body,audience,publish_at) VALUES(?,?,?,?)', ('TEST','body',dumps({'kind':'groups','values':['ТЕСТ-101']}),100))
    dispatch_announcements(db,99)
    with db.read() as c:
        assert not c.execute('SELECT * FROM notifications').fetchall()
    dispatch_announcements(db,101); dispatch_announcements(db,102)
    with db.read() as c:
        rows=c.execute('SELECT user_id FROM notifications').fetchall()
        assert len(rows) == 1 and rows[0][0] == 1

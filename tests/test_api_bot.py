import copy
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app.bot import respond, query_dates
from app.service import preview,publish
from app.navigation import route
from app.domain import ValidationError


def callback(client, event='TEST-event-1', text='начать', **overrides):
    obj={'type':'message_new','event_id':event,'group_id':12345,'secret':'TEST-secret','object':{'message':{'from_id':42,'peer_id':42,'text':text}}}
    obj.update(overrides)
    return client.post('/vk/callback',json=obj)


def test_api_end_to_end_import_register_group_publish_schedule(client, full, lesson):
    assert client.get('/').status_code == 200
    for asset in ('autumn-header.webp', 'autumn-campus.webp'):
        illustration = client.get('/art/' + asset)
        assert illustration.status_code == 200
        assert illustration.headers['content-type'] == 'image/webp'
        assert illustration.content[8:12] == b'WEBP'
    assert callback(client).text == 'ok'
    assert callback(client).text == 'ok'
    db=client.app.state.db
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 1
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0] == 1
    r=client.post('/api/import',files={'file':('TEST.json',json.dumps(full),'application/json')})
    assert r.status_code == 200,r.text
    job=r.json()['id']
    assert client.post(f'/api/import/{job}/publish',json={}).status_code == 200
    issued=client.post('/api/access/invites',json={'group':'ТЕСТ-101'}).json()['invites'][0]['code']
    callback(client,'role','студент'); callback(client,'enter-code','Ввести код'); callback(client,'activate',issued)
    with db.tx() as c:
        answer=respond(c,42,'Что у меня завтра?',now=datetime(2026,11,24,12,tzinfo=ZoneInfo('Europe/Moscow')))
        assert 'ТЕСТ Предмет' in answer
        assert c.execute('SELECT role FROM users').fetchone()[0] == 'student'
        assert c.execute('SELECT group_name FROM subscriptions').fetchone()[0] == 'ТЕСТ-101'
        assert 'ТЕСТ Предмет' in respond(c,42,'Расписание на 25 ноября')
    update={**full,'mode':'partial','lessons':[{**lesson,'start':'10:01'}]}
    r=client.post('/api/import',files={'file':('TEST.json',json.dumps(update),'application/json')})
    assert r.status_code == 200
    assert client.post('/api/import/'+r.json()['id']+'/publish',json={}).json()['changed']
    rows=client.get('/api/schedule',params={'group':'ТЕСТ-101','date':'2026-11-25'}).json()
    assert rows[0]['start'] == '10:01'
    assert client.get('/api/state').json()['stats']['schedule_versions'] == 2


def test_auth_and_invalid_callback(client):
    assert client.get('/api/state',headers={'Authorization':'Bearer wrong'}).status_code == 401
    assert callback(client,secret='wrong').status_code == 403
    assert callback(client,group_id=999).status_code == 403
    assert callback(client,type='confirmation').text == 'TEST-confirmation'
    assert callback(client,object={'message':{'from_id':42,'peer_id':2000000001,'text':'test'}}).text == 'ok'
    with client.app.state.db.read() as c:
        assert not c.execute('SELECT * FROM users').fetchall()


def test_corrupt_file_preserves_state(client,full):
    r=client.post('/api/import',files={'file':('TEST.json',json.dumps(full))})
    client.post('/api/import/'+r.json()['id']+'/publish',json={})
    previous=client.get('/api/schedule').json()
    assert client.post('/api/import',files={'file':('broken.xlsx',b'bad')}).status_code == 422
    assert client.get('/api/schedule').json() == previous
    assert client.post('/api/catalog/roles',json={'name':'admin'}).status_code == 404
    callback(client)
    assert client.post('/api/users/42',json={'role':'admin'}).status_code == 422


def test_navigation_and_qr(client):
    for node in [{'id':'TEST-a','label':'ТЕСТ Вход'},{'id':'TEST-b','label':'ТЕСТ Кабинет'}]:
        assert client.post('/api/catalog/navigation_nodes',json=node).status_code == 200
    assert client.post('/api/catalog/navigation_edges',json={'source':'TEST-a','target':'TEST-b','cost':5,'instruction':'ТЕСТ Прямо','accessible':0}).status_code == 200
    assert client.get('/api/route',params={'start':'TEST-a','target':'TEST-b'}).json()['cost'] == 5
    assert client.get('/api/route',params={'start':'TEST-a','target':'TEST-b','accessible':True}).status_code == 422
    assert client.post('/api/catalog/qr_codes',json={'code':'TEST-a','node_id':'TEST-a'}).status_code == 200
    assert client.get('/api/qr/TEST-a').content.startswith(b'\x89PNG')
    assert client.get('/api/qr/unknown').status_code == 404
    with client.app.state.db.tx() as c:
        assert 'не найден' in respond(c,42,'qr unknown')
        assert 'сохранена' in respond(c,42,'qr TEST-a')
        c.execute("UPDATE navigation_edges SET closed=1")
        with pytest.raises(ValidationError):
            route(c,'TEST-a','TEST-b')


def test_dates():
    today=datetime(2026,11,24).date()
    assert query_dates('расписание на пятницу',today)[0].isoformat() == '2026-11-27'
    assert query_dates('расписание на 25 ноября',today)[0].isoformat() == '2026-11-25'
    assert query_dates('расписание на 25.11.2026',today)[0].isoformat() == '2026-11-25'
    assert query_dates('сейчас пара',today)[2]


def test_announcements_events_and_input(client):
    assert client.post('/api/announcements',json={'title':'ТЕСТ','body':'ТЕСТ текст','audience':{'kind':'all','values':[]},'publish_at':0}).status_code == 200
    assert client.post('/api/events',json={'title':'ТЕСТ','body':'ТЕСТ','starts_at':'2026-12-01T12:00:00+03:00'}).status_code == 200
    assert client.post('/api/events',json={'title':'ТЕСТ','body':'ТЕСТ','starts_at':'invalid'}).status_code == 422
    with client.app.state.db.tx() as c:
        assert 'ТЕСТ текст' in respond(c,42,'Объявления')

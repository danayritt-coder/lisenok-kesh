import json
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from app.config import Settings
from app.domain import Conflict
from app.service import preview,publish, snapshot
from app.source import poll_folder
from app.vk import VKTransport,DeliveryError
from app.worker import deliver_one
from app.cli import main as cli
from app.db import Database


def test_folder_receipts(db, full, tmp_path):
    folder=tmp_path/'incoming';folder.mkdir()
    (folder/'TEST.json').write_text(json.dumps(full),encoding='utf-8')
    result=poll_folder(db,folder,auto_publish=True)
    assert len(result)==1 and result[0]['publication']['changed']
    assert poll_folder(db,folder,auto_publish=True)==[]
    db.migrate()
    assert poll_folder(db,folder)==[]


def test_concurrent_publications(db,full,lesson):
    jobs=[preview(db,full,'TEST-a.json')['id'],preview(db,{**full,'lessons':[{**lesson,'room':'ТЕСТ-X'}]},'TEST-b.json')['id']]
    def run(job):
        try:
            return publish(db,job)['changed']
        except Conflict:
            return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as executor:
        results=list(executor.map(run,jobs))
    assert results.count(True)==1 and results.count('conflict')==1


def test_transport_contract_and_error_redaction(monkeypatch):
    calls=[]
    def post(url,**kwargs):
        calls.append((url,kwargs))
        return httpx.Response(200,json={'response':777},request=httpx.Request('POST',url))
    monkeypatch.setattr(httpx,'post',post)
    transport=VKTransport(Settings(vk_token='TEST-secret-token'))
    assert transport.send(42,'ТЕСТ',123) == 777
    assert calls[0][1]['data']['random_id']==123
    def denied(url,**kwargs):
        return httpx.Response(200,json={'error':{'error_code':901,'request_params':[{'access_token':'DO-NOT-LOG'}]}},request=httpx.Request('POST',url))
    monkeypatch.setattr(httpx,'post',denied)
    with pytest.raises(DeliveryError) as exc:
        transport.send(42,'ТЕСТ',123)
    assert exc.value.blocked and str(exc.value)=='901'


def test_http_callback_to_worker_delivery(client,monkeypatch):
    body={'type':'message_new','event_id':'TEST-full-flow','group_id':12345,'secret':'TEST-secret','object':{'message':{'from_id':99,'peer_id':99,'text':'начать'}}}
    assert client.post('/vk/callback',json=body).text=='ok'
    sent=[]
    def post(url,**kwargs):
        sent.append(kwargs['data'])
        return httpx.Response(200,json={'response':1},request=httpx.Request('POST',url))
    monkeypatch.setattr(httpx,'post',post)
    assert deliver_one(client.app.state.db,VKTransport(Settings(vk_token='TEST-only')))
    assert sent[0]['peer_id']==99 and sent[0]['random_id']>0
    assert 'Лисёнок' in sent[0]['message']
    with client.app.state.db.read() as c:
        assert c.execute('SELECT status FROM notifications').fetchone()[0]=='sent'


def test_backup_restore(db,full,tmp_path,monkeypatch):
    publish(db,preview(db,full,'TEST.json')['id'])
    backup=tmp_path/'TEST-backup.db'
    monkeypatch.setenv('DB_PATH',db.path)
    monkeypatch.setattr('sys.argv',['cli','backup','--path',str(backup)])
    cli()
    restored=tmp_path/'TEST-restored.db'
    monkeypatch.setenv('DB_PATH',str(restored))
    monkeypatch.setattr('sys.argv',['cli','restore','--path',str(backup)])
    cli()
    restored_db=Database(restored)
    with restored_db.read() as c:
        assert snapshot(c)==full['lessons']


def test_full_scope_and_empty_cancellation(db,full,lesson):
    other={**lesson,'lesson_id':'TEST-other','group':'ТЕСТ-202'}
    publish(db,preview(db,{'mode':'partial','lessons':[lesson,other]},'TEST.json')['id'])
    empty={**full,'lessons':[],'allow_empty':True}
    publish(db,preview(db,empty,'TEST-empty.json')['id'])
    with db.read() as c:
        assert snapshot(c)==[other]

import json
import httpx
import pytest
from app.config import Settings
from app.longpoll import LongPoll, validate_server, discover_group
from app.local import configure,load_env
from app.vk import DeliveryError


def settings():
    return Settings(vk_token='TEST-VK-KEY',vk_group_id=12345)


def event(event_id='TEST-longpoll-event'):
    return {'type':'message_new','event_id':event_id,'group_id':12345,'object':{'message':{'from_id':42,'peer_id':42,'text':'начать'}}}


def client_for(batches,posts=None):
    posts=posts if posts is not None else []
    def handler(request):
        if request.method=='POST':
            posts.append(request.url.path)
            return httpx.Response(200,json={'response':{'server':'https://lp.vk.com/wh123','key':'TEST-lp-key','ts':'1'}})
        value=batches.pop(0)
        if isinstance(value,Exception):
            raise value
        return httpx.Response(200,json=value)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_longpoll_events_cursor_restart_and_dedup(db):
    e=event()
    with client_for([{'ts':'2','updates':[e,e]}]) as client:
        poll=LongPoll(db,settings(),client)
        assert poll.step()==2
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1
        assert c.execute('SELECT COUNT(*) FROM users').fetchone()[0]==1
    posts=[]
    with client_for([{'ts':'3','updates':[e]}],posts) as client:
        poll=LongPoll(db,settings(),client)
        assert poll.state['ts']=='2'
        poll.step()
        assert posts==[]
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1


@pytest.mark.parametrize('failed',[1,2,3])
def test_longpoll_failed_resync(db,failed):
    with client_for([{'failed':failed,'ts':'9'}]) as client:
        poll=LongPoll(db,settings(),client)
        assert poll.step()==0
        assert (poll.state['ts']=='9') if failed==1 else poll.state is None
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM audit_logs').fetchone()[0]==1


def test_longpoll_missing_id_crossgroup_and_invalid(db):
    noid=event(); noid.pop('event_id')
    wrong={**event('wrong'),'group_id':999}
    invalid={**event('invalid'),'object':[]}
    with client_for([{'ts':'2','updates':[wrong,invalid,noid,noid]}]) as client:
        LongPoll(db,settings(),client).step()
    with db.read() as c:
        assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1
        assert c.execute('SELECT COUNT(*) FROM audit_logs').fetchone()[0]==1


def test_longpoll_network_failure_keeps_cursor(db):
    with client_for([httpx.ConnectError('TEST-no-credentials')]) as client:
        poll=LongPoll(db,settings(),client)
        with pytest.raises(DeliveryError):
            poll.step()
        assert poll.state['ts']=='1'


def test_reject_non_vk_poll_servers():
    for server in ['http://lp.vk.com/test','https://vk.com.attacker.invalid/','https://127.0.0.1/','https://user:password@lp.vk.com/path','https://lp.vk.com:8443/path']:
        with pytest.raises(DeliveryError):
            validate_server(server)
    assert validate_server('https://lp.vk.com/wh123')


def test_local_configuration_discovers_group_preserves_key(tmp_path,monkeypatch):
    for key in ['ADMIN_TOKEN','VK_TOKEN','VK_GROUP_ID']:
        monkeypatch.delenv(key,raising=False)
    path=tmp_path/'.env'
    path.write_text('# TEST only\nADMIN_TOKEN=\nVK_TOKEN=TEST-community-key\nVK_GROUP_ID=0\n',encoding='utf-8')
    def handler(request):
        assert request.url.path.endswith('/groups.getById')
        return httpx.Response(200,json={'response':{'groups':[{'id':12345,'name':'TEST'}]}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=configure(path,client)
    assert result.vk_group_id==12345 and len(result.admin_token)>=32
    text=path.read_text(encoding='utf-8')
    assert 'VK_TOKEN=TEST-community-key' in text and 'VK_GROUP_ID=12345' in text

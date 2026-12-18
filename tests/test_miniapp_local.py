import json
import pytest
from app.miniapp_local import static_response
from app.miniapp_export import export_scanner


@pytest.mark.parametrize('path',['/.env','/data/lisenok.db','/api/state','/api/access/invites','/../.env','/%2e%2e/.env','//index.html'])
def test_tunnel_origin_exposes_no_database_admin_or_secret_files(path):
    assert static_response(path,12345)[0]==404


def test_public_configuration_contains_only_the_group_id():
    status,kind,data=static_response('/config.js',12345)
    assert status==200 and kind=='application/javascript'
    value=json.loads(data.decode().split('=',1)[1].rstrip(';'))
    assert value=={'groupId':12345}
    assert static_response('/config.js',0)[0]==503


def test_public_plan_cannot_silently_drift_from_bot_photo_preset():
    from app.miniapp_plan import script, public_plan
    from app.navigation_photo_plan import build
    assert static_response('/map-data.js',12345)[2].decode().replace('\r\n','\n')==script()
    photo=build()
    plan=public_plan()
    assert len(plan['points'])==70
    assert {p['id'] for p in plan['points']}==set(photo['layout'])
    assert all(set(p)=={'id','x','z','floor','kind','room'} for p in plan['points'])
    assert len(plan['edges'])==2*len(photo['passages'])
    assert all([e['source'],e['target'],e['cost'],e['accessible']] in plan['edges']
               for e in photo['passages'])


def test_only_scanner_assets_are_served_and_exported(tmp_path):
    assert static_response('/',12345)[0]==200
    assert static_response('/health',12345)[0]==200
    for path in ('/scanner.css','/scanner-core.js','/scanner.js'):
        assert static_response(path,12345)[0]==200
    status,content_type,art=static_response('/autumn-scene.webp',12345)
    assert (status,content_type)==(200,'image/webp') and art[8:12]==b'WEBP'
    export_scanner(tmp_path,12345)
    assert {p.name for p in tmp_path.iterdir()}=={'index.html','config.js','scanner.css','scanner-core.js','scanner.js','autumn-scene.webp',
        'autumn-campus.webp','map-data.js','map-route.js','map-geo.js','map-fox.js','map-view.js','map.js','map.css'}
    for asset in tmp_path.iterdir():
        if asset.name!='config.js':
            assert static_response('/'+asset.name,12345)[2]==asset.read_bytes()
    assert (tmp_path/'autumn-scene.webp').read_bytes()==art

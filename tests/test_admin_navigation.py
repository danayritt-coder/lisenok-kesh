"""Temporary TEST data only; admin-created points must be usable by the bot."""
import io
import zipfile
from types import SimpleNamespace
import pytest
from app.api import create_app
from app.config import Settings
from app.domain import ValidationError
from app.navigation import save_point,save_passage,active_nodes,route,resolve_room,qr_pack
from app.navigation_photo_plan import seed,PREFIX


def test_new_admin_place_belongs_to_active_photo_scheme_and_is_routable(db):
    with db.tx() as c:
        seed(c)
        saved=save_point(c,{'label':'TEST кабинет 999','floor':'2','kind':'classroom','classroom':'999','is_test':True})
        assert saved['id'] in active_nodes(c)
        save_passage(c,{'source':PREFIX+'f2-stairs-a','target':saved['id'],'instruction':'TEST Поверните налево. Дверь справа.','reverse_instruction':'TEST Из кабинета направо к лестнице.'})
        assert route(c,PREFIX+'f2-stairs-a',resolve_room(c,'999')['node_id'])['steps']==['TEST Поверните налево. Дверь справа.']
        assert route(c,saved['id'],PREFIX+'f2-stairs-a')['steps']==['TEST Из кабинета направо к лестнице.']
        with pytest.raises(ValidationError):save_point(c,{'label':'TEST без пометки','is_test':False})


def test_editing_directions_is_not_overwritten_by_teaching_geometry(db):
    with db.tx() as c:
        seed(c)
        start=PREFIX+'f2-stairs-a';goal=PREFIX+'room-205'
        assert 'orientation' in route(c,start,goal)
        save_passage(c,{'source':start,'target':goal,'cost':0.1,'instruction':'TEST Новый проверенный путь.','reverse_instruction':'TEST Обратный путь.'})
        assert route(c,start,goal)['steps']==['TEST Новый проверенный путь.']


def test_renaming_a_room_does_not_keep_old_number_linked_to_same_door(db):
    with db.tx() as c:
        point=save_point(c,{'label':'TEST 701','classroom':'701','is_test':False})
        save_point(c,{'id':point['id'],'label':'TEST 702','classroom':'702','is_test':False})
        assert resolve_room(c,'702')['node_id']==point['id']
        assert c.execute("SELECT node_id FROM classrooms WHERE name='701'").fetchone()[0] is None
        save_point(c,{'id':point['id'],'label':'TEST Коридор','classroom':'','is_test':False})
        assert c.execute("SELECT node_id FROM classrooms WHERE name='702'").fetchone()[0] is None


def test_selected_qr_pack_contains_only_chosen_active_doors(db):
    with db.tx() as c:
        seed(c)
        codes=[PREFIX+'f2-stairs-a',PREFIX+'f2-stairs-b']
        data=qr_pack(c,12345,mini_app_id=98765,codes=codes)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert sum(name.endswith('.png') for name in archive.namelist())==2
            text=archive.read('PRINT.html').decode()
            assert all(code in text for code in codes)
            assert PREFIX+'f1-stairs-a' not in text
        c.execute('UPDATE qr_codes SET active=0 WHERE code=?',(codes[0],))
        for invalid in (codes,[],['TEST-unknown'],'all',None):
            if invalid is None:continue
            with pytest.raises(ValidationError):qr_pack(c,12345,mini_app_id=98765,codes=invalid)


def test_selected_qr_endpoint_returns_archive_without_testclient(db):
    with db.tx() as c:seed(c)
    app=create_app(Settings(db_path=db.path,admin_token='TEST-admin-token-'*4,vk_group_id=12345,vk_mini_app_id=98765))
    endpoint=next(r.endpoint for r in app.routes if getattr(r,'path',None)=='/api/navigation/qr-pack' and 'POST' in r.methods)
    async def body():return {'codes':[PREFIX+'f2-stairs-a']}
    # This endpoint awaits only the supplied in-memory JSON coroutine. Drive
    # that coroutine directly: Windows event-loop socketpair is unavailable
    # in the restricted test environment, and no network is needed here.
    request=endpoint(SimpleNamespace(json=body))
    with pytest.raises(StopIteration) as finished:request.send(None)
    response=finished.value.value
    assert response.media_type=='application/zip'
    with zipfile.ZipFile(io.BytesIO(response.body)) as archive:assert 'PRINT.html' in archive.namelist()


def test_unchecking_return_path_closes_previously_saved_reverse_direction(db):
    with db.tx() as c:
        a=save_point(c,{'label':'TEST A','is_test':False})['id']
        b=save_point(c,{'label':'TEST B','is_test':False})['id']
        body={'source':a,'target':b,'instruction':'TEST forward','reverse_instruction':'TEST reverse'}
        save_passage(c,body)
        assert route(c,b,a)['steps']==['TEST reverse']
        save_passage(c,{**body,'bidirectional':False})
        assert route(c,a,b)['steps']==['TEST forward']
        with pytest.raises(ValidationError):route(c,b,a)


def test_panel_assets_and_technical_details_are_separate_from_main_forms():
    from html.parser import HTMLParser
    from pathlib import Path
    class Elements(HTMLParser):
        def __init__(self):super().__init__();self.ids=[];self.scripts=[];self.tabs=[]
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if 'id' in attrs:self.ids.append(attrs['id'])
            if tag=='script':self.scripts.append(attrs.get('src'))
            if 'data-tab' in attrs:self.tabs.append(attrs['data-tab'])
    root=Path(__file__).resolve().parents[1]/'app/static'
    html=(root/'index.html').read_text(encoding='utf-8');elements=Elements();elements.feed(html)
    assert len(elements.ids)==len(set(elements.ids))
    assert elements.tabs==['schedule','news','eventsTab','navigationAdmin','catalog']
    assert 'catalogBody' not in elements.ids and 'audience' not in elements.ids
    assert '<details class="panel" id="servicePanel">' in html
    assert elements.scripts.index('/admin-forms.js')<elements.scripts.index('/admin.js')
    assert all((root/source.lstrip('/')).is_file() for source in elements.scripts)


def test_college_mode_keeps_sample_doors_out_of_routes_and_prints(db):
    from app.navigation import scan
    with db.tx() as c:
        sample = save_point(c, {'label':'TEST sample', 'is_test':True})
        entrance = save_point(c, {'label':'TEST entrance'})
        room = save_point(c, {'label':'TEST classroom', 'classroom':'201'})
        save_passage(c, {'source':entrance['id'], 'target':room['id'],
                         'instruction':'TEST follow corridor', 'bidirectional':False})
        assert set(active_nodes(c)) == {entrance['id'],room['id']}
        assert route(c,entrance['id'],resolve_room(c,'201')['node_id'])['steps'] == ['TEST follow corridor']
        with pytest.raises(ValidationError):
            scan(c,42,sample['qr_code'])

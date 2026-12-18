"""Synthetic college-format workbooks; no supplied personal data is bundled."""
import io
import json
from copy import deepcopy
import pytest
from openpyxl import Workbook
from app.college_import import DAY_NAMES
from app.importers import parse_file
from app.domain import ValidationError,normalize
from app.schedule_loader import load_schedule
from app.service import snapshot,preview,publish
from app.source import poll_folder
from app.access import grant
from app.bot import respond

OPTIONS={'week_start':'2026-11-23','lesson_minutes':45}
DETAIL='ТЕСТ Предмет\nТЕСТ Преподаватель\nТЕСТ Адрес\n205, ТЕСТ Аудитория\nТЕСТ Примечание\n'


def workbook(change=None):
    w=Workbook();s=w.active;s.title='Лист1'
    for col,name in ((3,'ТЕСТ-101'),(21,'ТЕСТ-202')):
        s.merge_cells(start_row=1,end_row=1,start_column=col,end_column=col+17)
        s.cell(1,col,name)
        for n,day in enumerate(DAY_NAMES[:6]):
            start=col+n*3
            s.merge_cells(start_row=2,end_row=2,start_column=start,end_column=start+2)
            s.cell(2,start,day.title())
        for r,num,at in ((3,1,'08:20'),(4,2,'09:05')):
            s.cell(r,col,num);s.cell(r,col+1,at)
        s.cell(3,col+2,DETAIL)
        s.merge_cells(start_row=3,end_row=4,start_column=col+2,end_column=col+2)
    w.create_sheet('Пустой лист')
    if change:change(s)
    b=io.BytesIO();w.save(b);return b.getvalue()


def payload(rows=None,days=None):
    return {'group':'ТЕСТ-101','days':days or {'Понедельник':rows or [{'number':1,'time':'08:20','subject':'ТЕСТ Предмет','teacher':None,'address':'ТЕСТ Адрес','room':'205, ТЕСТ Аудитория','note':'ТЕСТ Примечание'}]}}


def encoded(obj):return json.dumps(obj,ensure_ascii=False).encode()


def test_workbook_merged_cells_route_by_header_not_filename():
    parsed=parse_file('Любое название.xlsx',workbook(),OPTIONS)
    assert parsed['scope']['groups']==['ТЕСТ-101','ТЕСТ-202']
    assert len(parsed['lessons'])==4
    one=[r for r in parsed['lessons'] if r['group']=='ТЕСТ-101']
    assert [r['number'] for r in one]==[1,2]
    assert [(r['start'],r['end']) for r in one]==[('08:20','09:05'),('09:05','09:50')]
    assert all(r['room']=='205' and r['address']=='ТЕСТ Адрес' and r['note']=='ТЕСТ Примечание' for r in one)
    assert all(not r['_anonymous'] for r in one)


@pytest.mark.parametrize('options',[{}, {'week_start':'2026-11-24','lesson_minutes':45},{'week_start':'2026-11-23'}, {'week_start':'2026-11-23','lesson_minutes':True}])
def test_dates_and_duration_are_explicit(options):
    with pytest.raises(ValidationError):parse_file('TEST.json',encoded(payload()),options)


def test_automatic_update_is_targeted_idempotent_and_other_week_survives(db):
    initial=parse_file('TEST.xlsx',workbook(),OPTIONS)
    unrelated=normalize({**initial['lessons'][0],'lesson_id':'TEST-other-week','date':'2026-12-01','group':'ТЕСТ-303'})
    publish(db,preview(db,{'mode':'partial','lessons':[unrelated]},'TEST.json')['id'])
    with db.tx() as c:
        for uid,group in ((1,'ТЕСТ-101'),(2,'ТЕСТ-202'),(3,'ТЕСТ-303')):
            c.execute('INSERT OR IGNORE INTO groups(name) VALUES(?)',(group,));grant(c,uid,group,'student')
    first=load_schedule(db,'TEST.xlsx',workbook(),OPTIONS,True)
    assert first['publication']['changed']
    with db.tx() as c:c.execute('DELETE FROM notifications')
    def edit(s):s['E3']=DETAIL.replace('ТЕСТ Преподаватель','ТЕСТ Замена').replace('205,','310,')
    changed=workbook(edit)
    second=load_schedule(db,'TEST.xlsx',changed,OPTIONS,True)
    assert second['publication']['changed'] and not second['requires_review']
    assert all(ch['kind']=='changed' for ch in second['changes'])
    with db.read() as c:
        assert [r[0] for r in c.execute('SELECT user_id FROM notifications')]==[1]
        assert unrelated in snapshot(c)
        assert all(r['room']=='310' for r in snapshot(c) if r['group']=='ТЕСТ-101')
    assert not load_schedule(db,'TEST.xlsx',changed,OPTIONS,True)['publication']['changed']
    with db.read() as c:assert c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]==1
    with db.tx() as c:
        reply=respond(c,1,'Расписание на 2026-11-23')
        assert 'ТЕСТ Замена' in reply and 'Кабинет: 310' in reply and 'ТЕСТ-202' not in reply


def test_parallel_source_rows_are_preserved_without_inventing_subgroup_membership():
    def parallel(s):
        s.unmerge_cells('E3:E4');s['E4']=DETAIL.replace('ТЕСТ Преподаватель','ТЕСТ Второй')
        s['C4']=None;s['D4']=None;s.merge_cells('C3:C4');s.merge_cells('D3:D4')
    parsed=parse_file('TEST.xlsx',workbook(parallel),OPTIONS)
    rows=[r for r in parsed['lessons'] if r['group']=='ТЕСТ-101']
    assert len(rows)==2 and {r['subgroup'] for r in rows}=={'Параллельная запись 1','Параллельная запись 2'}
    assert len({r['lesson_id'] for r in rows})==2
    assert any('подгрупп' in s for s in parsed['import_info']['warnings'])


def test_partial_week_json_preserves_missing_days_and_sunday(db):
    week=parse_file('TEST.xlsx',workbook(),OPTIONS)
    base=week['lessons'][0]
    extra=[normalize({**base,'lesson_id':'TEST-tuesday','date':'2026-11-24'}),normalize({**base,'lesson_id':'TEST-sunday','date':'2026-11-29'})]
    publish(db,preview(db,{'mode':'partial','lessons':extra},'TEST.json')['id'])
    load_schedule(db,'TEST.json',encoded(payload()),OPTIONS,True)
    with db.read() as c:
        assert all(r in snapshot(c) for r in extra)
        assert not c.execute("SELECT 1 FROM teachers WHERE name='' ").fetchone()


def test_json_deduplicates_only_exact_records_and_reports_artifacts():
    row=payload()['days']['Понедельник'][0]
    junk={'number':None,'time':None,'subject':'3','teacher':None,'room':None}
    p=parse_file('TEST.json',encoded(payload([row,row,junk])),OPTIONS)
    assert len(p['lessons'])==1 and len(p['import_info']['warnings'])>=2
    with pytest.raises(ValidationError,match='Разные занятия'):
        parse_file('TEST.json',encoded(payload([row,{**row,'subject':'ТЕСТ Другое'}])),OPTIONS)


def test_corrupted_js_time_rejected_without_publishing(db):
    row=payload()['days']['Понедельник'][0]
    row['time']='Sat Dec 30 1899 17:55:17 GMT+0230'
    with pytest.raises(ValidationError,match='повреждённые'):
        load_schedule(db,'TEST.json',encoded(payload([row])),OPTIONS,True)
    with db.read() as c:
        assert not snapshot(c) and c.execute('SELECT COUNT(*) FROM import_jobs').fetchone()[0]==0


@pytest.mark.parametrize('change',[
    lambda s:s.__setitem__('E3','=1+1'),
    lambda s:s.__setitem__('U1','ТЕСТ-101'),
    lambda s:s.__setitem__('F2','Неизвестный день'),
    lambda s:s.__setitem__('E3','ТЕСТ Обрезанная ячейка'),
    lambda s:s.__setitem__('C3',None),
])
def test_malformed_source_does_not_silently_drop_lessons(change):
    with pytest.raises(ValidationError):parse_file('TEST.xlsx',workbook(change),OPTIONS)


def test_folder_week_change_reimports_identical_file(db,tmp_path):
    (tmp_path/'TEST.xlsx').write_bytes(workbook())
    assert poll_folder(db,tmp_path,OPTIONS,True)[0]['publication']['changed']
    assert poll_folder(db,tmp_path,OPTIONS,True)==[]
    next_week={**OPTIONS,'week_start':'2026-11-30'}
    assert poll_folder(db,tmp_path,next_week,True)[0]['publication']['changed']
    with db.read() as c:assert {r['date'] for r in snapshot(c)}=={'2026-11-23','2026-11-30'}


def test_halves_and_breaks_use_original_start_times():
    from app.formatting import format_schedule
    def later(s):s['D4']='09:25'
    parsed=parse_file('TEST.xlsx',workbook(later),OPTIONS)
    rows=[r for r in parsed['lessons'] if r['group']=='ТЕСТ-101']
    rendered=format_schedule(rows)
    assert rendered.count('Пара №1') == 1 and rendered.count('ТЕСТ Предмет') == 1
    assert '08:20–09:05, 09:25–10:10' in rendered
    assert 'Перерыв: 09:05–09:25 (20 мин.)' in rendered
    assert rows[1]['start']=='09:25' and rows[1]['end']=='10:10'
    assert 'Перерыв:' not in format_schedule(parse_file('TEST.xlsx',workbook(),OPTIONS)['lessons'])


def test_preview_identifies_missing_room_and_teacher_even_on_unchanged_upload(db):
    def omit(s):
        s['E3'] = DETAIL.replace('205, ТЕСТ Аудитория', '')
        s['W3'] = s['E3'].value.replace('ТЕСТ Преподаватель', '')
    data = workbook(omit)
    first = load_schedule(db, 'TEST.xlsx', data, OPTIONS)
    publish(db, first['id'])
    again = load_schedule(db, 'TEST.xlsx', data, OPTIONS)
    assert not again['changes']
    incomplete = again['incomplete_lessons']
    assert incomplete == first['incomplete_lessons'] and len(incomplete) == 4
    assert all(row['missing'] == ['room'] for row in incomplete if row['group'] == 'ТЕСТ-101')
    assert all(row['missing'] == ['room', 'teacher'] for row in incomplete if row['group'] == 'ТЕСТ-202')
    assert {row['start'] for row in incomplete} == {'08:20','09:05'}


def test_published_excel_to_student_chat_and_changed_room_after_qr(db,monkeypatch):
    """Use the buttons actually delivered to a test account after each VK event."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.access import issue
    from app.config import Settings
    from app.events import process_event
    from app.navigation_photo_plan import seed,PREFIX
    from app.worker import deliver_one

    monday = datetime(2026,11,23,8,25,tzinfo=ZoneInfo('Europe/Moscow'))
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):
            return monday.astimezone(tz)
    monkeypatch.setattr('app.flow.datetime',Clock)
    monkeypatch.setattr('app.bot.datetime',Clock)
    settings = Settings(vk_group_id=54321,vk_mini_app_id=98765,access_secret='TEST-isolated-access-key-'*2)
    load_schedule(db,'TEST-college.xlsx',workbook(),OPTIONS,True)
    with db.tx() as c:
        seed(c)
        code = issue(c,'ТЕСТ-101',target_vk_id=42,secret=settings.access_secret,now=monday.timestamp())[0]['code']
    received = []
    class Chat:
        def send(self,user_id,message,random_id,keyboard):
            assert user_id == 42
            received.append((message,json.loads(keyboard) if keyboard else {}))
    def send(event):
        assert process_event(db,settings,event) == 'ok'
        while deliver_one(db,Chat()):
            pass
        return received[-1][0]
    def press(label):
        buttons = [b['action'] for row in received[-1][1]['buttons'] for b in row]
        action = next(b for b in buttons if b['label'] == label)
        return message(action['label'],action.get('payload'))
    def message(text,payload=None):
        return send({'type':'message_new','event_id':f'TEST-event-{len(received)}',
                     'object':{'message':{'peer_id':42,'from_id':42,'text':text,'payload':payload}}})

    send({'type':'message_allow','event_id':'TEST-allow','object':{'user_id':42}})
    press('Начать')
    press('Студент')
    assert 'подтверждён' in message(code)
    today = press('Расписание')
    assert today.count('ТЕСТ Предмет') == 1 and '205' in today and 'ТЕСТ-202' not in today
    assert '205' in press('Как пройти к паре')
    press(received[-1][1]['buttons'][0][0]['action']['label'])

    changed = workbook(lambda sheet: setattr(sheet['E3'],'value',DETAIL.replace('205,','206,')))
    load_schedule(db,'TEST-revised.xlsx',changed,OPTIONS,True)
    scan = {'type':'app_payload','group_id':54321,'event_id':'TEST-scan',
            'object':{'user_id':42,'app_id':98765,'payload':{
                'v':1,'action':'nav_scan','request_id':'TEST-journey-scan-001',
                'code_data':'LISENOK:NAV:1:'+PREFIX+'f2-stairs-a'}}}
    route = send(scan)
    assert 'Как пройти' in route and 'Кабинет: 206' in route and 'Кабинет: 205' not in route
    count = len(received)
    send(scan)
    assert len(received) == count


def test_exact_bells_override_duration_and_require_all_start_times():
    from app.formatting import format_schedule
    opts={'week_start':OPTIONS['week_start'],'bell_times':{'08:20':'08:55','09:05':'09:40'},'numbering':'pairs'}
    parsed=parse_file('TEST.xlsx',workbook(),opts)
    assert parsed['lessons'][0]['end']=='08:55'
    assert 'Перерыв: 08:55–09:05 (10 мин.)' in format_schedule(parsed['lessons'])
    del opts['bell_times']['09:05']
    with pytest.raises(ValidationError,match='нет окончания'):
        parse_file('TEST.xlsx',workbook(),opts)


def test_schema7_upgrade_preserves_history_then_accepts_unspecified_teacher(tmp_path):
    from pathlib import Path
    from app.db import Database
    root=Path(__file__).resolve().parent.parent
    old=Database(tmp_path/'TEST-old.db')
    with old.connect() as c:
        for f in sorted((root/'migrations').glob('00[1-7]*.sql')):c.executescript(f.read_text(encoding='utf-8'))
    p=parse_file('TEST.xlsx',workbook(),OPTIONS)
    publish(old,preview(old,p,'TEST.xlsx')['id'])
    with old.read() as c:before=snapshot(c)
    old.migrate();old.migrate()
    load_schedule(old,'TEST.json',encoded(payload()),OPTIONS,True)
    with old.read() as c:
        assert not list(c.execute('PRAGMA foreign_key_check'))
        assert len(snapshot(c,1))==len(before)
        assert any(not r['teacher'] for r in snapshot(c))


def test_http_college_upload_autopublishes_and_returns_groups(client):
    r=client.post('/api/import',files={'file':('TEST.xlsx',workbook())},data={'options':json.dumps(OPTIONS),'publish':'true'})
    assert r.status_code==200,r.text
    assert r.json()['publication']['changed'] and len(r.json()['import_info']['groups'])==2
    assert {r['group'] for r in client.get('/api/schedule').json()}=={'ТЕСТ-101','ТЕСТ-202'}
    client.app.state.settings.auto_publish=True
    r=client.post('/api/import',files={'file':('TEST.xlsx',workbook())},data={'options':json.dumps({**OPTIONS,'week_start':'2026-11-30'}),'publish':'false'})
    assert r.status_code==200 and 'publication' not in r.json()


def test_upload_handler_prepared_form_controls_publication_without_network(db):
    from app.api import create_app
    from app.config import Settings
    settings=Settings(db_path=db.path,admin_token='TEST-uploader-secret-'*3,auto_publish=True)
    app=create_app(settings)
    endpoint=next(r.endpoint for r in app.routes if r.path=='/api/import')
    class File:
        filename='TEST.xlsx'
        async def read(self,limit):return workbook()
    class PreparedRequest:
        def __init__(self,publish):self.publish=publish
        async def form(self,**limits):
            assert limits['max_files']==1
            return {'file':File(),'options':json.dumps(OPTIONS),'publish':self.publish}
    def execute(request):
        # All awaits resolve immediately on prepared in-memory form/file
        # doubles. This tests handler logic, not HTTP multipart or middleware.
        coroutine=endpoint(request)
        try:coroutine.send(None)
        except StopIteration as completed:return completed.value
        finally:coroutine.close()
        raise AssertionError('Unexpected external I/O in prepared handler')
    result=execute(PreparedRequest('false'))
    assert 'publication' not in result
    with db.read() as c:assert snapshot(c)==[]
    settings.auto_publish=False
    result=execute(PreparedRequest('true'))
    assert result['publication']['changed'] and len(result['import_info']['groups'])==2
    with pytest.raises(ValidationError,match='режим публикации'):execute(PreparedRequest('invalid'))

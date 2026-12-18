"""Regressions from the 30 November audit. All data is TEST; no VK transport."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from types import SimpleNamespace
import json
import sqlite3
import pytest
from app.access import grant
from app.api import create_app
from app.bot import respond,group_key
from app.config import Settings
from app.content import save,cancel
from app.domain import normalize,Conflict,ValidationError
from app.flow import navigate,state,items
from app.lesson_navigation import choices
from app.navigation import scan
from app.navigation_photo_plan import seed,PREFIX
from app.service import preview,publish,snapshot,rollback_preview,rollback,dispatch_announcements
from app.db import Database

NOW=datetime(2026,11,30,10,tzinfo=ZoneInfo('Europe/Moscow'))
OP='TEST-operation-00000001'

def row(key='TEST-one',room='205',subgroup='',group='TEST-101'):
    return normalize(dict(lesson_id=key,group=group,date='2026-11-30',number=1,start='10:00',end='11:30',subject='TEST subject',teacher='TEST teacher',room=room,subgroup=subgroup))

def put(db,rows):
    return publish(db,preview(db,{'mode':'full','scope':{'groups':['TEST-101','TEST-202'],'from':'2026-11-30','to':'2026-11-30'},'lessons':rows},'TEST-audit.json')['id'])

def setup(db,rows):
    put(db,rows)
    with db.tx() as c:
        seed(c);grant(c,42,'TEST-101','student');respond(c,42,'Начать',now=NOW)

def pick(c,value):
    return respond(c,42,'__ui:'+json.dumps({'cmd':'pick','value':str(value)}),now=NOW)

def announcement(**extra):
    return dict(title='TEST announcement',body='TEST text',audience={'kind':'all','values':[]},publish_at=2000,**extra)

def event(**extra):
    return dict(title='TEST event',body='TEST description',starts_at='2026-12-01T00:30:00+03:00',**extra)

def drive(endpoint,body,**params):
    async def data():return body
    coroutine=endpoint(request=SimpleNamespace(json=data),**params)
    with pytest.raises(StopIteration) as finished:coroutine.send(None)
    return finished.value.value

def test_event_card_has_college_date_time_and_description(db):
    setup(db,[row()])
    with db.tx() as c:
        key=save(c,'events',event())['id']
        respond(c,42,'Мероприятия',now=NOW);text=pick(c,key)
        assert '1 декабря 2026' in text and '00:30' in text and 'TEST description' in text
        # The storage instant is +03, but the renderer must honor the requested college timezone.
        from app.formatting import format_event
        stored=c.execute('SELECT * FROM events WHERE id=?',(key,)).fetchone()
        other=format_event(stored,'UTC')
        assert '30 ноября 2026' in other and '21:30' in other

def test_both_teacher_entries_refuse_ambiguous_rooms(db):
    setup(db,[row('TEST-A','205','TEST A'),row('TEST-B','210','TEST B')])
    with db.tx() as c:
        scan(c,42,PREFIX+'f2-stairs-a')
        navigate(c,42,'teacher',{'name':'TEST teacher'})
        first=respond(c,42,'Маршрут к преподавателю',now=NOW)
        respond(c,42,'К преподавателю',now=NOW)
        second=pick(c,group_key('TEST teacher'))
        assert 'несколько параллельных кабинетов' in first and first==second
        assert 'Как пройти' not in first and state(c,42)[0]!='route'

@pytest.mark.parametrize('cancelled',[False,True])
def test_manual_origin_rechecks_selected_lesson_after_change(db,cancelled):
    rows=[row()];setup(db,rows)
    with db.tx() as c:
        selected=choices(c,42,'2026-11-30')[0]
        navigate(c,42,'route',{'room':'205','target_lesson':selected['key'],'target_day':'2026-11-30'})
        respond(c,42,'Указать точку',now=NOW)
        assert state(c,42)[1]['target_lesson']==selected['key']
    rows[0]['room']='206';put(db,[] if cancelled else rows)
    with db.tx() as c:
        text=pick(c,PREFIX+'f2-stairs-a')
        assert 'вручную' in text
        if cancelled:
            assert 'изменилась или удалена' in text and 'Как пройти' not in text
        else:
            assert 'Кабинет 206' in text and state(c,42)[1]['target_lesson']==selected['key']

@pytest.mark.parametrize('kind,body',[('announcements',announcement()),('events',event())])
def test_create_retry_with_operation_id_returns_existing_record(db,kind,body):
    body={**body,'operation_id':OP}
    with db.tx() as c:first=save(c,kind,body,now=1000)
    with db.tx() as c:
        retried=save(c,kind,body,now=1100)
        assert first['id']==retried['id'] and retried['repeated']
        assert c.execute(f'SELECT COUNT(*) FROM {kind}').fetchone()[0]==1
        with pytest.raises(Conflict):save(c,kind,{**body,'body':'TEST different text'},now=1100)

def test_edit_cancel_scheduled_announcement_never_dispatches_it(db):
    setup(db,[row()])
    with db.tx() as c:
        c.execute('UPDATE users SET allowed=1,notifications=1 WHERE id=42')
        original={**announcement(),'operation_id':OP}
        key=save(c,'announcements',original,now=1000)['id']
        edited=save(c,'announcements',{**announcement(),'body':'TEST updated','expected_revision':1},key,now=1100)
        assert edited['revision']==2
        with pytest.raises(Conflict):cancel(c,'announcements',key,1,now=1200)
        cancel(c,'announcements',key,2,now=1200)
        assert cancel(c,'announcements',key,1,now=1200)['cancelled']
        replay=save(c,'announcements',original,now=1300)
        assert replay['repeated'] and replay['cancelled']
        assert c.execute('SELECT COUNT(*) FROM announcements').fetchone()[0]==1
    dispatch_announcements(db,now=3000)
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM notifications WHERE kind='announcement'").fetchone()[0]==0
        assert items(c,42,'announcements',NOW)==[]

@pytest.mark.parametrize('dispatched',[False,True])
def test_due_or_dispatched_announcement_cannot_be_changed_or_cancelled(db,dispatched):
    with db.tx() as c:
        key=save(c,'announcements',announcement(),now=1000)['id']
        if dispatched:c.execute('UPDATE announcements SET dispatched=1 WHERE id=?',(key,))
        now=1100 if dispatched else 2100
        with pytest.raises(Conflict):save(c,'announcements',{**announcement(),'body':'TEST changed','expected_revision':1},key,now=now)
        with pytest.raises(Conflict):cancel(c,'announcements',key,1,now=now)
        assert not c.execute('SELECT cancelled FROM announcements WHERE id=?',(key,)).fetchone()[0]

def test_event_edit_conflict_and_cancel_hide_old_button(db):
    setup(db,[row()])
    with db.tx() as c:
        key=save(c,'events',event())['id']
        updated={**event(),'body':'TEST changed','expected_revision':1}
        save(c,'events',updated,key)
        assert save(c,'events',updated,key)['repeated']  # lost edit response
        with pytest.raises(Conflict):save(c,'events',{**event(),'body':'TEST second editor','expected_revision':1},key)
        navigate(c,42,'events')
        cancel(c,'events',key,2)
        assert items(c,42,'events',NOW)==[]
        assert 'недоступна' in pick(c,key)

def test_new_content_endpoints_and_pagination_on_disposable_database(db):
    app=create_app(Settings(db_path=db.path,admin_token='TEST-key-'*8))
    def endpoint(path,method):return next(r.endpoint for r in app.routes if getattr(r,'path',None)==path and method in r.methods)
    create=endpoint('/api/events','POST')
    first=drive(create,{**event(),'operation_id':OP})
    assert drive(create,{**event(),'operation_id':OP})['id']==first['id']
    edit=endpoint('/api/events/{key}/edit','POST')
    updated=drive(edit,{**event(),'body':'TEST changed','expected_revision':1},key=first['id'])
    assert updated['revision']==2
    assert drive(endpoint('/api/events/{key}/cancel','POST'),{'expected_revision':2},key=first['id'])['cancelled']
    with db.tx() as c:c.executemany('INSERT INTO groups VALUES(?)',[(f'TEST-{i:04}',) for i in range(1001)])
    get=endpoint('/api/state','GET')
    pages=[get(offset=n,limit=500) for n in (0,500,1000)]
    assert len(pages[0]['groups'])==500 and pages[0]['state_page']['totals']['groups']==1001
    assert pages[0]['state_page']['has_more'] and not pages[-1]['state_page']['has_more']
    assert len({r['name'] for page in pages for r in page['groups']})==1001
    for offset,limit in [(-1,500),(0,0),(0,501)]:
        with pytest.raises(ValidationError):get(offset=offset,limit=limit)

def test_rollback_preview_covers_all_groups_and_blocks_stale_confirmation(db):
    a=row();v1=put(db,[a])['version']
    b=row('TEST-B',room='210',group='TEST-202');v2=put(db,[a,b])['version']
    info=rollback_preview(db,v1)
    assert info['groups']==['TEST-202'] and info['dates']==['2026-11-30']
    assert info['counts']['cancelled']==1 and info['base_version']==v2
    a['room']='206';put(db,[a,b])
    with pytest.raises(Conflict):rollback(db,v1,expected_version=v2)
    with db.read() as c:assert len(snapshot(c))==2
    info=rollback_preview(db,v1)
    assert info['groups']==['TEST-101','TEST-202']
    rollback(db,v1,expected_version=info['base_version'])
    with db.read() as c:
        assert len(snapshot(c))==1 and snapshot(c)[0]['room']=='205'

def test_content_migration_preserves_existing_data_and_creates_backup(tmp_path):
    file=tmp_path/'TEST-old.db'
    migrations=Path(__file__).resolve().parents[1]/'migrations'
    with sqlite3.connect(file) as c:
        for sql in sorted(migrations.glob('*.sql')):
            if sql.name.startswith('009_'):continue
            c.executescript(sql.read_text(encoding='utf-8'))
        c.execute("INSERT INTO events(title,body,starts_at) VALUES('TEST old event','TEST body','2026-12-01T10:00:00+03:00')")
    db=Database(file);db.migrate();db.migrate()
    backups=list((tmp_path/'backups').glob('before-content-v9-*.db'))
    assert len(backups)==1
    with db.read() as c:
        stored=c.execute('SELECT * FROM events').fetchone()
        assert stored['title']=='TEST old event' and stored['revision']==1 and stored['cancelled']==0
    with sqlite3.connect(backups[0]) as c:
        assert c.execute('SELECT title FROM events').fetchone()[0]=='TEST old event'
        assert not c.execute('SELECT 1 FROM schema_migrations WHERE version=9').fetchone()


def test_concurrent_retries_create_only_one_publication(db):
    from concurrent.futures import ThreadPoolExecutor
    body={**event(),'operation_id':OP}
    def create(_):
        with db.tx() as c:return save(c,'events',body)['id']
    with ThreadPoolExecutor(max_workers=2) as workers:ids=list(workers.map(create,range(2)))
    assert ids[0]==ids[1]
    with db.read() as c:assert c.execute('SELECT COUNT(*) FROM events').fetchone()[0]==1


def test_scheduled_announcement_management_endpoints_and_guards(db):
    import time
    app=create_app(Settings(db_path=db.path,admin_token='TEST-key-'*8))
    def endpoint(path,method):return next(r.endpoint for r in app.routes if getattr(r,'path',None)==path and method in r.methods)
    body={**announcement(),'publish_at':time.time()+3600,'operation_id':OP}
    first=drive(endpoint('/api/announcements','POST'),body)
    updated=drive(endpoint('/api/announcements/{key}/edit','POST'),{**body,'body':'TEST updated','expected_revision':1},key=first['id'])
    assert updated['revision']==2
    assert drive(endpoint('/api/announcements/{key}/cancel','POST'),{'expected_revision':2},key=first['id'])['cancelled']
    with pytest.raises(ValidationError):
        drive(endpoint('/api/events/{key}/cancel','POST'),{'bad':True},key=99)
    with pytest.raises(ValidationError):
        drive(endpoint('/api/versions/{version}/rollback','POST'),{},version=1)


@pytest.mark.parametrize('patch',[{'audience':{'kind':'groups','values':[]}},{'audience':{'kind':'roles','values':['admin']}},{'publish_at':float('nan')},{'operation_id':'bad'}])
def test_invalid_announcement_does_not_create_any_record(db,patch):
    with db.tx() as c:
        with pytest.raises(ValidationError):save(c,'announcements',{**announcement(),**patch},now=1000)
        assert c.execute('SELECT COUNT(*) FROM announcements').fetchone()[0]==0

import json
from datetime import datetime
from zoneinfo import ZoneInfo
from app.bot import respond,keyboard_for,payload_text
from app.flow import state,bootstrap
from app.access import grant,issue,secret_context

NOW=datetime(2026,11,24,12,tzinfo=ZoneInfo('Europe/Moscow'))


class Clicker:
    def __init__(self,c):
        self.c=c
    def click(self,label):
        keyboard=keyboard_for(self.c,42,now=NOW)
        action=next(b['action'] for row in keyboard['buttons'] for b in row if b['action']['label']==label)
        return respond(self.c,42,payload_text(self.c,action.get('payload'),action['label']),now=NOW)


def setup(c):
    c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
    grant(c,42,'ТЕСТ-101','student')
    respond(c,42,'Студент',now=NOW)
    return Clicker(c)


def test_whole_registration_schedule_calendar_back_reset_only_buttons(db):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        respond(c,42,'Гость',now=NOW)
        clicker=Clicker(c)
        clicker.click('Начать заново')
        assert len(keyboard_for(c,42)['buttons'])==1
        clicker.click('Начать')
        clicker.click('Студент')
        secret='TEST-only-code-secret-'*3
        code=issue(c,'ТЕСТ-101',secret=secret,now=NOW.timestamp())[0]['code']
        with secret_context(secret):
            assert 'подтверждён' in respond(c,42,code,now=NOW)
        clicker.click('Расписание')
        assert 'занятий нет' in clicker.click('Сегодня')
        clicker.click('Выбрать дату')
        assert state(c,42)[0]=='calendar'
        k=keyboard_for(c,42)
        assert len(k['buttons'])<=10 and all(len(r)<=4 for r in k['buttons'])
        clicker.click('Месяц →')
        clicker.click('1')
        assert state(c,42)[1]['date']=='2026-12-01'
        clicker.click('День →')
        assert state(c,42)[1]['date']=='2026-12-02'
        clicker.click('Назад')
        assert state(c,42)[0]=='calendar'
        clicker.click('Назад')
        assert state(c,42)[0]=='schedule'
        clicker.click('Главное меню')
        clicker.click('Настройки')
        clicker.click('Уведомления выкл')
        assert c.execute('SELECT notifications FROM users WHERE id=42').fetchone()[0]==0
        clicker.click('Начать заново')
        clicker.click('Начать')
        assert state(c,42)[0]=='home'


def test_teacher_rooms_news_navigation_no_typing(db):
    with db.tx() as c:
        clicker=setup(c)
        c.execute("INSERT INTO navigation_nodes(id,label) VALUES('TEST-a','ТЕСТ Вход'),('TEST-b','ТЕСТ Кабинет')")
        c.execute("INSERT INTO classrooms VALUES('ТЕСТ-205','TEST-b')")
        c.execute("INSERT INTO teachers VALUES('ТЕСТ Преподаватель','ТЕСТ-205')")
        c.execute("INSERT INTO navigation_edges VALUES('TEST-a','TEST-b',1,'ТЕСТ Прямо',1,0)")
        c.execute("INSERT INTO qr_codes(code,node_id) VALUES('TEST-point','TEST-a')")
        from app.navigation import scan
        scan(c,42,'TEST-point')
        clicker.click('Найти преподавателя')
        assert 'ТЕСТ-205' in clicker.click('ТЕСТ Преподаватель')
        assert 'ТЕСТ Прямо' in clicker.click('Маршрут к преподавателю')
        clicker.click('Главное меню')
        clicker.click('Навигация')
        clicker.click('Без лестниц')
        assert 'ТЕСТ Прямо' in clicker.click('Кабинет 205')
        clicker.click('Главное меню')
        c.execute('INSERT INTO announcements(title,body,audience,publish_at) VALUES(?,?,?,0)',('ТЕСТ Объявление','ТЕСТ Текст',json.dumps({'kind':'all','values':[]})))
        clicker.click('Объявления')
        assert 'ТЕСТ Текст' in clicker.click('ТЕСТ Объявление')
        clicker.click('Назад')
        assert state(c,42)[0]=='announcements'
        clicker.click('Главное меню')
        c.execute("INSERT INTO events(title,body,starts_at) VALUES('ТЕСТ Событие','ТЕСТ Описание','2026-12-01T12:00:00+03:00')")
        clicker.click('Мероприятия')
        assert 'ТЕСТ Описание' in clicker.click('ТЕСТ Событие')


def test_restricted_announcement_payload_cannot_select_foreign_item(db):
    with db.tx() as c:
        clicker=setup(c)
        c.execute('INSERT INTO announcements(id,title,body,audience,publish_at) VALUES(99,?,?,?,0)',('ТЕСТ Скрыто','ТЕСТ Секрет',json.dumps({'kind':'users','values':[999]})))
        clicker.click('Объявления')
        text=payload_text(c,json.dumps({'action':'ui','cmd':'pick','value':'99'}),'')
        assert 'недоступна' in respond(c,42,text,now=NOW)


def test_start_keyboard_once_on_restart(db):
    with db.tx() as c:
        setup(c)
    bootstrap(db);bootstrap(db)
    with db.read() as c:
        rows=c.execute("SELECT keyboard FROM notifications WHERE dedupe_key LIKE 'button-flow-v2:%'").fetchall()
        assert len(rows)==1
        assert json.loads(rows[0][0])['buttons'][0][0]['action']['label']=='Начать'
        assert json.loads(rows[0][0])['buttons'][0][0]['color']=='positive'

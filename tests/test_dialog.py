import pytest
from app.bot import respond,keyboard_for
from app.access import grant

def labels(k):
    return [b['action']['label'] for row in k['buttons'] for b in row]

def test_first_visit_has_only_role_buttons(db):
    with db.tx() as c:
        assert 'Кто вы' in respond(c,42,'Начать')
        assert labels(keyboard_for(c,42))==['Студент','Преподаватель','Родитель','Гость','Назад']
        assert 'роль' in respond(c,42,'Сегодня')

@pytest.mark.parametrize('role',['Студент','Родитель','Преподаватель'])
def test_role_requires_personal_code_not_group_selection(db,role):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-PRIVATE')")
        answer=respond(c,42,role)
        assert 'код' in answer and 'ТЕСТ-PRIVATE' not in answer
        assert labels(keyboard_for(c,42))==['Как получить код','Назад']
        assert 'ТЕСТ-PRIVATE' not in respond(c,42,'Группа ТЕСТ-PRIVATE')

def test_guest_has_only_public_sections(db):
    with db.tx() as c:
        respond(c,42,'Гость')
        k=labels(keyboard_for(c,42))
        assert 'Навигация' in k and 'Войти по коду' in k
        assert 'Расписание' not in k and 'Изменения расписания' not in k
        assert 'код' in respond(c,42,'Расписание на завтра')

def test_confirmed_member_is_recognized_after_restart(db):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101')")
        grant(c,42,'ТЕСТ-101','student')
        assert 'возвращением' in respond(c,42,'Начать')
        assert 'Расписание' in labels(keyboard_for(c,42))
    db.migrate()
    with db.tx() as c:
        assert 'возвращением' in respond(c,42,'Начать')

def test_user_cannot_switch_assigned_group(db):
    with db.tx() as c:
        c.execute("INSERT INTO groups VALUES('ТЕСТ-101'),('ТЕСТ-202')")
        grant(c,42,'ТЕСТ-101','student')
        respond(c,42,'Начать')
        assert 'ТЕСТ-101' in respond(c,42,'Группа ТЕСТ-202')
        assert c.execute('SELECT group_name FROM subscriptions WHERE user_id=42').fetchone()[0]=='ТЕСТ-101'

"""Synthetic building for the hackathon. Never a real college plan."""
from .navigation import save_point,save_passage

POINTS=[
    ('demo-entry','ДЕМО: вход','1','entrance',None),
    ('demo-hall-1','ДЕМО: холл первого этажа','1','corridor',None),
    ('demo-stairs-1','ДЕМО: лестница, этаж 1','1','stairs',None),
    ('demo-stairs-2','ДЕМО: лестница, этаж 2','2','stairs',None),
    ('demo-lift-1','ДЕМО: лифт, этаж 1','1','elevator',None),
    ('demo-lift-2','ДЕМО: лифт, этаж 2','2','elevator',None),
    ('demo-hall-2','ДЕМО: коридор второго этажа','2','corridor',None),
    ('demo-room-205','ДЕМО: кабинет 205','2','classroom','ДЕМО-205'),
    ('demo-room-210','ДЕМО: кабинет 210','2','classroom','ДЕМО-210')]

PASSAGES=[
    ('demo-entry','demo-hall-1',3,'Пройдите от входа прямо в холл.','Пройдите через холл к выходу.',True),
    ('demo-hall-1','demo-stairs-1',2,'Поверните направо к лестнице.','От лестницы пройдите в холл.',True),
    ('demo-stairs-1','demo-stairs-2',4,'Поднимитесь по лестнице на второй этаж.','Спуститесь по лестнице на первый этаж.',False),
    ('demo-stairs-2','demo-hall-2',2,'От лестницы поверните налево в коридор.','В конце коридора поверните направо к лестнице.',True),
    ('demo-hall-1','demo-lift-1',4,'Пройдите через холл к лифту.','От лифта вернитесь в холл.',True),
    ('demo-lift-1','demo-lift-2',7,'Поднимитесь на лифте на второй этаж.','Спуститесь на лифте на первый этаж.',True),
    ('demo-lift-2','demo-hall-2',3,'Выйдите из лифта и поверните направо в коридор.','От коридора пройдите к лифту.',True),
    ('demo-hall-2','demo-room-205',2,'Пройдите по коридору до кабинета 205. Дверь слева.','От кабинета 205 вернитесь в коридор.',True),
    ('demo-hall-2','demo-room-210',4,'Пройдите по коридору до кабинета 210. Дверь справа.','От кабинета 210 вернитесь в коридор.',True)]


def seed(c):
    c.execute("INSERT INTO app_settings VALUES('navigation_active_set','legacy') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
    for key,label,floor,kind,room in POINTS:
        existing=c.execute('SELECT is_test FROM navigation_nodes WHERE id=?',(key,)).fetchone()
        if existing and not existing['is_test']:
            from .domain import ValidationError
            raise ValidationError('ID демонстрационной точки уже занят реальными данными')
        save_point(c,{'id':key,'label':label,'floor':floor,'kind':kind,'is_test':True,**({'classroom':room} if room else {})})
    for source,target,cost,text,reverse,accessible in PASSAGES:
        save_passage(c,{'source':source,'target':target,'cost':cost,'instruction':text,'reverse_instruction':reverse,'accessible':accessible,'bidirectional':True})
    # Link only the explicitly synthetic fixture classroom to the demo point.
    c.execute("UPDATE classrooms SET node_id='demo-room-205' WHERE name='ТЕСТ-205' AND node_id IS NULL")
    c.execute("INSERT INTO teachers(name,classroom) VALUES('ДЕМО Преподаватель','ДЕМО-205') ON CONFLICT(name) DO UPDATE SET classroom=excluded.classroom")
    c.execute("UPDATE teachers SET classroom='ТЕСТ-205' WHERE name='ТЕСТ Преподаватель А' AND classroom IS NULL AND EXISTS(SELECT 1 FROM classrooms WHERE name='ТЕСТ-205' AND node_id='demo-room-205')")
    return {'test_data':True,'points':len(POINTS),'directed_passages':len(PASSAGES)*2,'start_qr':'demo-entry','destinations':['ДЕМО-205','ДЕМО-210']}

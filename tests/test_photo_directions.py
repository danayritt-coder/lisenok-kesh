import pytest
from app.navigation_photo_plan import seed,PREFIX,build
from app.navigation import route,format_route


@pytest.mark.parametrize('stair,room,turn,side',[
    ('a',101,'направо','справа'),('a',102,'направо','слева'),
    ('a',103,'налево','слева'),('b',105,'направо','справа'),
    ('b',106,'направо','слева'),('a',109,'направо','справа'),
    ('a',110,'направо','слева'),
])
def test_turns_and_door_sides_use_visitor_facing_out_of_stairwell(db,stair,room,turn,side):
    with db.tx() as c:
        seed(c)
        result=route(c,PREFIX+'f1-stairs-'+stair,PREFIX+'room-'+str(room))
        assert 'спиной к двери лестницы' in result['orientation']
        assert result['steps'][0].startswith('Поверните '+turn)
        assert result['steps'][-1]==f'Кабинет {room} — дверь {side}.'
        assert 'Перед началом:' in format_route(result)


def test_opposite_second_floor_stair_qr_produces_opposite_turn_and_door_side(db):
    with db.tx() as c:
        seed(c)
        a=route(c,PREFIX+'f2-stairs-a',PREFIX+'room-205')
        b=route(c,PREFIX+'f2-stairs-b',PREFIX+'room-205')
        assert a['steps'][0].startswith('Поверните налево') and a['steps'][-1].endswith('дверь слева.')
        assert b['steps'][0].startswith('Поверните направо') and b['steps'][-1].endswith('дверь справа.')
        assert all(p['floor']=='2' for p in a['points']+b['points'])


def test_stair_flights_merge_and_orientation_is_reestablished_after_exit(db):
    with db.tx() as c:
        seed(c)
        result=route(c,PREFIX+'f1-stairs-a',PREFIX+'room-305')
        assert result['steps'][0]=='Развернитесь и войдите в дверь лестницы А.'
        assert 'Поднимитесь по лестнице А на 3-й этаж.' in result['steps']
        assert not any('на 2-й этаж' in s for s in result['steps'])
        assert any('На 3-м этаже выйдите в коридор' in s for s in result['steps'])
        assert result['steps'][-1]=='Кабинет 305 — дверь слева.'
        down=route(c,PREFIX+'f3-stairs-a',PREFIX+'room-205')
        assert 'Спуститесь по лестнице А на 2-й этаж.' in down['steps']


def test_same_point_has_no_turn_and_door_projection_does_not_create_backtrack(db):
    with db.tx() as c:
        seed(c)
        same=route(c,PREFIX+'room-101',PREFIX+'room-101')
        assert same['steps']==[] and 'Вы уже' in format_route(same)
        result=route(c,PREFIX+'room-109',PREFIX+'room-101')
        assert PREFIX+'f1-stairs-a' not in result['path']
        assert not any('Развернитесь' in s for s in result['steps'])


def test_all_stair_to_classroom_instructions_avoid_map_jargon_and_invented_distances(db):
    with db.tx() as c:
        seed(c)
        for floor in (1,2,3):
            for stair in ('a','b'):
                for target in (1,2,3):
                    for n in range(1,11):
                        result=route(c,f'{PREFIX}f{floor}-stairs-{stair}',f'{PREFIX}room-{target*100+n}')
                        text=' '.join(result['steps']).lower()
                        for phrase in ('запад','восточ','ориентир','на плане','найдите дверь с условным','метров'):
                            assert phrase not in text
                        assert result['orientation'] and result['steps']


def test_reseeding_closes_old_door_projection_shortcuts(db):
    with db.tx() as c:
        seed(c)
        c.execute("INSERT INTO navigation_edges VALUES(?,?,1,'TEST stale shortcut',1,0)",
                  (PREFIX+'f1-stairs-a',PREFIX+'room-109'))
        seed(c)
        result=route(c,PREFIX+'f1-stairs-a',PREFIX+'room-109')
        assert PREFIX+'f1-left-doors' in result['path']
        assert c.execute('SELECT closed FROM navigation_edges WHERE source=? AND target=?',
                         (PREFIX+'f1-stairs-a',PREFIX+'room-109')).fetchone()[0]==1


def test_directions_follow_rerouted_path_when_staircase_is_closed(db):
    with db.tx() as c:
        seed(c)
        c.execute('UPDATE navigation_edges SET closed=1 WHERE (source=? AND target=?) OR (source=? AND target=?)',
                  (PREFIX+'f1-stairs-a',PREFIX+'f2-stairs-a',PREFIX+'f2-stairs-a',PREFIX+'f1-stairs-a'))
        result=route(c,PREFIX+'f1-stairs-a',PREFIX+'room-205')
        assert PREFIX+'f1-stairs-b' in result['path'] and PREFIX+'f2-stairs-b' in result['path']
        assert 'Поднимитесь по лестнице Б на 2-й этаж.' in result['steps']
        assert 'Поднимитесь по лестнице А на 2-й этаж.' not in result['steps']


def test_photo_viewer_uses_the_same_turn_instructions_as_the_bot(tmp_path):
    import json
    from app.photo_plan_view import export
    export(tmp_path)
    data=json.loads((tmp_path/'plan-data.json').read_text(encoding='utf-8'))
    from app.stair_qr import doorways
    assert data['preview_starts']==[d['code'] for d in doorways()]
    assert len(data['route_previews'])==10*39*2
    assert data['route_previews'][PREFIX+'canteen|'+PREFIX+'canteen|0']['path']==[PREFIX+'canteen']
    assert data['route_previews'][PREFIX+'f2-hall-stairs|'+PREFIX+'room-205|1'] is None
    preview=data['route_previews'][PREFIX+'f1-stairs-a|'+PREFIX+'room-101|0']
    assert preview['steps']==['Поверните направо и идите прямо по коридору.','Кабинет 101 — дверь справа.']
    assert 'спиной к двери лестницы' in preview['orientation']
    assert 'PLAN.route_previews[key]' in (tmp_path/'index.html').read_text(encoding='utf-8')

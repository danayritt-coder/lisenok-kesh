import io
import json
import pytest
from openpyxl import Workbook
from app.domain import compare, normalize, ValidationError, build_candidate
from app.importers import parse_file


@pytest.mark.parametrize('field,value', [('start','10:01'),('end','11:31'),('room','ТЕСТ-310'),('teacher','ТЕСТ Другой'),('subject','ТЕСТ Другой предмет'),('date','2026-11-26'),('number',3),('subgroup','2'),('format','дистанционно'),('group','ТЕСТ-202')])
def test_every_field(lesson, field, value):
    changes = compare([lesson], [{**lesson, field: value}])
    assert len(changes) == 1 and changes[0]['fields'] == [field]


def test_multi_cancel_add(lesson):
    ch = compare([lesson], [{**lesson, 'date':'2026-11-27', 'room':'ТЕСТ-310', 'teacher':'ТЕСТ Б'}])
    assert set(ch[0]['fields']) == {'date','room','teacher'}
    assert compare([lesson], [])[0]['kind'] == 'cancelled'
    assert compare([], [lesson])[0]['kind'] == 'added'


def test_json_and_invalid(full):
    payload = parse_file('test.json', json.dumps(full).encode())
    assert payload['lessons'] == full['lessons']
    for data in [b'{', b'[]', b'{"mode":"full","lessons":[]}']:
        with pytest.raises(ValidationError):
            parse_file('test.json', data)
    with pytest.raises(ValidationError):
        parse_file('test.xls', b'bad')


def xlsx_bytes(lesson, formula=False, formatted=False):
    wb = Workbook(); ws = wb.active; ws.title = 'lessons'
    row = {k:v for k,v in lesson.items() if k != '_anonymous'}
    ws.append(list(row)); ws.append(list(row.values()))
    if formula:
        ws['A2'] = '=1+1'
    if formatted:
        ws['A2'].font = __import__('openpyxl').styles.Font(bold=True)
    out = io.BytesIO(); wb.save(out)
    return out.getvalue()


def test_excel_formatting(lesson, full):
    options = {k:v for k,v in full.items() if k != 'lessons'}
    a = parse_file('test.xlsx', xlsx_bytes(lesson), options)
    b = parse_file('test.xlsx', xlsx_bytes(lesson, formatted=True), options)
    assert compare(a['lessons'], b['lessons']) == []
    with pytest.raises(ValidationError):
        parse_file('test.xlsx', xlsx_bytes(lesson, formula=True), options)
    with pytest.raises(ValidationError):
        parse_file('test.xlsx', b'broken', options)


def test_partial_preserves_and_explicit_delete(lesson):
    second = {**lesson, 'lesson_id':'TEST-2', 'number':3}
    rows, changes, review = build_candidate([lesson,second], {'mode':'partial','lessons':[{**lesson,'room':'ТЕСТ-X'}]})
    assert second in rows and len(changes) == 1 and not review
    rows, changes, _ = build_candidate(rows, {'mode':'partial','lessons':[],'deleted_ids':['TEST-2']})
    assert len(rows) == 1 and changes[0]['kind'] == 'cancelled'


def test_ambiguous_mapping(lesson, full):
    original = normalize({k:v for k,v in lesson.items() if k not in ('lesson_id','_anonymous')})
    changed = normalize({**{k:v for k,v in original.items() if k not in ('lesson_id','_anonymous')}, 'room':'ТЕСТ-X'})
    payload = {**full, 'lessons':[changed]}
    _, changes, review = build_candidate([original], payload)
    assert review and {c['kind'] for c in changes} == {'added','cancelled'}
    rows, changes, review = build_candidate([original], payload, {original['lesson_id']:changed['lesson_id']}, True)
    assert not review and changes[0]['fields'] == ['room'] and rows[0]['lesson_id'] == original['lesson_id']
    _, changes, review = build_candidate(rows, payload)
    assert changes == [] and not review


def test_scope_and_duplicates(lesson, full):
    with pytest.raises(ValidationError):
        build_candidate([], {**full,'lessons':[{**lesson,'date':'2026-12-01'}]})
    with pytest.raises(ValidationError):
        build_candidate([], {**full,'lessons':[lesson,lesson]})
    with pytest.raises(ValidationError):
        normalize({**lesson,'start':'11:30'})


def test_normalization(lesson):
    assert compare([lesson], [normalize({**lesson,'room':'  ТЕСТ-205  ','start':'10:00'})]) == []

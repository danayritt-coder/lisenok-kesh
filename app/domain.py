import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, time

FIELDS = ('group', 'date', 'number', 'start', 'end', 'subject', 'teacher', 'room', 'subgroup', 'format', 'address', 'note', 'room_description', 'pair_number', 'part_number')
REQUIRED = FIELDS[:6]


class ValidationError(ValueError):
    pass


class Conflict(ValidationError):
    pass


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def clean(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split())


def iso_date(value):
    if isinstance(value, datetime):
        value = value.date()
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as e:
        raise ValidationError('Дата должна иметь формат YYYY-MM-DD') from e


def clock(value):
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, time):
        if value.second or value.microsecond or value.tzinfo:
            raise ValidationError('Время должно иметь точность до минуты')
        return value.strftime('%H:%M')
    value = clean(value)
    if not re.fullmatch(r'\d{1,2}:\d{2}', value):
        raise ValidationError('Время должно иметь формат HH:MM')
    try:
        return time.fromisoformat(value.zfill(5)).strftime('%H:%M')
    except ValueError as e:
        raise ValidationError('Недопустимое время') from e


def normalize(row):
    if not isinstance(row, dict) or set(row) - set(FIELDS) - {'lesson_id', '_anonymous'}:
        raise ValidationError('Неизвестные поля занятия')
    if any(isinstance(v, (list, dict, bool)) for k,v in row.items() if k != '_anonymous'):
        raise ValidationError('Поля занятия должны быть скалярными значениями')
    if any(k not in row or row[k] is None or clean(row[k]) == '' for k in REQUIRED):
        raise ValidationError('Не заполнены обязательные поля занятия')
    out = {k: clean(row.get(k, '')) for k in FIELDS}
    if any(len(v) > 200 for v in out.values()):
        raise ValidationError('Поле длиннее 200 символов')
    out['date'] = iso_date(row['date'])
    out['start'], out['end'] = clock(row['start']), clock(row['end'])
    if out['start'] >= out['end']:
        raise ValidationError('Начало должно предшествовать окончанию')
    try:
        n = float(row['number'])
        if not n.is_integer() or not 1 <= n <= 20:
            raise ValueError()
        out['number'] = int(n)
    except (ValueError, TypeError) as e:
        raise ValidationError('Номер пары должен быть целым 1..20') from e
    anonymous = not clean(row.get('lesson_id')) or row.get('_anonymous', False)
    out['lesson_id'] = clean(row.get('lesson_id')) or ('anon:' + hashlib.sha256(dumps(out).encode()).hexdigest()[:24])
    if len(out['lesson_id']) > 128:
        raise ValidationError('lesson_id длиннее 128 символов')
    out['_anonymous'] = bool(anonymous)
    return out


def validate_snapshot(rows):
    ids, slots = set(), set()
    for r in rows:
        if r['lesson_id'] in ids:
            raise ValidationError('Дублирующийся lesson_id')
        ids.add(r['lesson_id'])
        slot = (r['group'], r['date'], r['number'], r['subgroup'])
        if slot in slots:
            raise ValidationError('Два занятия в одной паре/подгруппе')
        slots.add(slot)


def fingerprint(rows):
    return hashlib.sha256(dumps(sorted(rows, key=lambda r: r['lesson_id'])).encode()).hexdigest()


def compare(old, new):
    before = {r['lesson_id']: r for r in old}
    after = {r['lesson_id']: r for r in new}
    result = []
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        fields = [f for f in FIELDS if (a or {}).get(f,'') != (b or {}).get(f,'')]
        if fields:
            result.append({'lesson_id': key, 'kind': 'added' if a is None else 'cancelled' if b is None else 'changed', 'fields': fields, 'before': a, 'after': b})
    return result


def in_scope(row, scope):
    return row['group'] in scope['groups'] and scope['from'] <= row['date'] <= scope['to'] and ('dates' not in scope or row['date'] in scope['dates'])


def build_candidate(old, payload, mapping=None, approved=False):
    mapping = mapping or {}
    if not isinstance(mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k,v in mapping.items()):
        raise ValidationError('mapping должен содержать строковые ID')
    incoming = [dict(r) for r in payload['lessons']]
    validate_snapshot(incoming)
    oldmap = {r['lesson_id']: r for r in old}
    # A previously reviewed anonymous row may have acquired its old ID via mapping.
    # Match exact semantic content before asking for review again on re-upload.
    exact = {}
    for row in old:
        exact.setdefault(tuple(row.get(f,'') for f in FIELDS), []).append(row)
    for row in incoming:
        if row.get('_anonymous'):
            matches = exact.get(tuple(row[f] for f in FIELDS), [])
            if len(matches) == 1:
                row['lesson_id'] = matches[0]['lesson_id']
                row['_anonymous'] = matches[0].get('_anonymous', False)
    validate_snapshot(incoming)
    newmap = {r['lesson_id']: r for r in incoming}
    if len(set(mapping.values())) != len(mapping):
        raise ValidationError('Сопоставление должно быть один-к-одному')
    for old_id, new_id in mapping.items():
        if old_id not in oldmap or new_id not in newmap:
            raise ValidationError('Неизвестный ID в сопоставлении')
        if old_id in newmap and old_id != new_id:
            raise ValidationError('Целевой ID уже существует')
        newmap[new_id]['lesson_id'] = old_id
        newmap[new_id]['_anonymous'] = oldmap[old_id].get('_anonymous', False)
    incoming = list(newmap.values())
    validate_snapshot(incoming)
    if payload['mode'] == 'full':
        if any(not in_scope(r, payload['scope']) for r in incoming):
            raise ValidationError('Занятие вне scope')
        candidate = [r for r in old if not in_scope(r, payload['scope'])] + incoming
    else:
        deleted = set(payload.get('deleted_ids', []))
        if deleted - oldmap.keys():
            raise ValidationError('Удаление неизвестного занятия')
        incoming_ids = {r['lesson_id'] for r in incoming}
        if deleted & incoming_ids:
            raise ValidationError('Одновременно удаление и изменение')
        candidate = [r for r in old if r['lesson_id'] not in deleted | incoming_ids] + incoming
    validate_snapshot(candidate)
    changes = compare(old, candidate)
    # Without source IDs any non-exact delta is reviewed, never guessed.
    review = any((c['before'] or {}).get('_anonymous') or (c['after'] or {}).get('_anonymous') for c in changes)
    return candidate, changes, review and not approved

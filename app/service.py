import json
import time
import uuid
from .domain import build_candidate, compare, fingerprint, dumps, ValidationError, Conflict
from .formatting import message_parts


def current(c):
    return c.execute('SELECT current_version FROM schedules WHERE id=1').fetchone()[0]


def snapshot(c, version=None, *, listed=False):
    version = current(c) if version is None else version
    source = 'listed_lessons' if listed else 'lessons'
    return [json.loads(r[0]) for r in c.execute(f'SELECT data FROM {source} WHERE version_id=? ORDER BY date,lesson_id', (version,))]


def audit(c, actor, action, detail):
    c.execute('INSERT INTO audit_logs(actor,action,detail) VALUES(?,?,?)', (actor, action, dumps(detail)))


def enqueue(c, user_id, key, message, kind='reply', keyboard=None,access_group=None):
    # VK text limit is bounded conservatively; chunk key is stable across retries.
    for i,part in enumerate(message_parts(message)):
        c.execute('INSERT OR IGNORE INTO notifications(user_id,dedupe_key,message,kind,keyboard,access_group) VALUES(?,?,?,?,?,?)',
                  (user_id, f'{key}:{i}', part, kind, dumps(keyboard) if keyboard else None,access_group))


def change_text(changes):
    labels = {'group': 'Группа', 'date': 'Дата', 'number': 'Пара', 'start': 'Начало', 'end': 'Окончание', 'subject': 'Предмет', 'teacher': 'Преподаватель', 'room': 'Кабинет', 'subgroup': 'Подгруппа', 'format': 'Формат', 'address':'Адрес','note':'Примечание','room_description':'Описание кабинета','pair_number':'Номер пары','part_number':'Часть пары'}
    lines = ['🦊 Изменения расписания']
    for ch in changes:
        row = ch['after'] or ch['before']
        period=f"пара {row['pair_number']} · часть {row['part_number']}" if row.get('pair_number') and row.get('part_number') else f"пара {row['number']}"
        lines.append(f"\n{row['group']} · {row['date']} · {period} · {row['subject']}")
        if ch['kind'] in ('added', 'cancelled'):
            lines.append(('Добавлено' if ch['kind'] == 'added' else 'Отменено') + f": {row['start']}–{row['end']}, {row['teacher']}, каб. {row['room']}")
        else:
            for f in ch['fields']:
                lines.append(f"{labels[f]}: {ch['before'].get(f) or '—'} → {ch['after'].get(f) or '—'}")
    return '\n'.join(lines)


def preview(db, payload, filename, actor='admin'):
    with db.tx() as c:
        base = current(c)
        candidate, changes, review = build_candidate(snapshot(c), payload)
        key = str(uuid.uuid4())
        c.execute('INSERT INTO import_jobs(id,base_version,status,source_name,payload) VALUES(?,?,?,?,?)',
                  (key, base, 'preview', filename[:255], dumps(payload)))
        audit(c, actor, 'import.preview', {'job': key, 'changes': len(changes), 'review': review})
        return {'id': key, 'base_version': base, 'changes': changes, 'requires_review': review, 'count': len(candidate),
                'import_info':payload.get('import_info'), 'incomplete_lessons':incomplete_lessons(payload['lessons'])}


def incomplete_lessons(rows):
    """Find omissions in this upload, including lessons identical to the previous version."""
    result = []
    for row in rows:
        missing = [field for field in ('room', 'teacher') if not row.get(field)]
        if missing:
            entry = {field: row.get(field, '') for field in ('group', 'date', 'start', 'end', 'subject', 'subgroup')}
            result.append({**entry, 'missing': missing})
    return sorted(result, key=lambda row: (row['group'], row['date'], row['start'], row['subgroup'], row['subject']))


def write_version(c, old, new, actor):
    changes = compare(old, new)
    base = current(c)
    if not changes:
        return base, False
    version = c.execute('INSERT INTO schedule_versions(parent_id,actor,checksum) VALUES(?,?,?)', (base, actor, fingerprint(new))).lastrowid
    for row in new:
        for table, value in [('groups', row['group']), ('subjects', row['subject']), ('teachers', row['teacher']), ('classrooms', row['room'])]:
            if value:
                c.execute(f'INSERT OR IGNORE INTO {table}(name) VALUES(?)', (value,))
        c.execute('INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?)', (version, row['lesson_id'], row['group'], row['date'], row['subject'], row['teacher'] or None, row['room'] or None, dumps(row)))
    for ch in changes:
        c.execute('INSERT INTO schedule_changes(version_id,lesson_id,data) VALUES(?,?,?)', (version, ch['lesson_id'], dumps(ch)))
    c.execute('UPDATE schedules SET current_version=? WHERE id=1', (version,))
    for user in c.execute('SELECT * FROM users WHERE notifications=1 AND allowed=1').fetchall():
        from .access import can_view,membership
        if not can_view(c,user['id']):
            continue
        member=membership(c,user['id'])
        groups = {r[0] for r in c.execute('SELECT group_name FROM subscriptions WHERE user_id=?', (user['id'],))}
        groups &= {member['group_name']}
        relevant = [ch for ch in changes if any(r and r['group'] in groups for r in (ch['before'], ch['after']))]
        if relevant:
            enqueue(c, user['id'], f'version:{version}:user:{user["id"]}', change_text(relevant), 'schedule',access_group=member['group_name'])
    audit(c, actor, 'schedule.publish', {'version': version, 'changes': len(changes)})
    return version, True


def publish(db, job_id, mapping=None, approve_ambiguous=False, actor='admin'):
    with db.tx() as c:
        job = c.execute('SELECT * FROM import_jobs WHERE id=?', (job_id,)).fetchone()
        if not job:
            raise ValidationError('Импорт не найден')
        if job['status'] in ('published', 'noop'):
            return {'version': job['result_version'], 'changed': False, 'already_published': True}
        if job['base_version'] != current(c):
            raise Conflict('Предпросмотр устарел: повторите импорт на актуальной версии')
        payload = json.loads(job['payload'])
        old = snapshot(c)
        new, changes, review = build_candidate(old, payload, mapping, approve_ambiguous)
        if review:
            raise Conflict('Требуется проверка: задайте mapping или явно подтвердите добавления/отмены')
        for group in payload.get('scope',{}).get('groups',[]):
            c.execute('INSERT OR IGNORE INTO groups(name) VALUES(?)',(group,))
        version, changed = write_version(c, old, new, actor)
        c.execute('UPDATE import_jobs SET status=?,result_version=? WHERE id=?', ('published' if changed else 'noop', version, job_id))
        audit(c, actor, 'import.publish', {'job': job_id, 'mapping': mapping or {}, 'approved': approve_ambiguous})
        return {'version': version, 'changed': changed}


def rollback_preview(db, version):
    with db.read() as c:
        if not c.execute('SELECT 1 FROM schedule_versions WHERE id=?',(version,)).fetchone():
            raise ValidationError('Версия не найдена')
        changes=compare(snapshot(c),snapshot(c,version))
        affected=[row for ch in changes for row in (ch['before'],ch['after']) if row]
        return {'target_version':version,'base_version':current(c),'changes':changes,
                'groups':sorted({r['group'] for r in affected}),'dates':sorted({r['date'] for r in affected}),
                'counts':{kind:sum(ch['kind']==kind for ch in changes) for kind in ('added','changed','cancelled')}}


def rollback(db, version, actor='admin',expected_version=None):
    with db.tx() as c:
        if expected_version is not None and current(c)!=expected_version:
            raise Conflict('Расписание изменилось после проверки отката. Сначала проверьте восстановление заново.')
        if not c.execute('SELECT 1 FROM schedule_versions WHERE id=?', (version,)).fetchone():
            raise ValidationError('Версия не найдена')
        new_version, changed = write_version(c, snapshot(c), snapshot(c, version), actor)
        audit(c, actor, 'schedule.rollback', {'target': version, 'version': new_version})
        return {'version': new_version, 'changed': changed}


def dispatch_announcements(db, now=None):
    now = time.time() if now is None else now
    with db.tx() as c:
        for item in c.execute('SELECT * FROM announcements WHERE cancelled=0 AND dispatched=0 AND publish_at<=?', (now,)).fetchall():
            audience = json.loads(item['audience'])
            for user in c.execute('SELECT * FROM users WHERE allowed=1 AND notifications=1').fetchall():
                groups = {r[0] for r in c.execute('SELECT group_name FROM subscriptions WHERE user_id=?', (user['id'],))}
                kind = audience['kind']
                from .access import can_view,membership
                if kind in ('groups','roles') and not can_view(c,user['id']):
                    continue
                match = kind == 'all' or kind == 'roles' and user['role'] in audience['values'] or kind == 'users' and user['id'] in audience['values'] or kind == 'groups' and bool(groups & set(audience['values']))
                if match:
                    member=membership(c,user['id'])
                    enqueue(c, user['id'], f'announcement:{item["id"]}:{user["id"]}', item['title'] + '\n' + item['body'], 'announcement',access_group=member['group_name'] if kind in ('groups','roles') and member else None)
            c.execute('UPDATE announcements SET dispatched=1 WHERE id=?', (item['id'],))

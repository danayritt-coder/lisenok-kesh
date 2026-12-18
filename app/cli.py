import argparse
import json
import sqlite3
from pathlib import Path
from openpyxl import Workbook
from .config import Settings
from .db import Database
from .domain import FIELDS, dumps
from .service import audit, preview, publish
from .importers import parse_file


def fixtures(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    row = {'lesson_id': 'TEST-lesson-001', 'group': 'ТЕСТ-101', 'date': '2026-11-25', 'number': 2, 'start': '10:00', 'end': '11:30', 'subject': 'ТЕСТ Информатика', 'teacher': 'ТЕСТ Преподаватель А', 'room': 'ТЕСТ-205', 'subgroup': '', 'format': 'очно'}
    obj = {'test_data': True, 'mode': 'full', 'scope': {'groups': ['ТЕСТ-101'], 'from': '2026-11-23', 'to': '2026-11-29'}, 'lessons': [row]}
    (path / 'TEST-week.json').write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    changed = {**row, 'start': '10:01', 'room': 'ТЕСТ-310'}
    (path / 'TEST-partial.json').write_text(json.dumps({'test_data': True, 'mode': 'partial', 'lessons': [changed]}, ensure_ascii=False, indent=2), encoding='utf-8')
    wb = Workbook()
    ws = wb.active
    ws.title = 'lessons'
    headers = ['lesson_id', *FIELDS]
    ws.append(headers)
    ws.append([row[k] for k in headers])
    for cell in ws[1]:
        cell.font = __import__('openpyxl').styles.Font(bold=True, color='FFFFFF')
        cell.fill = __import__('openpyxl').styles.PatternFill('solid', fgColor='B94711')
    ws.freeze_panes = 'A2'
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 24
    wb.save(path / 'TEST-week.xlsx')
    (path / 'TEST-xlsx-options.json').write_text(json.dumps({k: v for k, v in obj.items() if k != 'lessons'}, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['migrate', 'fixtures', 'seed-test', 'import', 'backup', 'restore', 'verify-group'])
    p.add_argument('--path')
    p.add_argument('--options')
    p.add_argument('--publish', action='store_true')
    p.add_argument('--user', type=int)
    p.add_argument('--group')
    args = p.parse_args()
    settings = Settings()
    db = Database(settings.db_path)
    if args.command == 'fixtures':
        fixtures(args.path or 'fixtures')
        return
    if args.command == 'restore':
        if not args.path:
            p.error('--path required')
        if Path(db.path).exists():
            p.error('Restore only into a new DB_PATH; stop app and worker first')
        with sqlite3.connect(args.path) as source, sqlite3.connect(db.path) as target:
            if source.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                p.error('Backup integrity check failed')
            source.backup(target)
        return
    db.migrate()
    if args.command == 'backup':
        if not args.path or Path(args.path).exists() or Path(args.path).resolve() == Path(db.path).resolve():
            p.error('--path must name a new backup file')
        with db.read() as source, sqlite3.connect(args.path) as target:
            source.backup(target)
        print('Backup written:', args.path)
    elif args.command == 'seed-test':
        with db.tx() as c:
            for name in ('ТЕСТ-101', 'ТЕСТ-202'):
                c.execute('INSERT OR IGNORE INTO groups VALUES(?)', (name,))
            for key, label in [('test-entry', 'ТЕСТ Вход'), ('test-room', 'ТЕСТ Кабинет 205')]:
                c.execute('INSERT OR IGNORE INTO navigation_nodes(id,label,is_test) VALUES(?,?,1)', (key, label))
            c.execute("INSERT OR IGNORE INTO classrooms VALUES('ТЕСТ-205','test-room')")
            c.execute("INSERT OR IGNORE INTO qr_codes(code,node_id) VALUES('test-entry','test-entry')")
            c.execute("INSERT OR IGNORE INTO navigation_edges VALUES('test-entry','test-room',10,'ТЕСТ Пройдите прямо до кабинета 205',1,0)")
            c.execute("INSERT OR IGNORE INTO navigation_edges VALUES('test-room','test-entry',10,'ТЕСТ Вернитесь ко входу',1,0)")
            audit(c, 'cli', 'seed.test', {})
        print('Synthetic TEST catalogs only. No real college data.')
    elif args.command == 'import':
        if not args.path:
            p.error('--path required')
        options = json.loads(Path(args.options).read_text(encoding='utf-8')) if args.options else {}
        result = preview(db, parse_file(args.path, Path(args.path).read_bytes(), options), Path(args.path).name, 'cli')
        print(dumps(result))
        if args.publish:
            print(dumps(publish(db, result['id'], actor='cli')))
    elif args.command == 'verify-group':
        if not args.user or not args.group:
            p.error('--user and --group required; verify against an authorized roster first')
        with db.tx() as c:
            sub = c.execute('SELECT 1 FROM subscriptions WHERE user_id=? AND group_name=?', (args.user, args.group)).fetchone()
            if not sub:
                p.error('User must already be subscribed to this group')
            from .access import grant
            role=c.execute('SELECT role FROM users WHERE id=?',(args.user,)).fetchone()[0]
            grant(c,args.user,args.group,role)
            audit(c, 'cli', 'group.verify', {'user': args.user, 'group': args.group})


if __name__ == '__main__':
    main()

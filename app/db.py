import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class Database:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self):
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=30000')
        return c

    def migrate(self):
        existing=Path(self.path).is_file()
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            if not c.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone():
                sql = (Path(__file__).parent.parent / 'migrations/001.sql').read_text(encoding='utf-8')
                c.executescript('BEGIN IMMEDIATE;\n' + sql + '\nCOMMIT;')
            for number, filename in [(2,'002_longpoll.sql'),(3,'003_dialog.sql'),(4,'004_views.sql'),(5,'005_access.sql'),(6,'006_navigation.sql'),(7,'007_profile.sql'),(8,'008_optional_lesson_fields.sql'),(9,'009_content_management.sql'),(10,'010_college.sql')]:
                if not c.execute('SELECT 1 FROM schema_migrations WHERE version=?',(number,)).fetchone():
                    if number==9 and existing:
                        folder=Path(self.path).parent/'backups'
                        folder.mkdir(exist_ok=True)
                        with sqlite3.connect(folder/f'before-content-v9-{time.time_ns()}.db') as backup:
                            c.backup(backup)
                    sql = (Path(__file__).parent.parent / 'migrations' / filename).read_text(encoding='utf-8')
                    c.executescript('BEGIN IMMEDIATE;\n' + sql + '\nCOMMIT;')
        c.close()

    @contextmanager
    def tx(self):
        c = self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @contextmanager
    def read(self):
        c = self.connect()
        try:
            c.execute('BEGIN')
            yield c
        finally:
            c.rollback()
            c.close()

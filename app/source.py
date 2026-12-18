"""Configurable folder source: mount a college-controlled export folder.

Producers must atomically rename fully written files into place.
No guessed college URL, credentials, or Excel structure is embedded.
"""
import argparse
import hashlib
import json
import logging
import time
from pathlib import Path
from .config import Settings
from .db import Database
from .importers import MAX_BYTES
from .service import audit
from .schedule_loader import load_schedule


def poll_folder(db, directory, options=None, auto_publish=False):
    root = Path(directory).resolve(strict=True)
    results = []
    for path in sorted(root.iterdir()):
        if not path.is_file() or path.suffix.lower() not in ('.json', '.xlsx') or path.is_symlink():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or path.stat().st_size > MAX_BYTES:
            continue
        data = path.read_bytes()
        checksum = hashlib.sha256(data+json.dumps(options or {},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with db.read() as c:
            receipt = c.execute('SELECT f.checksum,j.status FROM source_files f JOIN import_jobs j ON j.id=f.job_id WHERE f.path=?', (str(resolved),)).fetchone()
            if receipt and receipt[0] == checksum:
                # A previously reviewed file can be promoted when automatic
                # publication is enabled; published receipts stay idempotent.
                if not auto_publish or receipt['status'] in ('published','noop'):
                    continue
        try:
            result = load_schedule(db,path.name,data,options,auto_publish,'folder-source')
            with db.tx() as c:
                c.execute('INSERT INTO source_files VALUES(?,?,?) ON CONFLICT(path) DO UPDATE SET checksum=excluded.checksum,job_id=excluded.job_id', (str(resolved), checksum, result['id']))
            results.append(result)
        except ValueError as e:
            with db.tx() as c:
                audit(c, 'folder-source', 'import.failed', {'file': path.name, 'error': str(e)})
            logging.warning('Rejected source file: %s', path.name)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', required=True)
    parser.add_argument('--options', help='Path to JSON options (keep outside watched directory)')
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    settings = Settings()
    db = Database(settings.db_path)
    db.migrate()
    options = json.loads(Path(args.options).read_text(encoding='utf-8')) if args.options else {}
    while True:
        poll_folder(db, args.directory, options, settings.auto_publish)
        if args.once:
            break
        time.sleep(15)


if __name__ == '__main__':
    main()

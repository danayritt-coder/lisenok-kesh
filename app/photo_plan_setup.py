"""Activate teaching plan after backing up the database; no VK calls/messages."""
import os
import io
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .config import Settings
from .local import load_env
from .db import Database
from .navigation_photo_plan import seed
from .navigation import qr_pack, configured_qr_base_url
from .miniapp import app_id


def main():
    root=Path(__file__).resolve().parent.parent
    os.chdir(root);load_env(root/'.env');settings=Settings()
    path=Path(settings.db_path)
    if path.exists():
        backup=root/'backups'/('before-photo-plan-'+datetime.now(ZoneInfo(settings.timezone)).strftime('%Y%m%d-%H%M%S-%f')+'.db')
        backup.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
            source.backup(target)
        print('Резервная копия базы сохранена:', backup, flush=True)
    db=Database(path);db.migrate()
    with db.tx() as c:result=seed(c)
    if settings.vk_group_id<=0:
        print(result['notice'],flush=True)
        print('Схема активирована. Для QR настройте VK_GROUP_ID сообщества и повторите загрузку схемы.',flush=True)
        return
    with db.read() as c:
        bundle=qr_pack(c,settings.vk_group_id,True,configured_qr_base_url(c,settings),app_id(c,settings))
    output=root/'photo-plan-qr';output.mkdir(exist_ok=True)
    # The archive is generated only by qr_pack and has safe fixed/hash filenames.
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        for name in archive.namelist():
            if Path(name).name!=name:raise ValueError('Неверное имя файла QR')
            (output/name).write_bytes(archive.read(name))
    print(result['notice'],flush=True)
    print('Учебных точек:',result['points'],'; направленных переходов:',result['directed_passages'],flush=True)
    print('QR для этой схемы:',output/'PRINT.html',flush=True)
    print('Перезапустите START-VK.cmd. Мини-приложение заново загружать не требуется.',flush=True)


if __name__=='__main__':main()

import logging
import time
import json
from .config import Settings
from .db import Database
from .service import dispatch_announcements
from .vk import VKTransport, DeliveryError


def repair_keyboard_errors(db,settings):
    """Rebuild only unsent replies rejected with 911; preserve their identities.

    This does not send, recreate, or mark any message delivered. The normal
    worker still checks current access before sending the repaired reply.
    """
    from .bot import keyboard_for
    from .vk import keyboard_fits_rows
    count=0
    with db.tx() as c:
        rows=c.execute("SELECT id,user_id FROM notifications WHERE kind='reply' AND last_error='911' AND status IN ('pending','dead')").fetchall()
        for row in rows:
            keyboard=keyboard_for(c,row['user_id'],timezone=settings.timezone,settings=settings)
            if not keyboard_fits_rows(keyboard):continue
            c.execute("UPDATE notifications SET keyboard=?,status='pending',attempts=0,available_at=0,lease_until=0,last_error=NULL WHERE id=?",
                      (json.dumps(keyboard,ensure_ascii=False,separators=(',',':')),row['id']))
            count+=1
    return count


def deliver_one(db, transport, now=None):
    now = time.time() if now is None else now
    with db.tx() as c:
        row = c.execute("SELECT n.* FROM notifications n WHERE (n.status='pending' AND n.available_at<=?) OR (n.status='sending' AND n.lease_until<=?) ORDER BY n.id LIMIT 1", (now, now)).fetchone()
        if not row:
            return False
        user = c.execute('SELECT * FROM users WHERE id=?', (row['user_id'],)).fetchone()
        from .access import can_view
        if (row['access_group'] is not None and not can_view(c,row['user_id'],row['access_group'])) or (row['kind']=='schedule' and not can_view(c,row['user_id'])):
            c.execute("UPDATE notifications SET status='cancelled' WHERE id=?",(row['id'],))
            return True
        if not user['allowed'] or row['kind'] != 'reply' and not user['notifications']:
            c.execute("UPDATE notifications SET status='cancelled' WHERE id=?", (row['id'],))
            return True
        c.execute("UPDATE notifications SET status='sending',lease_until=?,attempts=attempts+1 WHERE id=?", (now+60, row['id']))
    try:
        # Unique, positive int32 ID persisted as outbox PK. Fail closed at capacity.
        if row['id'] >= 2147483647:
            raise DeliveryError('random_id_capacity', permanent=True)
        transport.send(row['user_id'], row['message'], row['id'], row['keyboard'])
    except DeliveryError as e:
        attempts = row['attempts'] + 1
        with db.tx() as c:
            c.execute('UPDATE notifications SET status=?,available_at=?,lease_until=0,last_error=? WHERE id=?',
                      ('dead' if e.permanent or attempts >= 10 else 'pending', now + min(3600, 2 ** attempts * 5), e.code, row['id']))
            if e.blocked:
                c.execute('UPDATE users SET allowed=0 WHERE id=?', (row['user_id'],))
    else:
        with db.tx() as c:
            c.execute("UPDATE notifications SET status='sent',sent_at=?,lease_until=0,last_error=NULL WHERE id=?", (now, row['id']))
    return True


def main():
    settings = Settings().validate()
    db = Database(settings.db_path)
    db.migrate()
    transport = VKTransport(settings)
    logging.basicConfig(level=logging.INFO)
    if not settings.vk_token:
        raise SystemExit('Set VK_TOKEN before starting worker. No fake delivery is performed.')
    repaired=repair_keyboard_errors(db,settings)
    if repaired:logging.info('Rebuilt keyboards for %s unsent replies previously rejected with 911',repaired)
    while True:
        try:
            dispatch_announcements(db)
            sent = deliver_one(db, transport)
            time.sleep(0.4 if sent else 2)  # one worker, <=2.5 requests/s
        except Exception:
            logging.error('Worker cycle failed; inspect database health (secrets omitted)')
            time.sleep(5)


if __name__ == '__main__':
    main()

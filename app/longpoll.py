"""VK Bots Long Poll: outbound HTTPS only, no public callback required."""
import hashlib
import json
import logging
import time
from urllib.parse import urlparse
import httpx
from fastapi import HTTPException
from .config import Settings
from .db import Database
from .domain import dumps
from .events import process_event
from .service import audit
from .vk import DeliveryError


def vk_call(settings, method, client, **params):
    try:
        response = client.post('https://api.vk.com/method/' + method,
                               data={'access_token': settings.vk_token, 'v': settings.vk_version, **params}, timeout=20)
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as e:
        raise DeliveryError('vk_connection_error') from e
    if not isinstance(result, dict):
        raise DeliveryError('invalid_vk_response')
    if 'error' in result:
        code = result['error'].get('error_code', 0)
        raise DeliveryError(code, permanent=code in (5,7,15,100,200))
    if 'response' not in result:
        raise DeliveryError('missing_vk_response')
    return result['response']


def discover_group(settings, client):
    result = vk_call(settings, 'groups.getById', client)
    groups = result.get('groups', []) if isinstance(result, dict) else result
    if not isinstance(groups, list) or len(groups) != 1 or type(groups[0].get('id')) is not int or groups[0]['id'] <= 0:
        raise DeliveryError('set_VK_GROUP_ID_manually', permanent=True)
    return groups[0]['id']


def validate_server(server):
    p = urlparse(str(server))
    host = p.hostname or ''
    if p.scheme != 'https' or not any(host == d or host.endswith('.' + d) for d in ('vk.com','vk.ru','vk.me')) or p.username or p.password or p.port not in (None,443) or p.fragment or p.query:
        raise DeliveryError('untrusted_longpoll_server', permanent=True)
    return server


class LongPoll:
    def __init__(self, db, settings, client):
        self.db, self.settings, self.client = db, settings, client
        self.state_key = f'vk-longpoll:{settings.vk_group_id}'
        with db.read() as c:
            row = c.execute('SELECT data FROM transport_state WHERE key=?', (self.state_key,)).fetchone()
            self.state = json.loads(row[0]) if row else None

    def checkpoint(self):
        with self.db.tx() as c:
            if self.state is None:
                c.execute('DELETE FROM transport_state WHERE key=?', (self.state_key,))
            else:
                c.execute('INSERT INTO transport_state VALUES(?,?) ON CONFLICT(key) DO UPDATE SET data=excluded.data', (self.state_key,dumps(self.state)))

    def step(self):
        if self.state is None:
            data = vk_call(self.settings, 'groups.getLongPollServer', self.client, group_id=self.settings.vk_group_id)
            if not isinstance(data, dict) or not all(data.get(k) is not None for k in ('server','key','ts')):
                raise DeliveryError('invalid_longpoll_settings')
            validate_server(data['server'])
            self.state = {k: data[k] for k in ('server','key','ts')}
            self.checkpoint()
        server = validate_server(self.state['server'])
        try:
            response = self.client.get(server, params={'act':'a_check','key':self.state['key'],'ts':self.state['ts'],'wait':25}, timeout=35)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as e:
            raise DeliveryError('longpoll_connection_error') from e
        if not isinstance(data, dict):
            raise DeliveryError('invalid_longpoll_batch')
        failed = data.get('failed')
        if failed == 1 and 'ts' in data:
            self.state['ts'] = data['ts']
            self.checkpoint()
            with self.db.tx() as c:
                audit(c, 'longpoll', 'cursor.resync', {'reason':'provider_ts_expired'})
            return 0
        if failed in (2,3):
            self.state = None
            self.checkpoint()
            with self.db.tx() as c:
                audit(c, 'longpoll', 'connection.reset', {'reason': int(failed)})
            return 0
        if failed or 'ts' not in data or not isinstance(data.get('updates'), list):
            raise DeliveryError('invalid_longpoll_batch')
        count = 0
        for update in data['updates']:
            if not isinstance(update, dict) or update.get('group_id') != self.settings.vk_group_id:
                continue
            update = dict(update)
            if not update.get('event_id'):
                update['event_id'] = 'lp:' + hashlib.sha256(dumps(update).encode()).hexdigest()
            try:
                process_event(self.db, self.settings, update)
                count += 1
            except HTTPException:
                with self.db.tx() as c:
                    audit(c, 'longpoll', 'event.rejected', {'type':str(update.get('type',''))[:80]})
        # Checkpoint after processing: interrupted batches replay into deduped events.
        self.state['ts'] = data['ts']
        self.checkpoint()
        return count


def main():
    settings = Settings()
    if not settings.vk_token or not settings.vk_group_id:
        raise SystemExit('VK_TOKEN and VK_GROUP_ID required')
    db = Database(settings.db_path)
    db.migrate()
    logging.basicConfig(level=logging.INFO)
    with httpx.Client(follow_redirects=False) as client:
        poll = LongPoll(db, settings, client)
        print('Long Poll started. Waiting for community messages.',flush=True)
        while True:
            try:
                poll.step()
            except DeliveryError as e:
                logging.warning('VK Long Poll: %s', e.code)
                if e.permanent:
                    raise SystemExit('Check VK key, permissions and Long Poll settings')
                time.sleep(5)
            except Exception:
                logging.error('Long Poll cycle failed; event cursor retained')
                time.sleep(5)


if __name__ == '__main__':
    main()

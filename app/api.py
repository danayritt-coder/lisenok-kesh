import hmac
import io
import json
import re
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from .config import Settings
from .db import Database
from .domain import ValidationError, Conflict, dumps, clean
from .importers import parse_file, MAX_BYTES
from .service import preview, publish, rollback, snapshot, current, audit, enqueue
from .bot import respond, keyboard
from .navigation import route
from .events import process_event


def create_app(settings=None):
    settings = (settings or Settings()).validate()
    db = Database(settings.db_path)
    db.migrate()
    app = FastAPI(title='Лисёнок КЭШ', version='1.0.0')
    app.mount('/art', StaticFiles(directory=Path(__file__).parent / 'static/art'), name='admin-art')
    app.state.db, app.state.settings = db, settings

    @app.exception_handler(ValidationError)
    async def validation_error(request, exc):
        return JSONResponse({'error': str(exc)}, status_code=409 if isinstance(exc, Conflict) else 422)

    @app.exception_handler(json.JSONDecodeError)
    async def invalid_json(request, exc):
        return JSONResponse({'error': 'Некорректный JSON запроса'}, status_code=422)

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request, exc):
        return JSONResponse({'error': 'Нарушено ограничение данных; проверьте ссылки и уникальность'}, status_code=422)

    def rate(key, limit, seconds=60):
        now = time.time()
        with db.tx() as c:
            r = c.execute('SELECT * FROM rate_limits WHERE key=?', (key,)).fetchone()
            if not r or now-r['window'] >= seconds:
                c.execute('INSERT OR REPLACE INTO rate_limits VALUES(?,?,1)', (key, now))
            elif r['count'] >= limit:
                raise HTTPException(429, 'Слишком много запросов')
            else:
                c.execute('UPDATE rate_limits SET count=count+1 WHERE key=?', (key,))

    @app.middleware('http')
    async def limits(request, call_next):
        # ASGI stream bound also protects chunked uploads, not just Content-Length.
        total = 0
        chunks = []
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_BYTES + 65536:
                return JSONResponse({'error': 'Запрос слишком большой'}, status_code=413)
            chunks.append(chunk)
        request._body = b''.join(chunks)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        if 'Content-Security-Policy' not in response.headers:
            response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'"
        return response

    def admin(request: Request):
        rate('admin-ip:' + (request.client.host if request.client else 'local'), 120)
        token = request.headers.get('Authorization', '')
        if not hmac.compare_digest(token.encode(), ('Bearer ' + settings.admin_token).encode()):
            raise HTTPException(401, 'Требуется административный ключ')
        return 'admin'

    @app.get('/health')
    def health():
        with db.read() as c:
            c.execute('SELECT 1').fetchone()
        return {'status': 'ok'}

    @app.get('/', response_class=HTMLResponse)
    def panel():
        return (Path(__file__).parent / 'static/index.html').read_text(encoding='utf-8')

    @app.get('/admin.js')
    def script():
        return Response((Path(__file__).parent / 'static/admin.js').read_text(encoding='utf-8'), media_type='application/javascript')

    @app.get('/admin.css')
    def css():
        return Response((Path(__file__).parent / 'static/admin.css').read_text(encoding='utf-8'), media_type='text/css')

    @app.get('/admin-forms.js')
    def admin_forms_script():
        return Response((Path(__file__).parent/'static/admin-forms.js').read_text(encoding='utf-8'),media_type='application/javascript')

    @app.get('/navigation.js')
    def navigation_script():
        return Response((Path(__file__).parent/'static/navigation.js').read_text(encoding='utf-8'),media_type='application/javascript')

    @app.get('/profile-admin.js')
    def profile_script():
        return Response((Path(__file__).parent/'static/profile-admin.js').read_text(encoding='utf-8'),media_type='application/javascript')

    @app.post('/api/import', dependencies=[Depends(admin)])
    async def import_file(request: Request):
        form = await request.form(max_files=1, max_fields=3, max_part_size=MAX_BYTES)
        file = form.get('file')
        if not file or not hasattr(file, 'read'):
            raise ValidationError('Выберите файл')
        try:
            options = json.loads(str(form.get('options', '{}')))
        except ValueError as e:
            raise ValidationError('Некорректные параметры JSON') from e
        if not isinstance(options, dict):
            raise ValidationError('options должен быть объектом')
        requested_publish=form.get('publish')
        if requested_publish not in (None,'true','false'):
            raise ValidationError('Неверный режим публикации')
        auto_publish=settings.auto_publish if requested_publish is None else requested_publish=='true'
        data = await file.read(MAX_BYTES+1)
        try:
            from .schedule_loader import load_schedule
            result=load_schedule(db,file.filename or '',data,options,auto_publish)
        except ValidationError as e:
            with db.tx() as c:
                audit(c, 'admin', 'import.failed', {'filename': file.filename, 'error': str(e)})
            raise
        return result

    @app.post('/api/import/{job_id}/publish', dependencies=[Depends(admin)])
    async def publish_import(job_id: str, request: Request):
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get('mapping', {}), dict) or type(body.get('approve_ambiguous', False)) is not bool:
            raise ValidationError('Неверные параметры публикации')
        return publish(db, job_id, body.get('mapping'), body.get('approve_ambiguous', False))

    @app.post('/api/versions/{version}/rollback', dependencies=[Depends(admin)])
    async def restore(version: int,request: Request):
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'expected_version'} or type(body['expected_version']) is not int:
            raise ValidationError('Сначала проверьте, какие группы и даты затронет восстановление')
        return rollback(db, version,expected_version=body['expected_version'])

    @app.get('/api/versions/{version}/rollback-preview',dependencies=[Depends(admin)])
    def preview_restore(version: int):
        from .service import rollback_preview
        return rollback_preview(db,version)

    @app.get('/api/state', dependencies=[Depends(admin)])
    def state(offset: int=0,limit: int=500):
        if type(offset) is not int or type(limit) is not int or offset<0 or not 1<=limit<=500:
            raise ValidationError('Неверная страница данных')
        with db.read() as c:
            tables = ['groups', 'teachers', 'classrooms', 'users', 'subscriptions', 'schedule_versions', 'import_jobs', 'announcements', 'events', 'navigation_nodes', 'navigation_edges', 'qr_codes']
            order={'groups':'name','teachers':'name','classrooms':'name','users':'id','subscriptions':'user_id,group_name',
                   'schedule_versions':'id DESC','import_jobs':'created_at DESC,id DESC','announcements':'id DESC','events':'id DESC',
                   'navigation_nodes':'id','navigation_edges':'source,target','qr_codes':'code','memberships':'user_id',
                   'student_profiles':'user_id','access_invites':'created_at DESC,id DESC'}
            sources={'groups':'listed_groups','teachers':'listed_teachers'}
            out = {table: [dict(r) for r in c.execute(f'SELECT * FROM {sources.get(table,table)} ORDER BY {order[table]} LIMIT ? OFFSET ?',(limit,offset))] for table in tables}
            for r in out['import_jobs']:
                r.pop('payload', None)
            out.update(current_version=current(c), lessons=snapshot(c, listed=True) if offset==0 else [], notifications=[dict(r) for r in c.execute('SELECT id,user_id,status,attempts,last_error,kind FROM notifications ORDER BY id DESC LIMIT 100')], audit_logs=[dict(r) for r in c.execute('SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100')], changes=[json.loads(r[0]) for r in c.execute('SELECT data FROM schedule_changes ORDER BY id DESC LIMIT 100')])
            out['college_timezone'] = settings.timezone
            out['stats'] = {t: c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ['users', 'schedule_versions', 'notifications', 'import_jobs']}
            out['memberships']=[dict(r) for r in c.execute('SELECT * FROM memberships ORDER BY user_id LIMIT ? OFFSET ?',(limit,offset))]
            out['student_profiles']=[dict(r) for r in c.execute('SELECT * FROM student_profiles ORDER BY user_id LIMIT ? OFFSET ?',(limit,offset))]
            out['access_invites']=[dict(r) for r in c.execute('SELECT id,group_name,role,target_vk_id,label,expires_at,used_by,used_at,revoked FROM access_invites ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?',(limit,offset))]
            totals={table:c.execute(f'SELECT COUNT(*) FROM {sources.get(table,table)}').fetchone()[0] for table in order}
            out['state_page']={'offset':offset,'limit':limit,'totals':totals,'has_more':any(offset+len(out[t])<n for t,n in totals.items())}
            return out

    @app.post('/api/access/invites',dependencies=[Depends(admin)])
    async def issue_invites(request: Request):
        from .access import issue
        body=await request.json()
        if not isinstance(body,dict) or set(body)-{'group','role','count','ttl_hours','target_vk_id','label','profile'} or 'group' not in body:
            raise ValidationError('Неверные поля приглашения')
        with db.tx() as c:
            codes=issue(c,secret=settings.access_secret or settings.admin_token,**body)
        return {'invites':codes,'notice':'Коды показываются только сейчас. Передайте каждому человеку его личный код.'}

    @app.post('/api/access/invites/{invite_id}/revoke',dependencies=[Depends(admin)])
    def revoke_invite(invite_id: str):
        with db.tx() as c:
            c.execute('UPDATE access_invites SET revoked=1 WHERE id=?',(invite_id,))
            audit(c,'admin','invite.revoke',{'invite':invite_id})
        return {'ok':True}

    @app.post('/api/users/{user_id}/profile',dependencies=[Depends(admin)])
    async def update_profile(user_id: int,request: Request):
        from .profile import save_profile
        body=await request.json()
        with db.tx() as c:
            save_profile(c,user_id,body)
        return {'ok':True}

    @app.post('/api/access/users/{user_id}/revoke',dependencies=[Depends(admin)])
    def revoke_member(user_id: int):
        from .access import revoke
        with db.tx() as c:
            revoke(c,user_id)
        return {'ok':True}

    @app.get('/api/schedule', dependencies=[Depends(admin)])
    def schedule(group: str = '', date: str = ''):
        with db.read() as c:
            return [r for r in snapshot(c, listed=True) if (not group or r['group'] == group) and (not date or r['date'] == date)]

    @app.post('/api/catalog/{table}', dependencies=[Depends(admin)])
    async def catalog(table: str, request: Request):
        allowed = {'groups': ('name',), 'teachers': ('name', 'classroom'), 'classrooms': ('name', 'node_id'), 'navigation_nodes': ('id', 'label'), 'navigation_edges': ('source', 'target', 'cost', 'instruction', 'accessible', 'closed'), 'qr_codes': ('code', 'node_id')}
        if table not in allowed:
            raise HTTPException(404)
        body = await request.json()
        fields = allowed[table]
        if not isinstance(body, dict) or set(body) - set(fields) or fields[0] not in body:
            raise ValidationError('Неверные поля справочника')
        if any(isinstance(v, (list, dict)) or isinstance(v, str) and (not v.strip() or len(v) > 1000) for v in body.values()):
            raise ValidationError('Неверные значения справочника')
        if table == 'navigation_edges':
            if any(k not in body for k in ('source', 'target', 'cost', 'instruction')) or not isinstance(body['cost'], (int, float)) or not 0 < body['cost'] <= 100000:
                raise ValidationError('Укажите source, target, cost>0, instruction')
        if table == 'qr_codes' and not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', str(body['code'])):
            raise ValidationError('QR code: латиница, цифры, _ и -; до 80 символов')
        keys = list(body)
        conflict = 'source,target' if table == 'navigation_edges' else fields[0]
        update = [f'{k}=excluded.{k}' for k in keys if k not in conflict.split(',')]
        sql = f"INSERT INTO {table}({','.join(keys)}) VALUES({','.join('?' for _ in keys)}) ON CONFLICT({conflict}) DO " + ('UPDATE SET ' + ','.join(update) if update else 'NOTHING')
        with db.tx() as c:
            c.execute(sql, tuple(body[k] for k in keys))
            audit(c, 'admin', 'catalog.' + table, body)
        return {'ok': True}

    @app.post('/api/users/{user_id}', dependencies=[Depends(admin)])
    async def update_user(user_id: int, request: Request):
        body = await request.json()
        if not isinstance(body, dict) or set(body) - {'role', 'verified', 'group'}:
            raise ValidationError('Разрешены role, verified, group')
        if 'role' in body and body['role'] not in ('student', 'teacher', 'parent', 'guest'):
            raise ValidationError('Административный доступ задаётся ключом окружения, не ролью VK')
        if 'verified' in body and type(body['verified']) is not bool:
            raise ValidationError('verified должен быть boolean')
        with db.tx() as c:
            if not c.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone():
                raise ValidationError('Пользователь не найден')
            for k in ('role', 'verified'):
                if k in body:
                    c.execute(f'UPDATE users SET {k}=? WHERE id=?', (body[k], user_id))
            if 'group' in body:
                c.execute('DELETE FROM subscriptions WHERE user_id=?', (user_id,))
                c.execute('INSERT INTO subscriptions VALUES(?,?)', (user_id, body['group']))
                if 'verified' not in body:
                    c.execute('UPDATE users SET verified=0 WHERE id=?', (user_id,))
            from .access import grant,revoke
            user=c.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
            subscription=c.execute('SELECT group_name FROM subscriptions WHERE user_id=?',(user_id,)).fetchone()
            if body.get('verified') is True:
                if not subscription or user['role']=='guest':
                    raise ValidationError('Для подтверждения задайте группу и роль участника')
                grant(c,user_id,subscription[0],user['role'])
            elif 'group' in body or 'role' in body or body.get('verified') is False:
                revoke(c,user_id)
            audit(c, 'admin', 'user.update', {'id': user_id, **body})
        return {'ok': True}

    @app.post('/api/announcements', dependencies=[Depends(admin)])
    async def announcement(request: Request):
        from .content import save
        body=await request.json()
        with db.tx() as c:return save(c,'announcements',body)

    @app.post('/api/events', dependencies=[Depends(admin)])
    async def event(request: Request):
        from .content import save
        body=await request.json()
        with db.tx() as c:return save(c,'events',body)

    @app.post('/api/announcements/{key}/edit',dependencies=[Depends(admin)])
    async def edit_announcement(key: int,request: Request):
        from .content import save
        body=await request.json()
        with db.tx() as c:return save(c,'announcements',body,key)

    @app.post('/api/events/{key}/edit',dependencies=[Depends(admin)])
    async def edit_event(key: int,request: Request):
        from .content import save
        body=await request.json()
        with db.tx() as c:return save(c,'events',body,key)

    @app.post('/api/announcements/{key}/cancel',dependencies=[Depends(admin)])
    async def cancel_announcement(key: int,request: Request):
        from .content import cancel
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'expected_revision'}:
            raise ValidationError('Обновите список перед отменой')
        with db.tx() as c:return cancel(c,'announcements',key,body['expected_revision'])

    @app.post('/api/events/{key}/cancel',dependencies=[Depends(admin)])
    async def cancel_event(key: int,request: Request):
        from .content import cancel
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'expected_revision'}:
            raise ValidationError('Обновите список перед отменой')
        with db.tx() as c:return cancel(c,'events',key,body['expected_revision'])

    @app.get('/api/route', dependencies=[Depends(admin)])
    def get_route(start: str, target: str, accessible: bool = False):
        with db.read() as c:
            return route(c, start, target, accessible)

    @app.get('/api/navigation',dependencies=[Depends(admin)])
    def navigation_state():
        with db.read() as c:
            from .navigation import configured_base_url,configured_qr_mode,active_nodes
            result={table:[dict(r) for r in c.execute(f'SELECT * FROM {table}')] for table in ('navigation_nodes','navigation_edges','qr_codes','classrooms')}
            selected=active_nodes(c)
            result['navigation_nodes']=list(selected.values())
            result['navigation_edges']=[r for r in result['navigation_edges'] if r['source'] in selected and r['target'] in selected]
            result['qr_codes']=[r for r in result['qr_codes'] if r['node_id'] in selected]
            result['classrooms']=[r for r in result['classrooms'] if r['node_id'] in selected or r['node_id'] is None]
            row=c.execute("SELECT value FROM app_settings WHERE key='navigation_active_set'").fetchone()
            result['navigation_active_set']=row[0] if row else 'all'
            result['navigation_base_url']=configured_base_url(c,settings)
            result['navigation_qr_mode']=configured_qr_mode(c,settings)
            result['vk_group_configured']=settings.vk_group_id>0
            from .miniapp import app_id
            result['vk_mini_app_id']=app_id(c,settings)
            return result

    @app.post('/api/navigation/settings',dependencies=[Depends(admin)])
    async def navigation_settings(request: Request):
        from .navigation import validate_base_url
        body=await request.json()
        if not isinstance(body,dict) or not body or set(body)-{'base_url','qr_mode','mini_app_id'}:
            raise ValidationError('Выберите режим QR и при необходимости адрес навигатора')
        # The previous base_url-only API explicitly requested browser QR.
        mode=body.get('qr_mode','web')
        if mode not in ('vk','web','miniapp') or not isinstance(body.get('base_url',''),str):
            raise ValidationError('Выберите режим QR: мини-приложение, ссылка VK или страница браузера')
        from .miniapp import app_id
        with db.read() as c:registered=body.get('mini_app_id',app_id(c,settings))
        if type(registered) is not int or registered<0:
            raise ValidationError('Укажите числовой ID зарегистрированного мини-приложения')
        if mode=='miniapp' and (not registered or settings.vk_group_id<=0):
            raise ValidationError('Для сканера нужны ID мини-приложения и сообщества. Сначала зарегистрируйте и установите приложение в сообщество.')
        address=body.get('base_url','').strip()
        if address:
            address=validate_base_url(address)
        if mode=='web' and not address:
            raise ValidationError('Укажите доступный с телефона адрес навигатора')
        if mode=='vk' and settings.vk_group_id<=0:
            raise ValidationError('Сначала настройте VK_GROUP_ID вашего сообщества')
        with db.tx() as c:
            if 'base_url' in body:
                c.execute("INSERT INTO app_settings VALUES('navigation_base_url',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(address,))
            if 'mini_app_id' in body:
                c.execute("INSERT INTO app_settings VALUES('vk_mini_app_id',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(registered),))
            c.execute("INSERT INTO app_settings VALUES('navigation_qr_mode',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(mode,))
            audit(c,'admin','navigation.address',{'base_url':address,'qr_mode':mode})
        return {'ok':True,'base_url':address,'qr_mode':mode,'mini_app_id':registered}

    @app.post('/api/navigation/points',dependencies=[Depends(admin)])
    async def navigation_point(request: Request):
        from .navigation import save_point
        body=await request.json()
        with db.tx() as c:
            return save_point(c,body)

    @app.post('/api/navigation/passages',dependencies=[Depends(admin)])
    async def navigation_passage(request: Request):
        from .navigation import save_passage
        body=await request.json()
        with db.tx() as c:
            return save_passage(c,body)

    @app.post('/api/navigation/demo',dependencies=[Depends(admin)])
    def navigation_demo():
        from .navigation_demo import seed
        with db.tx() as c:
            return seed(c)

    @app.post('/api/navigation/photo-plan',dependencies=[Depends(admin)])
    def navigation_photo_plan():
        from .navigation_photo_plan import seed
        with db.tx() as c:
            return seed(c)

    @app.post('/api/navigation/qr/{code}',dependencies=[Depends(admin)])
    async def navigation_qr_update(code: str,request: Request):
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'active'} or type(body['active']) is not bool:
            raise ValidationError('Укажите active: true или false')
        with db.tx() as c:
            if not c.execute('SELECT 1 FROM qr_codes WHERE code=?',(code,)).fetchone():
                raise ValidationError('QR-код не найден')
            c.execute('UPDATE qr_codes SET active=? WHERE code=?',(int(body['active']),code))
            audit(c,'admin','navigation.qr',{'code':code,'active':body['active']})
        return {'ok':True}

    @app.get('/api/navigation/qr-pack',dependencies=[Depends(admin)])
    def navigation_pack(demo_only: bool=False):
        from .navigation import qr_pack,configured_qr_base_url,configured_qr_mode
        from .miniapp import app_id
        with db.read() as c:
            key=app_id(c,settings) if configured_qr_mode(c,settings)=='miniapp' else 0
            if configured_qr_mode(c,settings)=='miniapp' and not key:raise ValidationError('Мини-приложение ещё не подключено')
            return Response(qr_pack(c,settings.vk_group_id,demo_only,configured_qr_base_url(c,settings),key),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="lisenok-qr.zip"'})

    @app.get('/api/qr/{code}', dependencies=[Depends(admin)])
    def get_qr(code: str):
        import qrcode
        with db.read() as c:
            if not c.execute('SELECT 1 FROM qr_codes WHERE code=?', (code,)).fetchone():
                raise HTTPException(404)
        from .navigation import qr_link,configured_qr_base_url,configured_qr_mode
        from .miniapp import app_id
        with db.read() as c:
            if not c.execute('SELECT 1 FROM qr_codes WHERE code=? AND active=1',(code,)).fetchone():
                raise ValidationError('QR-код отключён')
            key=app_id(c,settings) if configured_qr_mode(c,settings)=='miniapp' else 0
            if configured_qr_mode(c,settings)=='miniapp' and not key:raise ValidationError('Мини-приложение ещё не подключено')
            url = qr_link(settings.vk_group_id,code,configured_qr_base_url(c,settings),key)
        image = qrcode.make(url)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        return Response(buffer.getvalue(), media_type='image/png')

    @app.post('/api/navigation/qr-pack',dependencies=[Depends(admin)])
    async def selected_navigation_pack(request: Request):
        from .navigation import qr_pack,configured_qr_base_url,configured_qr_mode
        from .miniapp import app_id
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'codes'} or not isinstance(body['codes'],list):
            raise ValidationError('Выберите QR-коды для печати')
        with db.read() as c:
            key=app_id(c,settings) if configured_qr_mode(c,settings)=='miniapp' else 0
            if configured_qr_mode(c,settings)=='miniapp' and not key:raise ValidationError('Мини-приложение ещё не подключено')
            data=qr_pack(c,settings.vk_group_id,base_url=configured_qr_base_url(c,settings),mini_app_id=key,codes=body['codes'])
        return Response(data,media_type='application/zip',headers={'Content-Disposition':'attachment; filename="lisenok-qr.zip"'})

    @app.get('/n/{code}',response_class=HTMLResponse)
    def public_navigation(code: str,room: str='',teacher: str='',accessible: bool=False):
        from .navigation_web import page
        if len(code)>80 or len(room)>200 or len(teacher)>200:
            raise ValidationError('Некорректный запрос маршрута')
        with db.read() as c:
            result=page(c,code,room or None,teacher or None,accessible,settings.vk_group_id)
        return HTMLResponse(result,headers={'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})

    @app.post('/api/notifications/{notification_id}/retry', dependencies=[Depends(admin)])
    def retry(notification_id: int):
        with db.tx() as c:
            c.execute("UPDATE notifications SET status='pending',available_at=0,attempts=0 WHERE id=? AND status='dead'", (notification_id,))
            audit(c, 'admin', 'notification.retry', {'id': notification_id})
        return {'ok': True}

    @app.post('/vk/callback', response_class=PlainTextResponse)
    async def callback(request: Request):
        body = await request.json()
        if not isinstance(body, dict) or not settings.vk_secret or not hmac.compare_digest(str(body.get('secret', '')).encode(), settings.vk_secret.encode()) or body.get('group_id') != settings.vk_group_id or not settings.vk_group_id:
            raise HTTPException(403, 'Invalid callback authentication')
        if body.get('type') == 'confirmation':
            if not settings.vk_confirmation:
                raise HTTPException(503, 'Confirmation not configured')
            return settings.vk_confirmation
        return process_event(db, settings, body)

    return app


def production():
    return create_app()

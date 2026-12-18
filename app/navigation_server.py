"""Separate LAN/public navigator. The admin API is deliberately not mounted."""
import argparse
import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from .config import Settings
from .db import Database
from .domain import ValidationError
from .navigation_web import page
from .navigation import validate_base_url


def create_navigation_app(settings=None):
    settings=settings or Settings()
    db=Database(settings.db_path);db.migrate()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    @app.get('/health')
    def health():
        return {'status':'ok','service':'public-navigation-only'}
    @app.get('/n/{code}',response_class=HTMLResponse)
    def navigator(code: str,room: str='',teacher: str='',accessible: bool=False):
        if len(code)>80 or len(room)>200 or len(teacher)>200:
            return HTMLResponse('Некорректный запрос',status_code=422)
        try:
            with db.read() as c:
                result=page(c,code,room or None,teacher or None,accessible,settings.vk_group_id)
            return HTMLResponse(result,headers={'Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})
        except ValidationError as e:
            from html import escape
            return HTMLResponse('<h1>QR недоступен</h1><p>'+escape(str(e))+'</p>',status_code=404)
    return app


def main():
    import uvicorn
    from .local import load_env
    root=Path(__file__).resolve().parent.parent
    os.chdir(root);load_env(root/'.env')
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='0.0.0.0')
    parser.add_argument('--port',type=int,default=8001)
    args=parser.parse_args()
    settings=Settings()
    from .navigation import configured_base_url
    db=Database(settings.db_path);db.migrate()
    with db.read() as c:
        address=configured_base_url(c,settings)
    if not address:
        raise SystemExit('Set NAVIGATION_BASE_URL to an address your phone can reach before generating QR codes.')
    validate_base_url(address)
    print('Public navigation only. No student/admin API is exposed by this service.',flush=True)
    print('Phone and laptop must share the local network for a private IP address.',flush=True)
    print('Navigator base address:',address,flush=True)
    uvicorn.run(create_navigation_app(settings),host=args.host,port=args.port,access_log=False)


if __name__=='__main__':
    main()

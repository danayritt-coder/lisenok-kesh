"""Loopback test host for the public scanner bundle."""
import argparse
import json
import os
import httpx
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from .config import Settings
from .local import load_env
from .miniapp_export import FILES


def static_response(path,group_id):
    path=urlsplit(path).path
    if path=='/health':return 200,'application/json',b'{"status":"ok","service":"miniapp-static-only"}'
    if path=='/config.js':
        if type(group_id) is not int or group_id<=0:return 503,'text/plain; charset=utf-8','Настройте VK_GROUP_ID'.encode()
        return 200,'application/javascript',('window.LISENOK_CONFIG='+json.dumps({'groupId':group_id})+';').encode()
    name='index.html' if path=='/' else path.removeprefix('/')
    if name not in FILES:return 404,'text/plain; charset=utf-8',b'Not found'
    content_type = {'.html': 'text/html; charset=utf-8', '.css': 'text/css',
                    '.js': 'application/javascript', '.webp': 'image/webp'}[Path(name).suffix]
    return 200,content_type,(Path(__file__).parent/'miniapp_static'/name).read_bytes()


def handler(group_id):
    class ScannerHandler(BaseHTTPRequestHandler):
        def do_GET(self):self.serve(True)
        def do_HEAD(self):self.serve(False)
        def serve(self,body):
            status,kind,data=static_response(self.path,group_id)
            self.send_response(status)
            self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self' https://cdn.jsdelivr.net; style-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors https://vk.com https://*.vk.com https://vk.ru https://*.vk.ru")
            self.end_headers()
            if body:self.wfile.write(data)
        def log_message(self,*args):pass
    return ScannerHandler


def main():
    root=Path(__file__).resolve().parent.parent;os.chdir(root)
    load_env(root/'.env');settings=Settings()
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8766)
    parser.add_argument('--check',action='store_true',help='Verify the intended static server before exposing the port')
    args=parser.parse_args()
    if not 1<=args.port<=65535:raise SystemExit('Некорректный порт')
    if args.check:
        try:
            response=httpx.get(f'http://127.0.0.1:{args.port}/health',timeout=3,follow_redirects=False)
            if response.status_code!=200 or response.json().get('service')!='miniapp-static-only':raise ValueError()
        except (httpx.HTTPError,ValueError,AttributeError):
            raise SystemExit('Страница сканера не отвечает. Сначала запустите tools/START-MINIAPP-LOCAL.cmd. Туннель не открыт.')
        print('Отвечает отдельная страница сканера. Порт можно использовать для тестового туннеля.',flush=True)
        return
    if settings.vk_group_id<=0:raise SystemExit('Сначала настройте VK_GROUP_ID сообщества в .env')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),handler(settings.vk_group_id))
    print(f'Страница сканера: http://127.0.0.1:{args.port}/',flush=True)
    print('Для проверки внутри VK запустите tools/START-MINIAPP-TUNNEL.cmd и укажите выданный HTTPS-адрес в настройках приложения.',flush=True)
    print('Оставьте это окно открытым. Ctrl+C завершает сервер.',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()

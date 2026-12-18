"""Human-readable diagnostics; no token, name or student data output."""
import os
from pathlib import Path
import httpx
from .local import load_env
from .config import Settings
from .db import Database
from .navigation import configured_base_url,configured_qr_mode,qr_link,resolve_room,route


def main():
    root=Path(__file__).resolve().parent.parent;os.chdir(root)
    load_env(root/'.env');settings=Settings()
    db=Database(settings.db_path);db.migrate()
    with db.read() as c:
        address=configured_base_url(c,settings)
        mode=configured_qr_mode(c,settings)
        try:
            room=resolve_room(c,'205')
            start=c.execute("SELECT node_id FROM qr_codes WHERE code='demo-entry' AND active=1").fetchone()
            if start:
                r=route(c,start[0],room['node_id'])
                print('Маршрут до кабинета 205 есть в базе. Шагов:',len(r['steps']))
        except ValueError as e:
            print('Проверка схемы:',str(e))
        if mode=='miniapp':
            if not settings.vk_mini_app_id:
                print('Укажите VK_MINI_APP_ID в .env и перезапустите START-VK.cmd.')
                return
            print('Сканер открывается в VK. Оставьте START-VK.cmd запущенным.')
            print('В чате нажмите «Сканировать QR». После сканирования проверьте ответ бота.')
            return
        if mode=='vk':
            try:
                print('QR открывает бота:',qr_link(settings.vk_group_id,'demo-entry'))
            except ValueError as e:
                print(str(e));return
            print('Запустите START-VK.cmd. Телефон и ноутбук могут быть в разных сетях, нужен интернет.')
            print('После сканирования нажмите «Начать» или «Навигация», если ответа ещё нет.')
            print('Бот должен подтвердить точку, затем показать кабинеты. Маршрут придёт прямо в чат.')
            print('Живая передача точки и доставка ответа этой проверкой не подтверждаются.')
            return
        if not address:
            print('Адрес QR-навигатора не настроен. Укажите его в панели «Навигация и QR».')
            return
    try:
        response=httpx.get('http://127.0.0.1:8001/health',timeout=3)
        response.raise_for_status()
    except httpx.HTTPError:
        print('Веб-навигатор не отвечает. После выбора режима в панели перезапустите START-VK.cmd.')
        print('Если окно сразу закрылось, проверьте сообщения об ошибке в нём.')
        return
    print('QR-сервер отвечает на ноутбуке.')
    print('Проверьте на телефоне:',address+'/n/demo-entry?room=205')
    print('Если на ноутбуке работает, а на телефоне нет — проверьте общую Wi-Fi сеть, адрес ноутбука и доступ к порту 8001.')


if __name__=='__main__':
    main()

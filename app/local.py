"""Single local launcher. Reads .env without logging credentials."""
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
import httpx
from .config import Settings
from .longpoll import discover_group
from .vk import DeliveryError
from .db import Database


def read_env(path):
    """Read project settings without exporting them into the process environment."""
    values = {}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.partition('=')
        if sep and re.fullmatch(r'[A-Z][A-Z0-9_]*', key.strip()):
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_env(path):
    try:
        os.environ.update(read_env(path))
    except FileNotFoundError:
        raise ValueError(
            f'Не найден файл {path}\n'
            'Восстановите свой .env. При первом запуске скопируйте .env.example в .env '
            'и укажите ключ сообщества в VK_TOKEN.'
        ) from None
    except (OSError, UnicodeError):
        raise ValueError(f'Не удалось прочитать {path}. Проверьте доступ к файлу и кодировку UTF-8.') from None


def save_env(path, values):
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    found = set()
    for i, line in enumerate(lines):
        key = line.partition('=')[0].strip()
        if not line.lstrip().startswith('#') and key in values:
            lines[i] = f'{key}={values[key]}'
            found.add(key)
    lines.extend(f'{key}={value}' for key,value in values.items() if key not in found)
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')


def configure(path, client):
    load_env(path)
    settings = Settings()
    if not settings.vk_token:
        raise ValueError('В файле .env укажите ключ сообщества после VK_TOKEN= и повторите запуск.')
    values = {}
    if len(settings.admin_token) < 32:
        values['ADMIN_TOKEN'] = secrets.token_urlsafe(48)
    if not settings.vk_group_id:
        settings.vk_group_id = discover_group(settings, client)
        values['VK_GROUP_ID'] = str(settings.vk_group_id)
    if values:
        save_env(path, values)
        os.environ.update(values)
    return Settings().validate()


def navigation_address(db, settings, force=False):
    """Only serve web routes on the LAN when that mode has been selected."""
    from .navigation import configured_base_url, configured_qr_base_url, validate_base_url
    with db.read() as connection:
        if force:
            return validate_base_url(configured_base_url(connection, settings))
        return configured_qr_base_url(connection, settings)


def existing_panel():
    # Never send the admin key to an unknown listener on the local port.
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            home = client.get('http://127.0.0.1:8000/')
            return home.status_code == 200 and '<title>Лисёнок КЭШ · Панель колледжа</title>' in home.text
    except httpx.HTTPError:
        return False


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--with-navigation',action='store_true',help='Also expose the separate read-only QR navigator on local-network port 8001')
    args=parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    os.chdir(root)
    print('Лисёнок КЭШ загружает настройки…', flush=True)
    try:
        with httpx.Client(follow_redirects=False) as client:
            settings = configure(root/'.env', client)
    except DeliveryError as e:
        raise SystemExit('Ошибка VK (' + e.code + '). Проверьте VK_TOKEN и номер сообщества VK_GROUP_ID в .env.')
    except ValueError as e:
        raise SystemExit(str(e))
    print('Админ-панель: http://127.0.0.1:8000', flush=True)
    print('Ключ для входа в админ-панель (не сообщайте другим):', settings.admin_token, flush=True)
    # Refuse to compete with a server started earlier by hand.
    with socket.socket() as sock:
        try:
            sock.bind(('127.0.0.1',8000))
        except OSError:
            if existing_panel():
                print('КЭШ уже запущен. Открываю панель. Оставьте первое окно запуска открытым.', flush=True)
                webbrowser.open('http://127.0.0.1:8000')
                return
            raise SystemExit(
                'Порт 8000 занят, панель КЭШ не отвечает. Если КЭШ запускается, дождитесь открытия панели. '
                'Иначе освободите порт и снова откройте START-VK.cmd.'
            )
    db = Database(settings.db_path)
    db.migrate()
    from .flow import bootstrap
    bootstrap(db)
    print('Запускаю бота, доставку сообщений и админ-панель.', flush=True)
    print('Оставьте это окно открытым. Ctrl+C остановит бота и панель.', flush=True)
    children = []
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    commands = [
        ['uvicorn','app.api:production','--factory','--host','127.0.0.1','--port','8000','--no-access-log'],
        ['app.worker'], ['app.longpoll']]
    try:
        address = navigation_address(db, settings, args.with_navigation)
    except ValueError as exc:
        address = None
        print(f'Веб-навигатор отключён. {exc}. Проверьте «Кабинеты и QR» в панели.', flush=True)
    if address:
        print('Открываю маршруты в локальной сети на порту 8001. Админ-панель доступна только на этом компьютере.', flush=True)
        commands.append(['app.navigation_server'])
    elif settings.vk_mini_app_id:
        print('Сканер открывается в VK по кнопке «Сканировать QR» в чате бота.', flush=True)
    try:
        for command in commands:
            children.append(subprocess.Popen([sys.executable,'-m',*command],creationflags=flags))
        health_urls=['http://127.0.0.1:8000/health']
        if address:
            health_urls.append('http://127.0.0.1:8001/health')
        for _ in range(75):
            if any(c.poll() is not None for c in children):
                raise SystemExit('Одна из служб остановилась при запуске. Проверьте сообщение выше.')
            try:
                if all(httpx.get(url,timeout=1,trust_env=False).status_code == 200 for url in health_urls):
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.2)
        else:
            raise SystemExit('Панель или QR-навигатор не запустились. Проверьте сообщения в этом окне.')
        if address:
            print('QR-навигатор запущен. Откройте ссылку с телефона в той же сети:',address,flush=True)
            print('Не закрывайте это окно: без работающего сервера QR-ссылка недоступна.',flush=True)
        print('Админ-панель готова. Открываю её в браузере.', flush=True)
        webbrowser.open('http://127.0.0.1:8000')
        while all(c.poll() is None for c in children):
            time.sleep(1)
        raise SystemExit('Одна из служб остановилась. Проверьте сообщение выше и повторите запуск.')
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait(timeout=10)


if __name__ == '__main__':
    main()

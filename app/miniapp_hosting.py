"""Prepare public-only assets for the official VK hosting uploader; no upload."""
import argparse
import json
import os
from pathlib import Path
from .miniapp_export import FILES, export_scanner
from .local import read_env


def scanner_ids(path):
    """Use only the two public identifiers, without loading bot keys into the environment."""
    try:
        settings = read_env(path)
    except FileNotFoundError:
        raise ValueError(
            f'Не найден файл {path}\n'
            'Восстановите .env рядом с START-VK.cmd. При первой настройке '
            'скопируйте .env.example в .env. Для подготовки сканера достаточно указать '
            'VK_GROUP_ID сообщества и VK_MINI_APP_ID приложения.'
        ) from None
    except (OSError, UnicodeError):
        raise ValueError(f'Не удалось прочитать {path}. Проверьте доступ к файлу и кодировку UTF-8.') from None

    def public_id(key, label):
        value = settings.get(key, os.getenv(key, ''))
        if not (value.isascii() and value.isdecimal() and len(value) <= 16 and 0 < int(value) < 2**53):
            raise ValueError(f'В .env укажите {label} в поле {key}. Нужен положительный номер без ссылки.')
        return int(value)

    return public_id('VK_GROUP_ID', 'номер сообщества'), public_id('VK_MINI_APP_ID', 'номер мини-приложения')


def prepare_hosting(destination, group_id, mini_app_id):
    if type(group_id) is not int or group_id <= 0:
        raise ValueError('Настройте VK_GROUP_ID сообщества в .env')
    if type(mini_app_id) is not int or mini_app_id <= 0:
        raise ValueError('Настройте VK_MINI_APP_ID зарегистрированного приложения в .env')
    destination = Path(destination)
    public = destination / 'public'
    allowed = set(FILES) | {'config.js'}
    if public.is_symlink() or public.exists() and not public.is_dir():
        raise ValueError('Каталог public должен быть обычной папкой')
    if public.exists() and any(p.name not in allowed or not p.is_file() or p.is_symlink() for p in public.iterdir()):
        raise ValueError('В public найдены посторонние файлы. Загрузка остановлена; ничего не удалено.')
    export_scanner(public, group_id)
    config = {
        'static_path': 'public', 'app_id': mini_app_id,
        'endpoints': {platform: 'index.html' for platform in ('mobile', 'mvk', 'web')},
        'update_prod': 0, 'update_dev': 1,
    }
    (destination / 'vk-hosting-config.json').write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
    package = {
        'name': 'lisenok-scanner-hosting', 'private': True, 'homepage': './',
        'dependencies': {'@vkontakte/vk-miniapps-deploy': '1.0.4'},
    }
    (destination / 'package.json').write_text(json.dumps(package, indent=2) + '\n', encoding='utf-8')
    launcher = Path(__file__).parent / 'miniapp_deploy.cjs'
    (destination / 'deploy.cjs').write_bytes(launcher.read_bytes())
    return destination


def main():
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', default=str(root / '.miniapp-vk'))
    args = parser.parse_args()
    try:
        group_id, app_id = scanner_ids(root / '.env')
        path = prepare_hosting(args.directory, group_id, app_id)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except OSError:
        raise SystemExit('Не удалось собрать сканер. Проверьте файлы проекта и доступ к папке сборки.') from None
    print('Подготовлена страница сканера для приложения', app_id, flush=True)
    print('Каталог:', path, flush=True)
    print('Подготовлены файлы страницы сканера и её оформление.', flush=True)
    print('Подготовка завершена. Загрузка в VK ещё не выполнялась.', flush=True)


if __name__ == '__main__':
    main()

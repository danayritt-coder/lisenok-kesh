"""Read-only VK event diagnostics. Never print keys, SDK responses, or send messages."""
import os
from pathlib import Path
import httpx
from .config import Settings
from .local import load_env
from .longpoll import vk_call
from .vk import DeliveryError


def flag(value):
    if value is True or type(value) is int and value == 1 or value == '1':
        return True
    if value is False or type(value) is int and value == 0 or value == '0':
        return False
    return None


def inspect_events(settings, client):
    data = vk_call(settings, 'groups.getLongPollSettings', client, group_id=settings.vk_group_id)
    if not isinstance(data, dict):
        raise DeliveryError('invalid_event_settings')
    events = data.get('events')
    return {
        'enabled': flag(data.get('is_enabled')),
        'message_new': flag(events.get('message_new')) if isinstance(events, dict) else None,
        'app_payload': flag(events.get('app_payload')) if isinstance(events, dict) else None,
    }


def report(settings, result):
    names = {True: 'ВКЛЮЧЕНО', False: 'ВЫКЛЮЧЕНО', None: 'VK не вернул настройку'}
    lines = [
        'Проверено сообщество: https://vk.com/club' + str(settings.vk_group_id),
        'ID мини-приложения из .env: ' + str(settings.vk_mini_app_id),
        'Long Poll: ' + names[result['enabled']],
        'Входящие сообщения: ' + names[result['message_new']],
        'Событие от VK Mini Apps: ' + names[result['app_payload']],
    ]
    if result['enabled'] is True and result['app_payload'] is True:
        lines.append('VK подтвердил включение приёма событий приложения. Теперь повторите передачу QR и проверьте новое сообщение в чате.')
    else:
        lines.append('Нужно проверить настройки именно этого сообщества: Управление → Работа с API → Long Poll API.')
        lines.append('Включите Long Poll, затем в «Типы событий» отметьте «Событие от VK Mini Apps» и сохраните.')
        if result['app_payload'] is None:
            lines.append('Отсутствие поля в ответе не подтверждает ни включение, ни отключение события.')
    lines.append('Проверка только читает настройки. Ничего не меняет и сообщений не отправляет.')
    return '\n'.join(lines)


def main():
    root = Path(__file__).resolve().parent.parent
    os.chdir(root)
    load_env(root / '.env')
    settings = Settings()
    if settings.vk_group_id <= 0 or not settings.vk_token:
        raise SystemExit('В .env нужно настроить сообщество и ключ VK. Значения ключей никому не отправляйте.')
    print('Читаем настройки событий VK…', flush=True)
    try:
        with httpx.Client(follow_redirects=False) as client:
            result = inspect_events(settings, client)
    except DeliveryError as error:
        raise SystemExit('Настройки прочитать не удалось. Код: ' + error.code + '. Ключ в вывод не включён.') from None
    print(report(settings, result), flush=True)


if __name__ == '__main__':
    main()

import httpx
import json


def keyboard_fits_rows(keyboard):
    if keyboard is None:return True
    try:
        value=json.loads(keyboard) if isinstance(keyboard,str) else keyboard
    except (ValueError,TypeError):return False
    return isinstance(value,dict) and isinstance(value.get('buttons'),list) and len(value['buttons'])<=10


class DeliveryError(Exception):
    def __init__(self, code, permanent=False, blocked=False):
        self.code, self.permanent, self.blocked = str(code), permanent, blocked
        super().__init__(self.code)


class VKTransport:
    def __init__(self, settings):
        self.settings = settings

    def send(self, user_id, message, random_id, keyboard=None):
        if not self.settings.vk_token:
            raise DeliveryError('VK_TOKEN missing')
        if keyboard is not None and not keyboard_fits_rows(keyboard):
            raise DeliveryError('911',permanent=True)
        try:
            r = httpx.post('https://api.vk.com/method/messages.send', data={
                'access_token': self.settings.vk_token, 'v': self.settings.vk_version,
                'peer_id': user_id, 'message': message, 'random_id': random_id,
                **({'keyboard': keyboard} if keyboard else {})}, timeout=15)
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            # Never store request URLs/bodies or token-bearing exception strings.
            raise DeliveryError('transport_error') from e
        if 'error' in body:
            code = body['error'].get('error_code', 0)
            raise DeliveryError(code, permanent=code in (5, 7, 15, 100, 901, 902, 911), blocked=code in (901, 902))
        if 'response' not in body:
            raise DeliveryError('invalid_response')
        return body['response']

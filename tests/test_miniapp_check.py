from urllib.parse import parse_qs
import httpx
import pytest
from app.config import Settings
from app.miniapp_check import inspect_events, report
from app.vk import DeliveryError


def test_inspection_reads_only_settings_and_report_excludes_sdk_fields():
    settings = Settings(vk_group_id=12345, vk_mini_app_id=98765, vk_token='TEST_ONLY_SECRET')
    requests = []
    def handle(request):
        requests.append(request)
        assert request.url.path == '/method/groups.getLongPollSettings'
        assert parse_qs(request.content.decode())['group_id'] == ['12345']
        return httpx.Response(200, json={'response': {
            'is_enabled': 1, 'events': {'message_new': 1, 'app_payload': 0},
            'TEST_unexpected_secret': 'TEST_ONLY_SECRET',
        }})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = inspect_events(settings, client)
    assert result == {'enabled': True, 'message_new': True, 'app_payload': False}
    text = report(settings, result)
    assert 'Событие от VK Mini Apps: ВЫКЛЮЧЕНО' in text
    assert 'TEST_ONLY_SECRET' not in text
    assert 'TEST_unexpected_secret' not in text
    assert len(requests) == 1


@pytest.mark.parametrize('events,expected', [({'app_payload': '1'}, True), ({}, None), (None, None)])
def test_absent_event_setting_is_unknown_not_a_claim_of_disabled(events, expected):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'response': {'is_enabled': '1', 'events': events}}))) as client:
        result = inspect_events(Settings(vk_group_id=12345), client)
    assert result['app_payload'] is expected


def test_vk_error_does_not_expose_request_parameters_or_token():
    def handle(_):
        return httpx.Response(200, json={'error': {'error_code': 15, 'request_params': [{'value': 'TEST_ONLY_SECRET'}]}})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(DeliveryError) as caught:
            inspect_events(Settings(vk_group_id=12345), client)
    assert caught.value.code == '15'
    assert 'TEST_ONLY_SECRET' not in str(caught.value)

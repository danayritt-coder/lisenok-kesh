import json
import os
from pathlib import Path
import sys

import pytest
from app import miniapp_hosting
from app.miniapp_hosting import prepare_hosting


def test_hosting_bundle_has_only_public_assets_and_dev_configuration(tmp_path):
    result = prepare_hosting(tmp_path, 12345, 98765)
    assert {p.name for p in (result / 'public').iterdir()} == {
        'index.html', 'scanner.css', 'scanner-core.js', 'scanner.js', 'config.js', 'autumn-scene.webp',
        'autumn-campus.webp','map-data.js','map-route.js','map-geo.js','map-fox.js','map-view.js','map.js','map.css',
    }
    assert (result / 'public/config.js').read_text() == 'window.LISENOK_CONFIG={"groupId":12345};\n'
    config = json.loads((result / 'vk-hosting-config.json').read_text())
    assert config == {
        'static_path': 'public', 'app_id': 98765, 'update_prod': 0, 'update_dev': 1,
        'endpoints': {'mobile': 'index.html', 'mvk': 'index.html', 'web': 'index.html'},
    }
    assert not (result / '.env').exists()
    assert 'access_token' not in config


def test_unexpected_public_file_stops_upload_preparation_without_deleting_it(tmp_path):
    public = tmp_path / 'public'
    public.mkdir()
    unexpected = public / '.env'
    unexpected.write_text('TEST_ONLY_DO_NOT_PUBLISH')
    with pytest.raises(ValueError, match='посторонние'):
        prepare_hosting(tmp_path, 12345, 98765)
    assert unexpected.read_text() == 'TEST_ONLY_DO_NOT_PUBLISH'
    assert not (tmp_path / 'vk-hosting-config.json').exists()


@pytest.mark.parametrize('group,app', [(0, 98765), (12345, 0), (True, 98765), (12345, True)])
def test_invalid_ids_fail_before_creating_bundle(tmp_path, group, app):
    with pytest.raises(ValueError):
        prepare_hosting(tmp_path, group, app)
    assert not (tmp_path / 'public').exists()


def test_missing_config_then_retry_with_just_public_ids(tmp_path, monkeypatch, capsys):
    root = tmp_path / 'КЭШ'
    app = root / 'app'
    app.mkdir(parents=True)
    launcher = Path(miniapp_hosting.__file__).with_name('miniapp_deploy.cjs')
    (app / launcher.name).write_bytes(launcher.read_bytes())
    monkeypatch.setattr(miniapp_hosting, '__file__', str(app / 'miniapp_hosting.py'))
    monkeypatch.setattr(sys, 'argv', ['scanner'])
    monkeypatch.chdir(tmp_path)
    # A neighbouring project must never silently select the target.
    (tmp_path / '.env').write_text('VK_GROUP_ID=999\nVK_MINI_APP_ID=999\n')
    with pytest.raises(SystemExit) as error:
        miniapp_hosting.main()
    message = str(error.value)
    assert str(root / '.env') in message
    assert all(key in message for key in ['.env.example', 'VK_GROUP_ID', 'VK_MINI_APP_ID'])
    out = root / '.miniapp-vk'
    assert not out.exists()
    (root / '.env').write_text('VK_GROUP_ID="12345"\nVK_MINI_APP_ID=98765\n', encoding='utf-8-sig')
    miniapp_hosting.main()
    assert 'Загрузка в VK ещё не выполнялась' in capsys.readouterr().out
    assert json.loads((out / 'vk-hosting-config.json').read_text())['app_id'] == 98765
    assert (out / 'public/config.js').read_text() == 'window.LISENOK_CONFIG={"groupId":12345};\n'


@pytest.mark.parametrize('key', ['VK_GROUP_ID', 'VK_MINI_APP_ID'])
@pytest.mark.parametrize('value', ['', '0', '-1', 'TEST_PRIVATE_VALUE', '9007199254740993'])
def test_invalid_config_names_the_field_without_echoing_input(tmp_path, key, value):
    settings = {'VK_GROUP_ID': '12345', 'VK_MINI_APP_ID': '98765', key: value}
    path = tmp_path / '.env'
    path.write_text(''.join(f'{k}={v}\n' for k, v in settings.items()))
    with pytest.raises(ValueError, match=key) as error:
        miniapp_hosting.scanner_ids(path)
    assert 'TEST_PRIVATE_VALUE' not in str(error.value)


def test_scanner_does_not_export_bot_keys(tmp_path, monkeypatch):
    monkeypatch.setenv('ADMIN_TOKEN', 'TEST_ORIGINAL')
    monkeypatch.delenv('VK_TOKEN', raising=False)
    path = tmp_path / '.env'
    path.write_text('VK_GROUP_ID=1\nVK_MINI_APP_ID=2\nADMIN_TOKEN=TEST_ADMIN\nVK_TOKEN=TEST_VK\n')
    assert miniapp_hosting.scanner_ids(path) == (1, 2)
    assert os.environ['ADMIN_TOKEN'] == 'TEST_ORIGINAL'
    assert 'VK_TOKEN' not in os.environ


def test_invalid_encoding_guides_recovery(tmp_path):
    path = tmp_path / '.env'
    path.write_bytes(b'\xff\xfeTEST_PRIVATE_VALUE')
    with pytest.raises(ValueError, match='UTF-8') as error:
        miniapp_hosting.scanner_ids(path)
    assert 'TEST_PRIVATE_VALUE' not in str(error.value)

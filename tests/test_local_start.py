"""One-folder Windows launch and QR service selection."""
from pathlib import Path

import pytest

from app.config import Settings
from app.local import navigation_address


def test_only_daily_launcher_in_root():
    root = Path(__file__).resolve().parents[1]
    assert [file.name for file in root.glob('*.cmd')] == ['START-VK.cmd']
    for file in [root / 'START-VK.cmd', *(root / 'tools').glob('*.cmd')]:
        script = file.read_text(encoding='utf-8')
        assert r'..\..\work' not in script
        assert r'..\lisenok' not in script
    assert (root / 'tools/PUBLISH-SCANNER.cmd').is_file()


@pytest.mark.parametrize('mode', ['miniapp', 'vk'])
def test_chat_navigation_does_not_expose_a_lan_server(db, mode):
    settings = Settings(navigation_qr_mode=mode, navigation_base_url='http://127.0.0.1:8001')
    assert navigation_address(db, settings) is None
    assert navigation_address(db, settings, force=True) == 'http://127.0.0.1:8001'


def test_web_mode_uses_saved_panel_settings_on_next_launch(db):
    settings = Settings(navigation_qr_mode='vk')
    with db.tx() as c:
        c.executemany('INSERT OR REPLACE INTO app_settings(key,value) VALUES (?,?)', [
            ('navigation_qr_mode', 'web'),
            ('navigation_base_url', 'http://127.0.0.1:8001/'),
        ])
    assert navigation_address(db, settings) == 'http://127.0.0.1:8001'
    with db.tx() as c:
        c.execute("UPDATE app_settings SET value='miniapp' WHERE key='navigation_qr_mode'")
    assert navigation_address(db, settings) is None


def test_invalid_web_address_is_not_exposed(db):
    settings = Settings(navigation_qr_mode='web', navigation_base_url='javascript:invalid')
    with pytest.raises(ValueError):
        navigation_address(db, settings)

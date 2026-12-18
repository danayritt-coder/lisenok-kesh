import pytest
from fastapi.testclient import TestClient
from app.db import Database
from app.config import Settings
from app.api import create_app
from app.domain import normalize


def pytest_addoption(parser):
    parser.addoption('--without-http',action='store_true',help='Deselect tests requiring the network-dependent TestClient fixture')


def pytest_collection_modifyitems(config,items):
    if config.getoption('--without-http'):
        excluded=[item for item in items if 'client' in item.fixturenames]
        if excluded:
            config.hook.pytest_deselected(items=excluded)
            items[:]=[item for item in items if item not in excluded]


@pytest.fixture
def db(tmp_path):
    db = Database(tmp_path / 'test.db')
    db.migrate()
    return db


@pytest.fixture
def lesson():
    return normalize({'lesson_id': 'TEST-1', 'group': 'ТЕСТ-101', 'date': '2026-11-25', 'number': 2, 'start': '10:00', 'end': '11:30', 'subject': 'ТЕСТ Предмет', 'teacher': 'ТЕСТ Учитель', 'room': 'ТЕСТ-205', 'subgroup': '', 'format': 'очно'})


@pytest.fixture
def full(lesson):
    return {'mode': 'full', 'scope': {'groups': ['ТЕСТ-101'], 'from': '2026-11-23', 'to': '2026-11-29'}, 'lessons': [lesson]}


@pytest.fixture
def client(tmp_path):
    settings = Settings(db_path=str(tmp_path / 'api.db'), admin_token='TEST-only-admin-token-' * 3, vk_secret='TEST-secret', vk_group_id=12345, vk_confirmation='TEST-confirmation')
    with TestClient(create_app(settings)) as client:
        client.headers['Authorization'] = 'Bearer ' + settings.admin_token
        yield client

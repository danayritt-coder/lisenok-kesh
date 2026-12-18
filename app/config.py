import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.getenv('DB_PATH', 'data/lisenok.db'))
    admin_token: str = field(default_factory=lambda: os.getenv('ADMIN_TOKEN', ''))
    vk_token: str = field(default_factory=lambda: os.getenv('VK_TOKEN', ''))
    vk_secret: str = field(default_factory=lambda: os.getenv('VK_CALLBACK_SECRET', ''))
    vk_confirmation: str = field(default_factory=lambda: os.getenv('VK_CONFIRMATION', ''))
    vk_group_id: int = field(default_factory=lambda: int(os.getenv('VK_GROUP_ID', '0')))
    vk_version: str = field(default_factory=lambda: os.getenv('VK_API_VERSION', '5.199'))
    timezone: str = field(default_factory=lambda: os.getenv('COLLEGE_TIMEZONE', 'Europe/Moscow'))
    auto_publish: bool = field(default_factory=lambda: os.getenv('AUTO_PUBLISH', 'false').lower() == 'true')
    access_secret: str = field(default_factory=lambda: os.getenv('ACCESS_CODE_SECRET',''))
    navigation_base_url: str = field(default_factory=lambda: os.getenv('NAVIGATION_BASE_URL',''))
    navigation_qr_mode: str = field(default_factory=lambda: os.getenv('NAVIGATION_QR_MODE','vk'))
    vk_mini_app_id: int = field(default_factory=lambda: int(os.getenv('VK_MINI_APP_ID','0')))

    def validate(self):
        ZoneInfo(self.timezone)
        if len(self.admin_token) < 32:
            raise ValueError('ADMIN_TOKEN must contain at least 32 characters')
        if self.access_secret and len(self.access_secret)<32:
            raise ValueError('ACCESS_CODE_SECRET must contain at least 32 characters')
        return self

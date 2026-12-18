# API

Полная OpenAPI доступна локально на `/openapi.json` и `/docs`. Административные запросы: `Authorization: Bearer <ADMIN_TOKEN>`. Ключ минимум 32 символа; cookie-аутентификации и CORS-доступа для чужого origin нет. Все ниже, кроме health, статических файлов и callback, требуют ключ.

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health` | Доступность приложения и БД |
| POST | `/vk/callback` | JSON Callback VK, обязательны secret/group_id |
| GET | `/api/state?offset=0&limit=500` | Явная пагинация справочников/участников/версий: state_page.totals и has_more. Панель собирает все страницы. Snapshot занятий отдаётся на первой странице; диагностика ограничена последними 100 сообщениями/действиями |
| GET | `/api/schedule?group=…&date=YYYY-MM-DD` | Фильтр текущего snapshot |
| POST | `/api/import` | multipart: file + options (JSON string) + publish=true/false; для таблицы колледжа: week_start и lesson_minutes либо bell_times, numbering=halves/pairs; результат содержит import_info с группами |
| POST | `/api/import/{job_id}/publish` | JSON `{ "mapping": {}, "approve_ambiguous": false }` |
| GET | `/api/versions/{id}/rollback-preview` | Затронутые группы/даты, все changes, counts и base_version глобального восстановления |
| POST | `/api/versions/{id}/rollback` | Восстановить весь snapshot через новую версию; в JSON обязательно expected_version из предпросмотра. Устаревшее подтверждение отклоняется |
| POST | `/api/catalog/{table}` | Upsert справочника по ключу |
| POST | `/api/users/{vk_id}` | `{ "role":"student", "group":"ТЕСТ-101", "verified":false }` |
| POST | `/api/announcements` | title, body, audience:{kind,values}, publish_at (Unix seconds), operation_id? |
| POST | `/api/events` | title, body, starts_at (ISO с timezone), operation_id? |
| POST | `/api/announcements/{id}/edit`, `/api/events/{id}/edit` | Полная запись и expected_revision; возврат id/revision, конкурентная правка отклоняется |
| POST | `/api/announcements/{id}/cancel`, `/api/events/{id}/cancel` | expected_revision; мягкая отмена с сохранением истории. Объявление изменяется/отменяется только до срока и начала рассылки |
| GET | `/api/route?start=…&target=…&accessible=true` | Дейкстра с доступными переходами |
| GET | `/api/qr/{code}` | PNG QR ссылки VK |
| GET | `/api/navigation` | Все точки, переходы, QR, привязки кабинетов |
| POST | `/api/navigation/points` | Точка, этаж, тип, кабинет, QR; id может создаваться автоматически |
| POST | `/api/navigation/passages` | Проверенный переход в одном/двух направлениях с разными инструкциями |
| POST | `/api/navigation/demo` | Восстановить явно синтетическую схему хакатона |
| POST | `/api/navigation/qr/{code}` | Включить/отключить QR: active boolean |
| GET | `/api/navigation/qr-pack?demo_only=true` | PNG и подписанная HTML-страница для печати в ZIP |
| POST | `/api/navigation/qr-pack` | ZIP только выбранных действующих QR активной схемы: `{ "codes": ["TEST-point"] }`; от 1 до 500 кодов |
| POST | `/api/notifications/{id}/retry` | Вернуть dead в pending |
| POST | `/api/access/invites` | Создать одноразовые коды: group, role, count, ttl_hours, target_vk_id?, label? |
| POST | `/api/access/invites/{id}/revoke` | Запретить дальнейшую активацию приглашения |
| POST | `/api/access/users/{vk_id}/revoke` | Отозвать подтверждённый доступ пользователя |
| POST | `/api/users/{vk_id}/profile` | Данные ученика: full_name/student_number/course/specialty/curator; только администратор |
| POST | `/api/navigation/settings` | `qr_mode: miniapp` с `mini_app_id`, старая ссылка `vk` или `web` с доступным `base_url`; старый запрос только с `base_url` включает web |
| GET | `/n/{code}?room=…&accessible=true` | Общедоступный маршрут по кабинету; teacher — альтернативный выбор закреплённого кабинета |

Отдельный сервис `app.navigation_server` публикует только `/n/{code}` и `/health`. API профилей и коды активации там отсутствуют. Поля ученика можно передать в `profile` при выдаче одного приглашения; при активации они заполнят личный кабинет. Профиль не является самостоятельным правом доступа.

При создании приглашений открытые коды возвращаются только в этом ответе. `/api/state` содержит метаданные приглашений и memberships, но не коды и не code_hash. Обычная роль в сообщении VK не предоставляет доступа к расписанию; требуется подтверждённое назначение. Детали в ACCESS.md.

Справочники разрешены только из фиксированного allowlist:

| table | Поля | Ключ |
|---|---|---|
| groups | name | name |
| teachers | name, classroom (nullable) | name |
| classrooms | name, node_id (nullable) | name |
| navigation_nodes | id, label | id |
| navigation_edges | source, target, cost>0, instruction, accessible:0/1, closed:0/1 | source+target |
| qr_codes | code (латиница/цифры/_/-), node_id | code |

Ссылочные записи должны существовать. Upsert не переименовывает первичный ключ. Для занятия стабильные ID относятся к импорту, правка каталога не меняет историю snapshot. Исторические записи не удаляются каскадно при пользовательских запросах.

Ошибки: 401 ключ, 403 callback, 409 устаревший предпросмотр/спорное сопоставление, 413 размер, 422 валидация, 429 лимит. Данные SQL всегда параметризованы; имена таблиц/полей выбираются из allowlist, не из пользовательского SQL. Админ API ограничен 120 запросами/IP/мин; учёт за proxy по умолчанию видит IP proxy — настройте внешнее ограничение и доверенные адреса осознанно.

Панель не предназначена для десятков тысяч справочных записей: `/api/state` отдаёт первые 500 записей справочника/истории версий, очередь и аудит — последние 100. Для большого внедрения нужны пагинация и отдельные страницы, исторические данные сохраняются целиком в БД.

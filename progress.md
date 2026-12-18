# Progress — Telegram-бот «Гремлин»

- **Обновлено:** 2026-12-19
- **Текущий этап:** M7 (ручное QA и фичи по запросу) — бот работает на VPS, `active`
- **Общий статус:** 🟢 код готов и задеплоен, 68 тестов зелёные, бот шутит грязно и правит память инструментами

## Сводка по этапам

| Этап | Статус | Комментарий |
|---|---|---|
| M0. Скелет репозитория | ✅ done | pyproject, .gitignore, .env.example, config.yaml, README |
| M1. Конфиг и логирование | ✅ done | pydantic-модели, `.env` + YAML, тесты |
| M2. Хранилище | ✅ done | SQLite WAL, схема, `Store`, импорт `personas.yaml` |
| M3. LLM, промпт, контекст | ✅ done | NVIDIA NIM + fallback, окно 100, token budget, модерация |
| M4. Telegram-слой и триггеры | ✅ done | aiogram 3, mention/reply/random, cooldown, typing |
| M5. Админ-команды и модерация | ✅ done | /bio, /setbio, /delbio, /reset, /chance, /stats, /users, /lore, /bind, /reload |
| M6. Деплой | ✅ done | установлен на VPS: venv + systemd `gremlin-bot.service`, автозапуск включён |
| M7. Ручное QA и тюнинг | 🟢 идёт | бот в чате, фичи по запросу заказчика докручены |

Легенда: ⬜ todo · 🟨 in progress · ✅ done · ⛔ blocked

## Проверки

- `ruff check .` — чисто
- `ruff format --check .` — чисто
- `pytest -q` — **68 passed**
- Сеть и реальный Telegram/LLM в тестах не используются

## Что сделано

- [x] Документы: `spec.md`, `plan.md`, `agents.md`, `progress.md`.
- [x] Пакет `src/gremlin/`: config, logging, db, repositories, personas, context,
      prompts, llm, moderation, triggers, app, handlers, `__main__`.
- [x] Тесты: config, db, context, prompts, triggers, moderation, llm, actions.
- [x] `Dockerfile`, `docker-compose.yml`, `.dockerignore` (для чистых машин).
- [x] `deploy/gremlin-bot.service` + `deploy/install.sh` (systemd + venv).
- [x] README с деплоем и настройкой BotFather.

## Журнал решений

| Дата | Решение | Причина |
|---|---|---|
| 2026-12-19 | LLM: NVIDIA NIM через OpenAI SDK, модель `nvidia/nemotron-3.5-super-vl-120b-a12b` | Выбор заказчика; 120B MoE (12B active), есть в каталоге ключа |
| 2026-12-19 | ~~`nvidia/llama-3.1-nemotron-70b-instruct`~~ → `410 Gone` с 15.11.2026 | Модель EOL; бот слал fallback-заглушки, переключились на Super |
| 2026-12-19 | Fallback `nvidia/nemotron-3.5-lightning-30b-a3b` | Та же линейка, живая, быстрее/дешевле |
| 2026-12-19 | Отключаем thinking: `chat_template_kwargs.enable_thinking=false` | Иначе при `max_tokens=220` пустой `content` и fallback; с флагом 0.7–0.9 с и 0 reasoning-токенов |
| 2026-12-19 | Чистка ответов от формата переписки (`[HH:MM]`, `Имя (@user):`, эхо-строки) в `clean_reply` + правило в промпте | Модель иногда копировала служебный формат истории из промпта |
| 2026-12-19 | `/setbio`: реплай, числовой ID, `я <био>`, поиск `@user` среди писавших и админов чата; понятная подсказка вместо сухой справки | Telegram Bot API не умеет `@username → user_id`; для новых людей нужен ID или реплай |
| 2026-12-19 | Заметки о чате (`bot.chat_notes` + `/lore`, `/addlore`, `/clearlore`, приоритет БД) подмешиваются в системный промпт | Бот должен понимать локальные мемы и контекст шуток |
| 2026-12-19 | Разрешены мат и грязные шутки; `NSFW` убран из `blocked_topics` | Запрос заказчика; запреты остались на травлю, доксинг и политику |
| 2026-12-19 | Персона: пошлый/языкастый гремлин, чёрный юмор и мат приветствуются | Запрос «шутит по страшному, грязному» |
| 2026-12-19 | Function calling: `update_participant`, `add_chat_note`, `set_chat_notes` | Бот сам применяет просьбы изменить био/историю/контекст; проверено на Nemotron 3.5 Super и Lightning |
| 2026-12-19 | Био, `/delbio`, `/lore*` доступны всем участникам; `/users` показывает id/username/био | Запрос «кто угодно может менять кого угодно» |
| 2026-12-19 | Триггер без @ и реплая по `behavior.address_triggers` (осёл/осел/гремлин и формы) | Запрос заказчика |
| 2026-12-19 | `bot.chat_notes` исправлено на вложенность под `bot` в `config.yaml` | Раньше ключ лежал в корне и игнорировался pydantic |
| 2026-12-19 | В лог ошибок LLM добавлено тело ответа API и снижен шум httpx | Чтобы 410/429 сразу читались в journalctl |
| 2026-12-19 | Python 3.10+ (Docker — 3.12) | На VPS стоит 3.10.12, не тянем лишние рантаймы |
| 2026-12-19 | SQLite + `config.yaml` | История переживает рестарт, настройки правятся руками |
| 2026-12-19 | Одна группа, `allowed_chat_id` + `/bind` | По требованию заказчика; архитектура допускает расширение |
| 2026-12-19 | Триггеры: упоминание, реплай, рандом 7%, cooldown 20 с | Живое поведение без спама |
| 2026-12-19 | Персоны = участники (`bio`, `style`, `relationship`) | Заказчик хочет адресные подколы |
| 2026-12-19 | Мягкая модерация: мат и грязные шутки разрешены | Запрос заказчика; без травли/доксинга/политики (NSFW убран из блок-листа) |
| 2026-12-19 | Секреты в `.env`, поведение в `config.yaml` | Безопасность и удобство |
| 2026-12-19 | Инференс только удалённый (NVIDIA), VPS не нагружается моделью | Сервер 2.5 ГиБ, слабый; локальная модель не нужна |
| 2026-12-19 | Лимиты: 384 МБ RAM, 0.75 CPU, ротация логов 10 МБ × 3 | Факт RSS ~175–200 МБ в работе, запас есть |
| 2026-12-19 | ~~`meta/llama-3.1-8b-instruct`~~ → заменена на Nemotron 3.5 Lightning | Старый fallback тоже EOL |
| 2026-12-19 | На боевом VPS — **systemd + venv, без Docker** | Docker меняет iptables; на сервере уже VPN/прокси (hiddify, xray, haproxy) |
| 2026-12-19 | `/bind` разрешён создателю чата при непривязанном чате | Не нужен `owner_ids` до первой привязки |

## Инфраструктура (VPS)

- VPS заказчика (адрес не в репозитории): Ubuntu 22.04, 1 vCPU, 2.4 ГиБ RAM,
  9.2 ГБ свободно.
- Уже работают: hiddify, xray, haproxy (80/443), redis, mariadb.
- Docker **не ставим**. Бот установлен в `/opt/tg-gremlin-bot`, сервис
  `gremlin-bot.service` (enabled, сейчас остановлен — нет токена),
  пользователь `gremlin`, `.env` права `640 root:gremlin`.
- Замер на старте: импорт ~4.5 с CPU, RSS 80.8 МБ при `MemoryMax=384M`.
- Проверено в работе: RSS ~175–200 МБ, ответы модели 0.7–1.1 с
  (`llm ok ... fallback=False`), ошибок 410 больше нет.
- Проверено: без токена процесс выходит с кодом 2, `RestartPreventExitStatus=2`
  не даёт циклу перезапусков.
- Пароль сервера был прислан в чат — **сменить пароль и перейти на SSH-ключи**.

## Блокеры / известные вопросы

- ⛔ **Нет `BOT_TOKEN`** — до вставки в `/opt/tg-gremlin-bot/.env` бот не стартует.
- ⛔ **Нет `NVIDIA_API_KEY`** — заказчик впишет сам в `.env` на сервере.
- ⬜ `chat_id` группы неизвестен — привязка через `/bind` после добавления бота.
- ⬜ `personas.yaml` с реальными участниками ещё не заполнен.
- ⚠️ Privacy Mode у @BotFather должен быть выключен.

## Следующие шаги

1. Заказчик вписывает `BOT_TOKEN` и `NVIDIA_API_KEY` в `/opt/tg-gremlin-bot/.env`.
2. `systemctl start gremlin-bot`, проверить `journalctl -u gremlin-bot -f`.
3. Выключить Privacy Mode у @BotFather, добавить бота в группу.
4. Создатель чата пишет `/bind`.
5. Заполнить `personas.yaml`, проверить триггеры и био в бою (M7).

## Заметки по окружению

- Локально: Python 3.14.10, venv `.venv` установлен.
- На VPS: Python 3.10.12.
- `grep data/`, `.env`, `*.db` — не коммитим.

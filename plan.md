# Plan — Telegram-бот «Гремлин»

- **Дата:** 2026-12-19
- **Связанный документ:** [spec.md](./spec.md)
- **Оценка:** 7 этапов, ~6–9 рабочих сессий

## Целевая структура репозитория

```
tg-gremlin-bot/
├── spec.md
├── plan.md
├── progress.md
├── agents.md
├── README.md
├── .env.example
├── .gitignore
├── config.yaml
├── personas.example.yaml
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── deploy/
│   ├── gremlin-bot.service
│   └── install.sh
├── data/                      # sqlite, gitignored
├── src/gremlin/
│   ├── __init__.py
│   ├── __main__.py            # entrypoint: polling
│   ├── config.py              # pydantic-модели + загрузка YAML/.env
│   ├── logging_setup.py
│   ├── db.py                  # подключение, схема, миграции
│   ├── repositories.py        # messages / participants / settings / usage
│   ├── llm.py                 # AsyncOpenAI + NVIDIA, ретраи, usage
│   ├── prompts.py             # system prompt, форматирование контекста
│   ├── context.py             # окно 100 сообщений, token budget
│   ├── personas.py            # импорт personas.yaml, поиск участников
│   ├── triggers.py            # mention / reply / random / cooldown
│   ├── moderation.py          # лимиты, очистка ответа, fallback
│   ├── ratelimit.py           # per-chat лимиты
│   └── handlers/
│       ├── __init__.py
│       ├── chat.py            # приём сообщений, ответы
│       └── admin.py           # команды
└── tests/
    ├── test_config.py
    ├── test_db.py
    ├── test_context.py
    ├── test_triggers.py
    └── test_prompts.py
```

---

## M0. Скелет репозитория

**Задачи**

- [ ] `git init`, `.gitignore` (`.env`, `data/`, `__pycache__`, `.venv`, `*.db`).
- [ ] `pyproject.toml`: зависимости (`aiogram>=3.13,<4`, `aiosqlite`, `PyYAML`,
      `pydantic-settings`, `openai>=1.40`), dev (`pytest`, `pytest-asyncio`, `ruff`).
- [ ] `.env.example` (`BOT_TOKEN=`, `NVIDIA_API_KEY=`, `LOG_LEVEL=INFO`).
- [ ] `config.yaml` и `personas.example.yaml` по spec.
- [ ] `README.md`: запуск, требования BotFather (Privacy Mode off), `/bind`.
- [ ] `ruff` конфиг, `pytest` конфиг.

**Готово, когда:** `pip install -e .` проходит, `ruff check` чистый, структура
папок совпадает с планом.

---

## M1. Конфиг и логирование

**Задачи**

- [ ] `config.py`: pydantic-модели `TelegramConfig`, `LLMConfig`, `BehaviorConfig`,
      `BotConfig`, `ModerationConfig`, `AdminsConfig`, `AppConfig`.
- [ ] Загрузка `.env` + `config.yaml`, валидация, дефолты, человеческие ошибки.
- [ ] `logging_setup.py`: уровень из env, формат с timestamp/level/logger.
- [ ] Тесты: валидный конфиг, отсутствующий файл, битые типы, пустой токен.

**Готово, когда:** `python -c "from gremlin.config import load_config; ..."` валидирует
конфиг, тесты зелёные.

---

## M2. Хранилище

**Задачи**

- [ ] `db.py`: подключение aiosqlite, `PRAGMA journal_mode=WAL`, `foreign_keys`,
      инициализация схемы из spec §4.1, `schema_version`.
- [ ] `repositories.py`:
  - `add_message`, `get_recent_messages(chat_id, limit)`, `trim_messages`,
  - `upsert_participant`, `get_participant`, `get_participants_by_ids`,
  - `get_setting`/`set_setting`,
  - `log_usage`, `stats_today`.
- [ ] `personas.py`: импорт `personas.yaml` при старте (только отсутствующие),
      merge с БД.
- [ ] Тесты на временной БД: вставка/выборка/трим/upsert/импорт.

**Готово, когда:** все операции покрыты тестами, рестарт не теряет данные.

---

## M3. LLM, промпт и контекст

**Задачи**

- [ ] `llm.py`: `AsyncOpenAI(base_url, api_key)`, `chat_completion(messages)`,
      ретраи 2×, таймаут, возврат `(text, usage, latency_ms)`.
- [ ] `context.py`: выборка последних 100, обрезка сообщений до 300 символов,
      token budget 6000 (оценка len/4), гарантия последних 10.
- [ ] `prompts.py`:
  - system: персона + правила + запрещённые темы + дата/название чата;
  - блок био участников из окна (≤20);
  - формат истории `[HH:MM] Имя (@username): текст`, бот — `Гремлин:`;
  - few-shot 1–2 примера короткой реплики.
- [ ] `moderation.py`: очистка ответа (префиксы, кавычки), обрезка до 900,
      fallback-фразы.
- [ ] Тесты с мок-клиентом: промпт содержит био, не превышает бюджет, обрезка
      работает, ошибка → fallback.

**Готово, когда:** на фейковом LLM бот формирует валидный запрос и обрабатывает
ответ/ошибку; тесты зелёные.

---

## M4. Telegram-слой и триггеры

**Задачи**

- [ ] `__main__.py`: `Bot`, `Dispatcher`, регистрация роутеров, `start_polling`,
      graceful shutdown.
- [ ] Middleware: для каждого текстового сообщения — сохранить в БД (если чат
      разрешён и автор не бот).
- [ ] `triggers.py`: mention / reply-to-bot / random + cooldown + лимит 6/10 мин.
- [ ] `handlers/chat.py`: typing action, вызов LLM, отправка реплаем, разбивка
      > 4096, игнор чужих чатов, игнор ботов.
- [ ] `/bind` (owner), `/help`.
- [ ] Тесты триггеров: упоминание, реплай, рандом (seed), cooldown, лимит.

**Готово, когда:** в тестовой группе бот отвечает на упоминание и реплай, история
пишется в БД, чужие чаты игнорируются.

---

## M5. Админ-команды и модерация

**Задачи**

- [ ] Проверка прав: `getChatMember` (creator/administrator) или `owner_ids`.
- [ ] `/bio`, `/setbio`, `/delbio` (реплай или `@user`/id), валидация ввода.
- [ ] `/reset`, `/chance`, `/stats`, `/reload`.
- [ ] Лимиты: cooldown, `max_replies_per_10min`, `max_reply_chars`.
- [ ] Мягкая модерация в промпте + пост-фильтр (пустой/битый ответ → fallback).
- [ ] Тесты прав доступа и парсинга аргументов.

**Готово, когда:** админ меняет био и шанс без рестарта, не-админ получает отказ,
`/reset` очищает контекст.

---

## M6. Деплой

**Задачи**

- [x] `Dockerfile`: `python:3.12-slim`, non-root user, `pip install --no-cache-dir .`,
      `CMD`, без лишних пакетов в образе.
- [x] `docker-compose.yml`: `env_file: .env`, volume `./data:/app/data`,
      `restart: unless-stopped`, `logging` с ротацией (`max-size: 10m`, `max-file: 3`),
      лимиты `mem_limit: 384m`, `cpus: 0.75`, `pids_limit: 128`.
- [x] Systemd-вариант для боевого VPS: `deploy/gremlin-bot.service` +
      `deploy/install.sh` (venv, отдельный пользователь, лимиты, `ProtectSystem`).
- [x] Ежедневная `PRAGMA optimize` (asyncio-таск), ретеншн 500 сообщений/чат.
- [x] Инструкция деплоя и обновления в README.
- [x] Установлено на VPS: `/opt/tg-gremlin-bot`, сервис `gremlin-bot` enabled.
- [x] Замер на старте: RSS 80.8 МБ, импорт ~4.5 с CPU, выход с кодом 2 без токена.
- [x] Проверен в работе: RSS ~175–200 МБ, ответ модели ~0.7–1.1 с, `llm ok`,
      fallback не используется (`systemctl status`, `ps -o rss`).

**Готово, когда:** сервис поднимается одной командой, данные лежат в `data/`,
systemd перезапускает бота при падении.

---

## M7. Ручное QA и тюнинг

**Задачи**

- [ ] Прогнать критерии приёмки из spec §7 в реальной группе.
- [ ] Заполнить `personas.yaml` реальными участниками.
- [ ] Подкрутить персону/правила по ощущениям (тон, длина, частота).
- [ ] Проверить поведение при падении API (отключить ключ на 1 запрос).
- [ ] Обновить `progress.md`, зафиксировать known issues.

**Готово, когда:** все критерии приёмки выполнены, бот живёт в чате неделю без
ручного вмешательства.

---

## Порядок и зависимости

```
M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7
              └──────────┘
         M3 и M4 можно частично параллелить
```

## Definition of Done (для любого этапа)

1. Код соответствует структуре и стилю проекта, type hints, async.
2. Новые функции покрыты тестами (или объяснено, почему нет).
3. `ruff check` и `pytest` зелёные.
4. `progress.md` обновлён: статус, что сделано, что дальше.
5. Секреты не попали в код/логи/коммиты.

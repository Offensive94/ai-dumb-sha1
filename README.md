# Гремлин

Саркастичный Telegram-бот для одной групповой беседы. Помнит последние
100 сообщений, знает участников по `user_id` и краткой биографии, отвечает
на упоминания, реплаи и иногда вклинивается сам.

> Статус: **M0–M6 готовы, M7 в процессе**, 76 тестов зелёные. Бот работает на VPS.

## Как это устроено

- **Модель:** NVIDIA NIM, OpenAI-совместимый API
  (`nvidia/nemotron-3.5-super-vl-120b-a12b`). Инференс удалённый — VPS
  не тратит CPU/GPU на модель.
- **Стек:** Python 3.10+, aiogram 3, SQLite (aiosqlite), YAML, Docker (опционально).
- **Ресурсы (факт на VPS):** ~175–200 МБ RSS, CPU почти 0% в простое, всплеск
  на запрос ~1 с. Лимиты сервиса/контейнера — 384 МБ RAM / 0.75 CPU.

## Быстрый старт

```bash
cp .env.example .env          # вписать BOT_TOKEN и NVIDIA_API_KEY
cp personas.example.yaml personas.yaml

python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

ruff check .
pytest -q

python -m gremlin
```

Docker:

```bash
cp personas.example.yaml personas.yaml
docker compose up -d --build
docker compose logs -f
```

### Деплой на VPS (systemd, без Docker)

Для сервера, где уже работают другие сервисы (VPN, прокси, панели), Docker
лучше не ставить: он меняет iptables и может задеть чужую сеть. Бот ставится
как лёгкий systemd-сервис в venv.

```bash
rsync -av --exclude .venv --exclude data --exclude .git \
  ./ root@SERVER:/opt/tg-gremlin-bot/

ssh root@SERVER 'cd /opt/tg-gremlin-bot && bash deploy/install.sh'
ssh root@SERVER 'nano /opt/tg-gremlin-bot/.env'   # BOT_TOKEN + NVIDIA_API_KEY
ssh root@SERVER 'systemctl start gremlin-bot && journalctl -u gremlin-bot -f'
```

Обновление:

```bash
rsync -av --exclude .venv --exclude data --exclude .git \
  ./ root@SERVER:/opt/tg-gremlin-bot/
ssh root@SERVER 'cd /opt/tg-gremlin-bot && bash deploy/install.sh && systemctl restart gremlin-bot'
```

Лимиты сервиса: 384 МБ RAM, 75% одного CPU, `ProtectSystem=strict`,
запись только в `data/`.

## Настройка Telegram

1. Создай бота у [@BotFather](https://t.me/BotFather) и получи токен.
2. **Выключи Privacy Mode**, иначе бот не увидит сообщения группы:
   `/setprivacy` → выбрать бота → `Disable`.
3. Добавь бота в группу. Если бот уже был в группе — перезапусти его
   или удали и добавь заново, чтобы применился Privacy Mode.
4. Владелец (из `admins.owner_ids`) пишет в группе `/bind` — чат
   запоминается как единственный разрешённый.

## Команды

| Команда | Кто | Что делает |
|---|---|---|
| `/help` | все | справка |
| `/users` | все | список участников: имя, @username, id, био |
| `/bio` | все | показать био участника |
| `/setbio` | все | обновить био любого участника |
| `/delbio` | все | удалить био |
| `/reset` | админ | очистить контекст |
| `/chance` | админ | шанс случайного ответа |
| `/lore` | все | заметки о чате; `/lore <текст>` — заменить |
| `/addlore` | все | дописать строку в заметки о чате |
| `/clearlore` | все | очистить заметки о чате |
| `/stats` | админ | статистика |
| `/bind` | owner | привязать чат |
| `/reload` | owner | перечитать конфиг и personas |

Био и заметки можно менять не только командами, но и обычным текстом —
бот сам вызывает инструменты (`remember_fact`, `update_participant`,
`add_chat_note`, `set_chat_notes`):
- «Осёл, запиши в био @user, что он сварщик и боится собак»
- «Гремлин, запомни мем: Петя боится собак»
- «Осел, добавь в контекст чата, что учитель истории — Наталья Александровна»
- «Осёл, запомни, что Рамазан сын Натальи» — о человеке не из чата уйдёт в заметки

Бот не отказывается от просьб и не отвечает шаблонами вроде «не мой стиль»:
при повторе/отказе запрос автоматически повторяется, а старые шаблонные
реплики не подмешиваются в историю как пример. Ответы до 1600 символов,
`max_tokens=600`.

Обращение по имени/кличке без `@` и реплая тоже триггерит ответ: список
в `behavior.address_triggers` (`осёл`, `осел`, `гремлин` и их формы).

## Документация

- [spec.md](./spec.md) — требования и критерии приёмки
- [plan.md](./plan.md) — этапы M0–M7
- [progress.md](./progress.md) — статус и решения
- [agents.md](./agents.md) — правила для агентов и контрибьюторов

## Структура

```
src/gremlin/
├── __main__.py      # entrypoint (long polling)
├── app.py           # общее состояние, bind, reload
├── config.py        # YAML + .env → pydantic
├── db.py            # SQLite, схема, миграции
├── repositories.py  # запросы к БД
├── llm.py           # NVIDIA API
├── prompts.py       # системный промпт и контекст
├── context.py       # окно 100 сообщений
├── personas.py      # импорт bios
├── triggers.py      # когда отвечать
├── moderation.py    # обрезка, fallback
├── utils.py         # время и мелочи
└── handlers/        # aiogram-роутеры
deploy/
├── gremlin-bot.service
└── install.sh
```

## Безопасность

- Секреты только в `.env`, он в `.gitignore`.
- `data/` и `*.db` не коммитятся.
- Тексты сообщений не пишутся в логи на уровне INFO.

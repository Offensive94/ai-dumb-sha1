#!/usr/bin/env bash
# Установка бота на VPS без Docker: venv + systemd.
# Запускать от root из каталога проекта: bash deploy/install.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/tg-gremlin-bot}"
SERVICE_USER="${SERVICE_USER:-gremlin}"
SERVICE_NAME="${SERVICE_NAME:-gremlin-bot}"

if [[ $EUID -ne 0 ]]; then
    echo "Нужен root: sudo bash deploy/install.sh" >&2
    exit 1
fi

if [[ ! -f "$APP_DIR/pyproject.toml" ]]; then
    echo "Не найден $APP_DIR/pyproject.toml. Скопируй проект в $APP_DIR." >&2
    exit 1
fi

if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

echo "==> venv"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/python" -m pip install --quiet --upgrade pip
"$APP_DIR/.venv/bin/python" -m pip install --quiet "$APP_DIR"
rm -rf "$APP_DIR/build"

echo "==> каталоги и файлы"
mkdir -p "$APP_DIR/data"
if [[ ! -f "$APP_DIR/.env" ]]; then
    cp "$APP_DIR/.env.example" "$APP_DIR/.env"
    echo "Создан $APP_DIR/.env — впиши BOT_TOKEN и NVIDIA_API_KEY."
fi
if [[ ! -f "$APP_DIR/personas.yaml" ]]; then
    printf 'participants: []\n' > "$APP_DIR/personas.yaml"
fi

chown -R root:"$SERVICE_USER" "$APP_DIR"
chmod 640 "$APP_DIR/.env"
chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR/data"

echo "==> systemd"
sed "s|/opt/tg-gremlin-bot|$APP_DIR|g" \
    "$APP_DIR/deploy/gremlin-bot.service" > "/etc/systemd/system/$SERVICE_NAME.service"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME"

cat <<EOF

Готово. Дальше:
  1. nano $APP_DIR/.env        # BOT_TOKEN и NVIDIA_API_KEY
  2. systemctl start $SERVICE_NAME
  3. journalctl -u $SERVICE_NAME -f
EOF

#!/usr/bin/env bash
# Configuracao inicial do Tollbit na VPS (Ubuntu/Debian).
# Uso: sudo bash deploy/vps-setup.sh
set -euo pipefail

REPO_URL="https://github.com/henriseg92/tollbit.git"
APP_DIR="/opt/tollbit"

apt-get update -y
apt-get install -y git curl docker.io docker-compose-plugin

if [ ! -d "$APP_DIR/.git" ]; then
    git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"

docker compose up -d --build

echo ""
echo "OK: Tollbit rodando em /opt/tollbit (porta 8000)."
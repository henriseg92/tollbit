#!/usr/bin/env bash
# Tollbit deploy - VPS Ubuntu/Debian
# Uso: sudo bash deploy.sh seudominio.com seu@email.com
set -e
DOMAIN="$1"
ADMIN_EMAIL="$2"
if [ -z "$DOMAIN" ] || [ -z "$ADMIN_EMAIL" ]; then
  echo "Uso: sudo bash deploy.sh seudominio.com seu@email.com"
  exit 1
fi
apt=apt
if command -v sudo >/dev/null && [ "$(id -u)" != 0 ]; then apt="sudo apt"; fi

# 1. Docker
if ! command -v docker >/dev/null; then
  echo "[1/4] Instalando Docker..."
  $apt update -y
  $apt install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  OS_ID=$(. /etc/os-release && echo $ID)
  curl -fsSL https://download.docker.com/linux/$OS_ID/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/$OS_ID $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
  $apt update -y
  $apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# 2. Caddy (HTTPS automatico)
if ! command -v caddy >/dev/null; then
  echo "[2/4] Instalando Caddy..."
  $apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/deb.deb' | tee /etc/apt/sources.list.d/caddy-stable.list > /dev/null
  $apt update -y
  $apt install -y caddy
fi

# 3. Configura dominio
mkdir -p data
echo "[3/4] Configurando $DOMAIN..."
sed -i "s/seudominio.com/$DOMAIN/g" Caddyfile
grep -q "$DOMAIN" /etc/caddy/Caddyfile 2>/dev/null || true
install -m 0644 Caddyfile /etc/caddy/Caddyfile
systemctl reload caddy || systemctl restart caddy

# 4. Sobe a aplicacao
echo "[4/4] Build + start do Tollbit..."
export TOLLBIT_ADMIN_EMAILS="$ADMIN_EMAIL"
docker compose up -d --build

echo ""
echo "=================================================="
echo " Tollbit no ar: https://$DOMAIN"
echo " Admin: https://$DOMAIN/admin (email: $ADMIN_EMAIL)"
echo "=================================================="

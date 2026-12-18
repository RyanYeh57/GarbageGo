#!/bin/bash
# GarbageGo VM first-boot setup: Docker Engine + compose plugin, repo clone, .env, compose up.
# Idempotent: later boots only make sure Docker is running (containers use restart: unless-stopped).
set -euo pipefail
exec > >(tee -a /var/log/garbagego-startup.log) 2>&1

APP_DIR=/opt/garbagego
REPO_URL=https://github.com/RyanYeh57/GarbageGo.git

if ! command -v docker >/dev/null; then
  apt-get update
  apt-get install -y ca-certificates curl git
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
fi

if [ ! -d "$APP_DIR/.git" ]; then
  git clone --branch main "$REPO_URL" "$APP_DIR"
fi

cd "$APP_DIR"
if [ ! -f .env ]; then
  PW=$(openssl rand -hex 24)
  umask 077
  cat > .env <<EOF
# Server only. Never commit.
POSTGRES_USER=garbagego
POSTGRES_PASSWORD=$PW
POSTGRES_DB=garbagego

DATABASE_URL=postgresql+psycopg://garbagego:$PW@db:5432/garbagego
HOST_DATABASE_URL=postgresql+psycopg://garbagego:$PW@127.0.0.1:5432/garbagego
TEST_DATABASE_URL=postgresql+psycopg://garbagego:$PW@127.0.0.1:5432/garbagego_test

ANTHROPIC_API_KEY=
EOF
fi

docker compose up -d --build
echo "garbagego startup done: $(git rev-parse --short HEAD)"

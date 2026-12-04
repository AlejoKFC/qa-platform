#!/usr/bin/env bash
# Starts the whole app with Docker and, the first time only, loads the demo data.
# Safe to run again: `bash .devcontainer/start.sh`. Log: /tmp/qa-start.log
set -uo pipefail
cd "$(dirname "$0")/.."
exec > >(tee /tmp/qa-start.log) 2>&1

step() { printf '\n==> %s\n' "$1"; }
cli() { docker compose exec -T backend python -m app.cli "$@"; }

[ -f .env ] || bash .devcontainer/setup.sh

step "Waiting for Docker"
for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 2; done
docker info >/dev/null 2>&1 || { echo "Docker did not start. Rebuild the Codespace."; exit 1; }

step "Building and starting the containers (the first time takes a few minutes)"
docker compose up -d --build || { echo "docker compose failed: run 'docker compose logs'"; exit 1; }

step "Waiting for the API"
for _ in $(seq 1 90); do curl -fsS http://localhost:8000/health >/dev/null 2>&1 && break; sleep 2; done
curl -fsS http://localhost:8000/health >/dev/null 2>&1 || {
  echo "The API is not answering: run 'docker compose logs backend'"; exit 1;
}

if [ ! -f .devcontainer/.seeded ]; then
  step "Loading demo data (first start only)"
  cli seed-demo \
    && cli import-evaluations --campaign demo-ecommerce --file data/evaluations/demo-ecommerce.claude-chat.json \
    && cli import-evaluations --campaign demo-fintech --file data/evaluations/demo-fintech.claude-chat.json \
    && cli evaluate --campaign demo-ecommerce --limit 50 \
    && cli evaluate --campaign demo-fintech --limit 50 \
    && cli set-report-recipients --campaign demo-ecommerce --emails "qa.lead@example.com, ops.manager@example.com" \
    && touch .devcontainer/.seeded \
    || { echo "Demo data failed: run 'bash .devcontainer/start.sh' again"; exit 1; }
  step "Sending a first daily report to the test inbox"
  cli send-report --campaign demo-ecommerce || echo "(optional) the report could not be sent"
fi

base="${CODESPACE_NAME:+https://${CODESPACE_NAME}}"
domain="${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
step "Ready"
if [ -n "$base" ]; then
  echo "Web app:    ${base}-5173.${domain}"
  echo "Test inbox: ${base}-8025.${domain}"
else
  echo "Web app:    http://localhost:5173"
  echo "Test inbox: http://localhost:8025"
fi
echo "Users (password demo-1234-only): analista.ecommerce, analista.fintech; staff at #/staff: dev.demo, manager.demo"

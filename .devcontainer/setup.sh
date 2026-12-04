#!/usr/bin/env bash
# Creates .env from .env.example with random secrets. Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  echo ".env already exists: leaving it as is."
  exit 0
fi

db_password="$(openssl rand -hex 16)"
jwt_secret="$(openssl rand -hex 32)"
if [ -n "${CODESPACE_NAME:-}" ]; then
  app_url="https://${CODESPACE_NAME}-5173.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
else
  app_url="http://localhost:5173"
fi

sed -e "s/REPLACE_ME_db_password/${db_password}/g" \
    -e "s/REPLACE_ME_with_output_of_openssl_rand_hex_32/${jwt_secret}/" \
    -e "s#^APP_BASE_URL=.*#APP_BASE_URL=${app_url}#" \
    .env.example > .env
echo ".env created (random database password and JWT secret)."

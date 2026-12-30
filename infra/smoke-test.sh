#!/usr/bin/env bash
# Build the image and run the real production stack on this machine, then check it works.
# Usage, from the repo root (Git Bash on Windows; needs port 18431 free):
#   bash infra/smoke-test.sh
# It uses its own project name, port, image tag and throwaway volume, so it can't touch other
# containers or databases, and it removes only those. Tailscale isn't involved.
# shellcheck disable=SC2016  # Some $(...) below are quoted so they run inside the container instead.
set -euo pipefail
cd "$(dirname "$0")/.."

# Values from the shell win over .env, so no real secrets are used. The empty LLM_MODEL checks that
# an empty value still gives the app's default model. "$$" is this script's process number.
export DB_PASSWORD=smoke-test LLM_API_KEY="" LLM_MODEL="" APP_PORT=18431 IMAGE_TAG="smoke-$$"
IMAGE="ghcr.io/ajruplinger/accessible-sidewalk-map:$IMAGE_TAG"
SITE="http://127.0.0.1:$APP_PORT"

compose() {
  # MSYS_NO_PATHCONV stops Git Bash from rewriting container paths such as /srv/... into Windows
  # paths. It is set only here because Git Bash's curl does need /dev/null rewritten.
  MSYS_NO_PATHCONV=1 docker compose -p sidewalk-smoke-test -f infra/docker-compose.prod.yml "$@"
}

# Print PASS or FAIL for one command; any failure ends the script.
check() {
  local label=$1
  shift
  if "$@" > /dev/null 2>&1; then
    echo "PASS  $label"
  else
    echo "FAIL  $label"
    exit 1
  fi
}

# Runs on every exit, including failures: show logs if something broke, then delete everything.
cleanup() {
  local status=$?
  if [ "$status" -ne 0 ]; then compose logs --tail 40 || true; fi
  compose down --volumes --remove-orphans --timeout 3 > /dev/null 2>&1 || true
  docker image rm "$IMAGE" > /dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

in_app() { compose exec -T app sh -c "$1"; }
health_is_up() { [[ "$(curl -sf "$SITE/health")" == *'"status":"UP"'* ]]; }
only_on_localhost() { [ "$(docker port "$(compose ps -q app)")" = "8000/tcp -> 127.0.0.1:$APP_PORT" ]; }
is_compressed() {
  local headers
  headers=$(curl -sf -H "Accept-Encoding: gzip" -o /dev/null -D - "$SITE/openapi.json")
  [[ "$headers" == *"content-encoding: gzip"* ]]
}
# Print the status of one Ask request that seems to come from the given address. The question is
# blank, so it counts towards the rate limit but is never sent to a language model.
ask_as() {
  curl -s -o /dev/null -w '%{http_code}' -H "X-Forwarded-For: $1" \
    -H "Content-Type: application/json" -d '{"text":""}' "$SITE/api/ask"
}
visitors_are_limited_separately() {
  local _
  for _ in $(seq 10); do [ "$(ask_as 192.0.2.1)" = 200 ] || return 1; done
  [ "$(ask_as 192.0.2.1)" = 429 ] && [ "$(ask_as 192.0.2.2)" = 200 ]
}
no_published_port() { [ -z "$(docker port "$(compose ps -q "$1")")" ]; }
importer_not_started() { [ -z "$(compose --profile tools ps --all --quiet importer)" ]; }
tables_exist() {
  local count
  # Only count our tables: the PostGIS image has its own "edges" table in the "tiger" schema.
  count=$(compose exec -T db psql -U sidewalks -d sidewalks -Atc \
    "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('nodes', 'edges', 'places')")
  [ "$count" = 3 ]
}

docker build -f backend/Dockerfile -t "$IMAGE" .
compose up -d --wait --wait-timeout 240

check "/health answers UP" health_is_up
check "app is published on 127.0.0.1 only" only_on_localhost
check "large responses are compressed" is_compressed
check "each forwarded address has its own Ask limit" visitors_are_limited_separately
check "an empty LLM_MODEL means the default in config.py" in_app \
  'python -c "import os; from app.config import Settings; assert os.environ[\"LLM_MODEL\"] == Settings.model_fields[\"llm_model\"].default"'
check "migrations created the tables" tables_exist
check "app runs as a non-root user" in_app '[ "$(id -u)" -ne 0 ]'
check "app cannot change its own code" in_app '[ ! -w /srv/backend/app/main.py ]'
check "importer cache folders are writable" in_app '[ -w /srv/data ] && [ -w /srv/backend/data ]'
check "built frontend is in the image" in_app '[ -f /srv/frontend/dist/index.html ]'
check "tests and .env files are not in the image" in_app \
  '[ ! -e /srv/backend/tests ] && [ -z "$(find /srv -name ".env*")" ]'
check "database port is not published" no_published_port db
check "importer does not start by default" importer_not_started
echo "All smoke tests passed."

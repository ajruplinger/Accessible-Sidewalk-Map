#!/usr/bin/env bash
# Build the image and run the real production stack on this machine, then check it works.
# Usage, from the repo root (Git Bash on Windows; needs ports 80 and 443 free):
#   bash infra/smoke-test.sh
# It uses its own project name and throwaway volumes, so it can't touch other databases.
set -euo pipefail
cd "$(dirname "$0")/.."

# Values from the shell win over .env, so no real secrets are used. For the domain "localhost",
# Caddy signs its own certificate instead of asking Let's Encrypt.
export DOMAIN=localhost DB_PASSWORD=smoke-test LLM_API_KEY="" IMAGE_TAG=smoke-test
# Stop Git Bash from rewriting container paths such as /srv/... into Windows paths.
export MSYS_NO_PATHCONV=1

compose() {
  docker compose -p sidewalk-smoke-test -f infra/docker-compose.prod.yml "$@"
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
  exit "$status"
}
trap cleanup EXIT

in_app() { compose exec -T app sh -c "$1"; }
redirects_to_https() {
  [ "$(curl -s -o /dev/null -w '%{http_code}' http://localhost/health)" = 308 ]
}
health_is_up() { [[ "$(curl -ksf https://localhost/health)" == *'"status":"UP"'* ]]; }
no_published_port() { [ -z "$(docker port "$(compose ps -q "$1")")" ]; }
importer_not_started() { [ -z "$(compose --profile tools ps --all --quiet importer)" ]; }
tables_exist() {
  local count
  # Only count our tables: the PostGIS image has its own "edges" table in the "tiger" schema.
  count=$(compose exec -T db psql -U sidewalks -d sidewalks -Atc \
    "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('nodes', 'edges', 'places')")
  [ "$count" = 3 ]
}

docker build -f backend/Dockerfile \
  -t "ghcr.io/ajruplinger/accessible-sidewalk-map:$IMAGE_TAG" .
compose up -d --wait --wait-timeout 240

check "HTTPS /health answers UP through Caddy" health_is_up
check "HTTP redirects to HTTPS" redirects_to_https
check "migrations created the tables" tables_exist
check "app runs as a non-root user" in_app '[ "$(id -u)" -ne 0 ]'
check "app cannot change its own code" in_app '[ ! -w /srv/backend/app/main.py ]'
check "importer cache folders are writable" in_app '[ -w /srv/data ] && [ -w /srv/backend/data ]'
check "built frontend is in the image" in_app '[ -f /srv/frontend/dist/index.html ]'
check "tests and .env files are not in the image" in_app \
  '[ ! -e /srv/backend/tests ] && [ -z "$(find /srv -name ".env*")" ]'
check "database port is not published" no_published_port db
check "app port is not published" no_published_port app
check "importer does not start by default" importer_not_started
echo "All smoke tests passed."

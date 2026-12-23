#!/usr/bin/env bash
# Local campus system. With no data directory, use an isolated temporary demo.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
root="$PWD"
if [[ ! -f "$root/release.json" ]]; then command -v npm >/dev/null; fi
for required in uv initdb pg_ctl createdb psql openssl; do command -v "$required" >/dev/null; done
export CAMPUS_LOCAL_DIR="$(mktemp -d /tmp/campus-local.XXXXXXXX)"
export CAMPUS_LOCAL_DATA_DIR="${CAMPUS_LOCAL_DATA_DIR:-$CAMPUS_LOCAL_DIR}"
children=()
database_started=false
cleanup() {
  result=$?
  trap - EXIT
  for child in ${children[@]+"${children[@]}"}; do kill "$child" 2>/dev/null || true; done
  for child in ${children[@]+"${children[@]}"}; do wait "$child" 2>/dev/null || true; done
  if [[ "$result" != 0 ]]; then tail -n 40 "$CAMPUS_LOCAL_DIR"/*.log 2>/dev/null || true; fi
  if [[ "$database_started" == true ]]; then
    pg_ctl -D "$CAMPUS_LOCAL_DATA_DIR/pg" -m fast -w stop >/dev/null || exit "$result"
  fi
  python3 -c 'import shutil, sys; shutil.rmtree(sys.argv[1])' "$CAMPUS_LOCAL_DIR"
  exit "$result"
}
trap cleanup EXIT
trap 'exit 0' INT TERM
mkdir -p "$CAMPUS_LOCAL_DATA_DIR"
CAMPUS_LOCAL_DATA_DIR="$(cd "$CAMPUS_LOCAL_DATA_DIR" && pwd -P)"
if [[ -f "$CAMPUS_LOCAL_DATA_DIR/pg/postmaster.pid" ]]; then
  printf 'This local data directory already has a PostgreSQL process.\n' >&2
  exit 1
fi
export CAMPUS_LOCAL_HUB_PORT="${CAMPUS_LOCAL_HUB_PORT:-18000}"
export CAMPUS_LOCAL_M1_PORT="${CAMPUS_LOCAL_M1_PORT:-18001}"
export CAMPUS_LOCAL_WEB_PORT="${CAMPUS_LOCAL_WEB_PORT:-5173}"
export CAMPUS_LOCAL_MAIL_PORT="${CAMPUS_LOCAL_MAIL_PORT:-8025}"
export CAMPUS_LOCAL_SMTP_PORT="${CAMPUS_LOCAL_SMTP_PORT:-1025}"
export CAMPUS_LOCAL_HUB_URL="http://127.0.0.1:$CAMPUS_LOCAL_HUB_PORT"
export CAMPUS_LOCAL_M1_URL="http://127.0.0.1:$CAMPUS_LOCAL_M1_PORT"
export CAMPUS_LOCAL_WEB_URL="http://127.0.0.1:$CAMPUS_LOCAL_WEB_PORT"
export CAMPUS_DB_HOST="$CAMPUS_LOCAL_DIR" CAMPUS_DB_PORT=55432 CAMPUS_DB_USER=campus_local CAMPUS_DB_NAME=campus_local
export PGHOST="$CAMPUS_DB_HOST" PGPORT="$CAMPUS_DB_PORT" PGUSER="$CAMPUS_DB_USER"
export CAMPUS_LOCAL_DEMO_PASSWORD="Campus-local-demo-2026"
if [[ ! -f "$CAMPUS_LOCAL_DATA_DIR/postgres-password" ]]; then
  openssl rand -hex 24 > "$CAMPUS_LOCAL_DATA_DIR/postgres-password"
fi
if [[ ! -f "$CAMPUS_LOCAL_DATA_DIR/checkin-key" ]]; then
  openssl rand -hex 32 > "$CAMPUS_LOCAL_DATA_DIR/checkin-key"
fi
export CAMPUS_DB_PASSWORD="$(cat "$CAMPUS_LOCAL_DATA_DIR/postgres-password")"
export PGPASSWORD="$CAMPUS_DB_PASSWORD"
export CAMPUS_M1_SERVICE_TOKEN="$(openssl rand -hex 24)" CAMPUS_M3_SERVICE_TOKEN="$(openssl rand -hex 24)"
export CAMPUS_LOCAL_JOB_TOKEN="$(openssl rand -hex 24)"
export CAMPUS_M1_CHECKIN_CODE_SECRET="$(cat "$CAMPUS_LOCAL_DATA_DIR/checkin-key")"
export CAMPUS_M1_AUTH_MODE=disabled VITE_CAMPUS_LOCAL_SYSTEM=1
export CAMPUS_C_ENABLED=false CAMPUS_C_CONFIG_FILE="$CAMPUS_LOCAL_DIR/policy.json"
export CAMPUS_RESOURCE_HOST_CONFIG="$CAMPUS_LOCAL_DIR/resources.json"
export CAMPUS_RESOURCES_SERVICE_TOKEN=local-provisioning-only
export CAMPUS_DEV_BACKEND_URL="$CAMPUS_LOCAL_HUB_URL" CAMPUS_DEV_M1_URL="$CAMPUS_LOCAL_M1_URL"
export PYTHONPATH="$root/backend:$root/infra/runtime"
if [[ ! -f "$CAMPUS_LOCAL_DATA_DIR/pg/PG_VERSION" ]]; then
  initdb -D "$CAMPUS_LOCAL_DATA_DIR/pg" -U "$PGUSER" -A scram-sha-256 --pwfile="$CAMPUS_LOCAL_DATA_DIR/postgres-password" --no-locale -E UTF8 >/dev/null
fi
pg_ctl -D "$CAMPUS_LOCAL_DATA_DIR/pg" -l "$CAMPUS_LOCAL_DIR/db.log" -o "-h '' -k $PGHOST -p $PGPORT" -w start >/dev/null
database_started=true
if ! psql -d "$CAMPUS_DB_NAME" -Atqc 'SELECT 1' >/dev/null 2>&1; then
  createdb "$CAMPUS_DB_NAME"
fi
uv venv --python 3.13 "$CAMPUS_LOCAL_DIR/venv"
campus_python="$CAMPUS_LOCAL_DIR/venv/bin/python"
uv pip install --quiet --python "$campus_python" -r backend/requirements-dev.txt
cd backend
if [[ "${CAMPUS_LOCAL_MIGRATION:-upgrade}" == keep ]]; then
  actual="$(psql -d "$CAMPUS_DB_NAME" -Atqc 'SELECT version_num FROM alembic_version')"
  [[ "$actual" == "${CAMPUS_LOCAL_EXPECTED_SCHEMA:?A rollback needs a known existing schema}" ]]
else
  "$campus_python" -m alembic upgrade head
fi
"$campus_python" -m scripts.seed
cd "$root"
"$campus_python" infra/scripts/local-campus-config.py
export CAMPUS_RESOURCES_SERVICE_TOKEN="$(cat "$CAMPUS_LOCAL_DIR/resource-session")"
"$campus_python" -m uvicorn local_m1:create_app --factory --host 127.0.0.1 --port "$CAMPUS_LOCAL_M1_PORT" >"$CAMPUS_LOCAL_DIR/m1.log" 2>&1 & children+=("$!")
CAMPUS_C_ENABLED=true "$campus_python" -m uvicorn local_hub:create_app --factory --host 127.0.0.1 --port "$CAMPUS_LOCAL_HUB_PORT" >"$CAMPUS_LOCAL_DIR/hub.log" 2>&1 & children+=("$!")
"$campus_python" -m app.modules.m1_reservation.jobs --loop 60 >"$CAMPUS_LOCAL_DIR/booking-jobs.log" 2>&1 & children+=("$!")
"$campus_python" -m local_mailbox >"$CAMPUS_LOCAL_DIR/mail.log" 2>&1 & children+=("$!")
cd frontend
if [[ -f "$root/release.json" ]]; then
  export CAMPUS_LOCAL_RELEASE_ROOT="$root"
  "$campus_python" -m uvicorn local_web:create_app --factory --host 127.0.0.1 --port "$CAMPUS_LOCAL_WEB_PORT" >"$CAMPUS_LOCAL_DIR/frontend.log" 2>&1 & children+=("$!")
else
  if [[ ! -d node_modules ]]; then npm exec --yes --package=node@22 -- npm ci; fi
  campus_node="$(npm exec --yes --package=node@22 -- node -p 'process.execPath')"
  "$campus_node" node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$CAMPUS_LOCAL_WEB_PORT" >"$CAMPUS_LOCAL_DIR/frontend.log" 2>&1 & children+=("$!")
fi
cd "$root"
"$campus_python" - <<'PY'
import os, time
import httpx
for key in ("CAMPUS_LOCAL_HUB_URL", "CAMPUS_LOCAL_M1_URL", "CAMPUS_LOCAL_WEB_URL"):
    address = os.environ[key]
    for _ in range(100):
        try:
            if httpx.get(f"{address}/health/ready", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(.2)
    else:
        raise SystemExit(f"Local service did not become ready: {address}")
PY
printf '\n校园资源平台 %s/\n演示邮箱 http://127.0.0.1:%s/\n合成账号和初始口令见 docs/development-local-campus.md。Ctrl-C 关闭服务。\n' "$CAMPUS_LOCAL_WEB_URL" "$CAMPUS_LOCAL_MAIL_PORT"
while true; do
  curl --silent --fail --max-time 55 -X POST -H "Authorization: Bearer $CAMPUS_LOCAL_JOB_TOKEN" "$CAMPUS_LOCAL_HUB_URL/api/v1/local/jobs" >/dev/null || true
  for child in "${children[@]}"; do kill -0 "$child"; done
  sleep 3
done

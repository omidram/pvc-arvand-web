#!/usr/bin/env bash
# Load the official launch workbooks into the plant database, then start the site again.
#
# Copy every xlsx into ~/pvc-arvand-web/launch-files/ and run:
#   bash deploy/load-launch.sh
# Or point at another folder:
#   bash deploy/load-launch.sh /path/to/folder
#
# Shutdowns, voltage, amperage, laboratory results and Assembly Data are kept.
# The position queues (workflows, shop, segregation, membrane stock, recoating)
# are replaced by these files.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

INSTANCE="$ROOT/backend/instance"
LOG_DIR="$INSTANCE/logs"
DB="$INSTANCE/pvc_arvand.db"
BACK_PORT="${APP_API_PORT:-8010}"
FRONT_PORT="${APP_PUBLISH_PORT:-3000}"
RESTARTED=0
STOPPED=0
mkdir -p "$LOG_DIR" "$INSTANCE/backups" "$ROOT/launch-files"

export LANG="${LANG:-C.UTF-8}"
export LC_ALL="${LC_ALL:-C.UTF-8}"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export DATABASE_URL="sqlite:///${DB}"

say() { printf '\n== %s\n' "$*"; }

python_bin() {
  if [[ -x "$ROOT/backend/venv/bin/python" ]]; then
    echo "$ROOT/backend/venv/bin/python"
  elif [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
    echo "$ROOT/backend/.venv/bin/python"
  else
    echo "python3"
  fi
}

cmdline() {
  tr '\0' ' ' < "/proc/$1/cmdline" 2>/dev/null || true
}

is_app_pid() {
  local pid="$1" cmd cwd
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  [[ "$pid" -eq $$ || "$pid" -eq "${PPID:-0}" ]] && return 1
  [[ -d "/proc/$pid" ]] || return 1
  cmd="$(cmdline "$pid")"
  cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
  case "$cmd" in
    *python*|*uvicorn*|*next*|*node*) ;;
    *) return 1 ;;
  esac
  [[ "$cmd" == *"$ROOT"* || "$cwd" == "$ROOT"* || "$cmd" == *app.server* || "$cmd" == *app.main:app* ]]
}

port_pids() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -ltnp "sport = :$port" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' || true
  fi
  if command -v fuser >/dev/null 2>&1; then
    fuser -n tcp "$port" 2>/dev/null | tr ' ' '\n' || true
  fi
}

stop_app() {
  say "خاموش کردن برنامه تا پایگاه قفل نباشد"
  local pid
  local -a pids=()
  if [[ -f "$INSTANCE/backend.pid" ]]; then pids+=("$(cat "$INSTANCE/backend.pid")"); fi
  if [[ -f "$INSTANCE/frontend.pid" ]]; then pids+=("$(cat "$INSTANCE/frontend.pid")"); fi
  while read -r pid; do
    [[ -n "$pid" ]] && pids+=("$pid")
  done < <(port_pids "$BACK_PORT"; port_pids "$FRONT_PORT"; port_pids 8080; pgrep -f "$ROOT/(backend|frontend)" || true)
  local seen=" "
  if ((${#pids[@]})); then
    for pid in "${pids[@]}"; do
      [[ "$seen" == *" $pid "* ]] && continue
      is_app_pid "$pid" || continue
      seen+=" $pid "
      echo "توقف pid $pid"
      kill "$pid" 2>/dev/null || true
    done
  fi
  sleep 1
  for pid in $seen; do
    [[ -d "/proc/$pid" ]] || continue
    kill -9 "$pid" 2>/dev/null || true
  done
  rm -f "$INSTANCE/backend.pid" "$INSTANCE/frontend.pid"
  rm -f "$DB-wal" "$DB-shm"
  STOPPED=1
}

start_backend() {
  say "اجرای بک‌اند روی پورت ${BACK_PORT}"
  local py
  py="$(python_bin)"
  cd "$ROOT/backend"
  APP_HOST=0.0.0.0 \
  APP_PORT="$BACK_PORT" \
  DATABASE_URL="sqlite:///${DB}" \
  nohup "$py" -m app.server >> "$LOG_DIR/backend.log" 2>&1 &
  echo $! > "$INSTANCE/backend.pid"
  cd "$ROOT"
}

start_frontend() {
  say "اجرای فرانت‌اند روی پورت ${FRONT_PORT}"
  local next_bin="$ROOT/frontend/node_modules/next/dist/bin/next"
  if [[ ! -f "$next_bin" || ! -s "$ROOT/frontend/.next/BUILD_ID" ]]; then
    echo "فرانت‌اند ساخته نشده. اول bash deploy/update.sh را اجرا کنید." >&2
    return 1
  fi
  cd "$ROOT/frontend"
  PVC_BACKEND_URL="http://127.0.0.1:${BACK_PORT}" \
  nohup node "$next_bin" start -H 0.0.0.0 -p "$FRONT_PORT" >> "$LOG_DIR/frontend.log" 2>&1 &
  echo $! > "$INSTANCE/frontend.pid"
  cd "$ROOT"
}

restart_app() {
  [[ "$STOPPED" == 1 && "$RESTARTED" == 0 ]] || return 0
  RESTARTED=1
  start_backend || true
  start_frontend || true
}

trap restart_app EXIT

SRC="${1:-$ROOT/launch-files}"
if [[ ! -d "$SRC" ]]; then
  echo "پوشه فایل‌ها وجود ندارد: $SRC" >&2
  echo "فایل‌های اکسل را در این پوشه بگذارید: $ROOT/launch-files" >&2
  exit 1
fi

if [[ ! -f "$DB" ]]; then
  echo "پایگاه پیدا نشد: $DB" >&2
  exit 1
fi

stop_app

say "نسخه پشتیبان"
stamp="$(date +%Y%m%d_%H%M%S)"
cp -a "$DB" "$INSTANCE/backups/pre_launch_${stamp}.db"
echo "ذخیره شد: $INSTANCE/backups/pre_launch_${stamp}.db"

say "ورود داده‌های راه‌اندازی از $SRC"
py="$(python_bin)"
set +e
"$py" -u "$ROOT/backend/scripts/load_launch_day.py" --dir "$SRC"
code=$?
set -e

restart_app
if [[ "$code" -ne 0 ]]; then
  echo "ورود داده‌ها انجام نشد. پایگاه قبلی اینجاست: $INSTANCE/backups/pre_launch_${stamp}.db" >&2
  exit "$code"
fi
say "تمام شد. سایت: http://192.168.20.25:${FRONT_PORT}/"

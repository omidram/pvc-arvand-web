#!/usr/bin/env bash
# Plant server update. No Docker.
# Stops the program, pulls GitHub main, repairs SQLite, then starts the
# API (port 8010, only on the server), the website (port 3000), and checks both plus the database.
# Operators open http://192.168.20.25:3000/
#
#   bash deploy/update.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PHASE="${1:-}"
INSTANCE="$ROOT/backend/instance"
LOG_DIR="$INSTANCE/logs"
DB="$INSTANCE/pvc_arvand.db"
BACK_PORT="${APP_API_PORT:-8010}"
FRONT_PORT="${APP_PUBLISH_PORT:-3000}"
mkdir -p "$LOG_DIR" "$INSTANCE/backups"

if [[ ! -d "$ROOT/.git" ]]; then
  echo "این پوشه مخزن گیت نیست." >&2
  exit 1
fi

say() { printf '\n== %s\n' "$*"; }

python_bin() {
  if [[ -x "$ROOT/backend/venv/bin/python" ]]; then
    echo "$ROOT/backend/venv/bin/python"
  elif [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
    echo "$ROOT/backend/.venv/bin/python"
  else
    echo ""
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
    sudo -n ss -ltnp "sport = :$port" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' || true
  fi
  if command -v fuser >/dev/null 2>&1; then
    fuser -n tcp "$port" 2>/dev/null | tr ' ' '\n' || true
  fi
}

stop_app() {
  say "خاموش کردن برنامه"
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
      echo "توقف pid $pid — $(cmdline "$pid")"
      kill "$pid" 2>/dev/null || sudo -n kill "$pid" 2>/dev/null || true
    done
  fi
  sleep 1
  for pid in $seen; do
    [[ -d "/proc/$pid" ]] || continue
    echo "توقف اجباری pid $pid"
    kill -9 "$pid" 2>/dev/null || sudo -n kill -9 "$pid" 2>/dev/null || true
  done
  rm -f "$INSTANCE/backend.pid" "$INSTANCE/frontend.pid"
  sleep 1
}

repair_db() {
  say "بررسی پایگاه داده"
  if [[ ! -f "$DB" ]]; then
    echo "فایل پایگاه پیدا نشد: $DB" >&2
    exit 1
  fi
  local py
  py="$(python_bin)"
  [[ -n "$py" ]] || py="python3"
  "$py" - "$DB" <<'PY'
import sqlite3, sys
from pathlib import Path
live = Path(sys.argv[1])

def probe(path: Path):
    try:
        con = sqlite3.connect(str(path), timeout=30)
        try:
            con.execute("PRAGMA mmap_size=0")
            con.execute("PRAGMA busy_timeout=30000")
            users = con.execute("SELECT count(*) FROM users").fetchone()[0]
            shutdowns = con.execute("SELECT count(*) FROM shutdowns").fetchone()[0]
            mode = con.execute("PRAGMA journal_mode").fetchone()
            if mode and str(mode[0]).lower() == "wal":
                con.execute("PRAGMA journal_mode=DELETE")
                print("journal switched to DELETE")
        finally:
            con.close()
    except Exception as exc:
        print(f"unreadable: {exc}")
        return str(exc)
    print(f"users={users} shutdowns={shutdowns}")
    return None

err = probe(live)
if err and ("disk i/o" in err.lower() or "malformed" in err.lower() or "readonly" in err.lower()):
    for suffix in ("-journal", "-wal", "-shm"):
        side = Path(str(live) + suffix)
        if not side.is_file():
            continue
        aside = Path(str(side) + ".aside")
        if aside.exists():
            aside.unlink()
        print(f"moved {side.name} aside")
        side.replace(aside)
    err = probe(live)
if err:
    raise SystemExit(2)
PY
}

# Keep the last ten pre-update copies. Keeping only the newest one deleted last
# night's good database as soon as the next update copied the damaged file.
prune_old_pre_updates() {
  local dir="$INSTANCE/backups"
  [ -d "$dir" ] || return 0
  local keep=10 path
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    if (( keep > 0 )); then
      keep=$((keep - 1))
      continue
    fi
    echo "حذف کپی قدیمی آپدیت → $path"
    rm -f "$path"
  done < <(ls -1t "$dir"/pre_update_*.db 2>/dev/null || true)
}

snapshot_db() {
  local free_kb db_kb stamp dest
  prune_old_pre_updates
  free_kb="$(df -Pk "$INSTANCE" | awk 'NR==2 {print $4}')"
  db_kb="$(du -k "$DB" | awk '{print $1}')"
  rm -f "$INSTANCE/last-snapshot.txt"
  if (( free_kb < db_kb + 500000 )); then
    echo "فضای دیسک برای یک کپی کامل از پایگاه کافی نیست. آپدیت انجام نشد تا اگر داده خراب شد بشود برگرداند." >&2
    return 1
  fi
  stamp="$(date +%Y%m%d_%H%M%S)"
  dest="$INSTANCE/backups/pre_update_${stamp}.db"
  echo "نسخه پشتیبان → $dest"
  cp -a "$DB" "$dest"
  printf '%s\n' "$dest" > "$INSTANCE/last-snapshot.txt"
}

git_sync() {
  say "گرفتن آخرین نسخه از گیت‌هاب"
  mkdir -p "$ROOT/.git/info" "$INSTANCE/backups/sidecar-keep"
  grep -qxF 'backend/instance/' "$ROOT/.git/info/exclude" 2>/dev/null || echo 'backend/instance/' >> "$ROOT/.git/info/exclude"
  # The live journal must not block the pull, and git must not write its old copy back.
  local base
  for base in pvc_arvand.db-wal pvc_arvand.db-shm; do
    if [[ -f "$INSTANCE/$base" ]]; then
      cp -a "$INSTANCE/$base" "$INSTANCE/backups/sidecar-keep/$base"
      rm -f "$INSTANCE/$base"
    fi
    if git ls-files --error-unmatch "backend/instance/$base" >/dev/null 2>&1; then
      git update-index --no-skip-worktree "backend/instance/$base" 2>/dev/null || true
      git checkout -- "backend/instance/$base" 2>/dev/null || true
    fi
  done
  git fetch origin
  git pull --ff-only origin main
  rm -f "$INSTANCE/pvc_arvand.db-wal" "$INSTANCE/pvc_arvand.db-shm"
}

install_backend() {
  say "نصب بک‌اند"
  local py
  py="$(python_bin)"
  if [[ -z "$py" ]]; then
    python3 -m venv "$ROOT/backend/venv"
    py="$ROOT/backend/venv/bin/python"
  fi
  if ! "$py" -m pip install -q -r "$ROOT/backend/requirements.txt"; then
    echo "نصب کامل وابستگی‌ها نشد؛ نسخه بدون درایور Access نصب می‌شود."
    "$py" -m pip install -q -r "$ROOT/backend/requirements-docker.txt"
  fi
}

frontend_build_ok() {
  [[ -s "$ROOT/frontend/.next/BUILD_ID" ]]
}

build_frontend() {
  say "ساخت فرانت‌اند"
  if ! command -v npm >/dev/null 2>&1; then
    echo "npm نصب نیست. روی سرور: sudo apt-get install -y nodejs npm" >&2
    return 1
  fi
  local prev="$ROOT/frontend/.next.previous" log="$LOG_DIR/frontend-build.log" code
  rm -rf "$prev"
  if frontend_build_ok; then
    mv "$ROOT/frontend/.next" "$prev"
  fi
  set +e
  (
    cd "$ROOT/frontend"
    npm install --silent
    NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=2048}" \
    NEXT_PUBLIC_SAME_ORIGIN=1 \
    PVC_BACKEND_URL="http://127.0.0.1:${BACK_PORT}" \
      npm run build
  ) >"$log" 2>&1
  code=$?
  set -e
  if [[ "$code" -eq 0 ]] && frontend_build_ok; then
    rm -rf "$prev"
    return 0
  fi
  echo "ساخت فرانت‌اند ناموفق بود. آخر لاگ ساخت:" >&2
  tail -n 60 "$log" >&2 || true
  if [[ -s "$prev/BUILD_ID" ]]; then
    rm -rf "$ROOT/frontend/.next"
    mv "$prev" "$ROOT/frontend/.next"
    echo "همان نسخه قبلی فرانت‌اند اجرا می‌شود."
    return 0
  fi
  return 1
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
  if ! frontend_build_ok; then
    echo "بیلد فرانت‌اند وجود ندارد. next start بدون .next/BUILD_ID اجرا نمی‌شود." >&2
    exit 1
  fi
  cd "$ROOT/frontend"
  local next_bin="$ROOT/frontend/node_modules/next/dist/bin/next"
  if [[ ! -f "$next_bin" ]]; then
    echo "خروجی فرانت ساخته نشده است." >&2
    exit 1
  fi
  PVC_BACKEND_URL="http://127.0.0.1:${BACK_PORT}" \
  nohup node "$next_bin" start -H 0.0.0.0 -p "$FRONT_PORT" >> "$LOG_DIR/frontend.log" 2>&1 &
  echo $! > "$INSTANCE/frontend.pid"
  cd "$ROOT"
}

wait_http() {
  local url="$1" tries="${2:-40}" i
  for i in $(seq 1 "$tries"); do
    if curl -fsS -m 3 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

db_login_ok() {
  local port="$1" code body
  body="$LOG_DIR/login-check.json"
  code="$(curl -sS -m 20 -o "$body" -w '%{http_code}' \
    -X POST "http://127.0.0.1:${port}/api/auth/login" \
    -H 'Content-Type: application/json' \
    -d '{"username":"__healthcheck__","password":"x"}' || true)"
  if [[ "$code" == "401" || "$code" == "400" || "$code" == "422" ]]; then
    return 0
  fi
  echo "ورود آزمایشی روی پورت ${port} کد ${code} برگرداند." >&2
  cat "$body" >&2 || true
  return 1
}

check_all() {
  say "بررسی سلامت"
  wait_http "http://127.0.0.1:${BACK_PORT}/health" 180 || {
    echo "بک‌اند بالا نیامد. آخر لاگ:" >&2
    tail -n 40 "$LOG_DIR/backend.log" >&2 || true
    exit 1
  }
  db_login_ok "$BACK_PORT" || {
    echo "پایگاه از داخل بک‌اند خوانده نمی‌شود." >&2
    tail -n 40 "$LOG_DIR/backend.log" >&2 || true
    exit 1
  }
  wait_http "http://127.0.0.1:${FRONT_PORT}/" || {
    echo "فرانت‌اند بالا نیامد. آخر لاگ:" >&2
    tail -n 40 "$LOG_DIR/frontend.log" >&2 || true
    exit 1
  }
  db_login_ok "$FRONT_PORT" || {
    echo "فرانت‌اند به بک‌اند وصل نیست." >&2
    tail -n 20 "$LOG_DIR/frontend.log" >&2 || true
    exit 1
  }
  echo "بک‌اند سالم است: http://127.0.0.1:${BACK_PORT}/health"
  echo "سایت سالم است: http://192.168.20.25:${FRONT_PORT}/"
  echo "پایگاه خوانده شد و درخواست ورود به آن پاسخ داد."
}

if [[ "$PHASE" != "--run" ]]; then
  exec 9>"$INSTANCE/update.lock"
  if command -v flock >/dev/null 2>&1 && ! flock -n 9; then
    # The previous update left this lock open inside the running server.
    # Stopping the app closes that handle. A real second update.sh still owns it.
    echo "قفل آپدیت از اجرای قبلی مانده. برنامه متوقف می‌شود و آپدیت ادامه پیدا می‌کند."
    stop_app
    if ! flock -n 9; then
      echo "یک آپدیت دیگر در حال اجراست. صبر کنید تا تمام شود، بعد دوباره bash deploy/update.sh را بزنید." >&2
      exit 1
    fi
  fi
  stop_app
  if ! repair_db; then
    echo "پایگاه داده هنوز باز نمی‌شود. برنامه اجرا نشد تا داده کارخانه بازنویسی نشود." >&2
    exit 1
  fi
  if ! snapshot_db; then
    echo "نسخه پشتیبان قبل از آپدیت گرفته نشد. برنامه با همان پایگاه قبلی دوباره اجرا می‌شود." >&2
    start_backend
    start_frontend
    exit 1
  fi
  if ! git_sync; then
    echo "گیت به‌روز نشد. همان نسخه قبلی دوباره اجرا می‌شود." >&2
  fi
  exec bash "$ROOT/deploy/update.sh" --run
fi

# The lock must stay with this script only. Backend and frontend used to inherit
# it, so every later update thought another update was still running.
if { true >&9; } 2>/dev/null; then
  py="$(python_bin)"
  [[ -n "$py" ]] || py="python3"
  "$py" -c 'import fcntl; fcntl.fcntl(9, fcntl.F_SETFD, fcntl.FD_CLOEXEC)' 2>/dev/null || true
fi

load_bundled_launch() {
  local zip="$ROOT/docs/plant-data/launch/all-files.zip"
  local stamp="$INSTANCE/launch-bundle.done"
  local py backup
  if [[ ! -f "$zip" ]]; then
    echo "زیپ راه‌اندازی کنار برنامه نیست. پایگاه دست نخورده می‌ماند."
    return 0
  fi
  want="v2.98"
  have=""
  if [[ -f "$stamp" ]]; then
    have="$(tr -d '[:space:]' < "$stamp")"
  fi
  if [[ "$have" == "$want" ]]; then
    echo "فایل‌های اکسل راه‌اندازی قبلاً وارد پایگاه شده‌اند. دوباره پاک نمی‌شوند."
    return 0
  fi
  py="$(python_bin)"
  [[ -n "$py" ]] || py="python3"
  backup=""
  if [[ -f "$INSTANCE/last-snapshot.txt" ]]; then
    backup="$(head -n 1 "$INSTANCE/last-snapshot.txt")"
  fi
  if [[ -z "$backup" || ! -f "$backup" ]]; then
    echo "نسخه پشتیبان همین آپدیت پیدا نشد. فایل‌ها وارد نشدند تا پایگاه بی‌پشتیبان عوض نشود." >&2
    return 1
  fi
  say "ورود یکجای فایل‌های اکسل به پایگاه"
  echo "اگر ورود خراب شود، پایگاه از این نسخه برمی‌گردد: $backup"
  export DATABASE_URL="sqlite:///${DB}"
  export PYTHONUTF8=1
  export PYTHONIOENCODING=utf-8
  export LANG="${LANG:-C.UTF-8}"
  export LC_ALL="${LC_ALL:-C.UTF-8}"
  rm -f "$DB-wal" "$DB-shm"
  if "$py" -u "$ROOT/backend/scripts/load_launch_day.py" --zip "$zip"; then
    printf '%s\n' "$want" > "$stamp"
    echo "فایل‌های زیپ وارد پایگاه شد. شات‌دان، ولتاژ و آزمایشگاه ماند."
    return 0
  fi
  echo "ورود فایل‌ها ناموفق بود." >&2
  if [[ -n "${backup:-}" && -f "$backup" ]]; then
    echo "پایگاه به نسخهٔ قبل از ورود برمی‌گردد: $backup"
    cp -a "$backup" "$DB"
    rm -f "$DB-wal" "$DB-shm"
  fi
  return 1
}

install_backend
if ! build_frontend; then
  echo "ساخت فرانت‌اند ناموفق بود و نسخه قبلی سالمی هم نمانده. برنامه اجرا نشد." >&2
  exit 1
fi
if ! load_bundled_launch; then
  echo "ورود خودکار انجام نشد. برنامه با پایگاه قبلی بالا می‌آید." >&2
fi

load_assembly_coatings() {
  local zip="$ROOT/docs/plant-data/launch/all-files.zip"
  local stamp="$INSTANCE/launch-assembly-coatings.done"
  local want="v2.99"
  local py have
  if [[ ! -f "$zip" ]]; then
    echo "زیپ اسمبلی‌دیتا کنار برنامه نیست."
    return 0
  fi
  have=""
  if [[ -f "$stamp" ]]; then
    have="$(tr -d '[:space:]' < "$stamp")"
  fi
  if [[ "$have" == "$want" ]]; then
    echo "اسمبلی‌دیتا با قانون شرکت پوشش‌دهنده قبلاً وارد شده است."
    return 0
  fi
  py="$(python_bin)"
  [[ -n "$py" ]] || py="python3"
  say "ورود دوبارهٔ اسمبلی‌دیتا با قانون شرکت پوشش‌دهنده"
  export DATABASE_URL="sqlite:///${DB}"
  export PYTHONUTF8=1
  export PYTHONIOENCODING=utf-8
  export LANG="${LANG:-C.UTF-8}"
  export LC_ALL="${LC_ALL:-C.UTF-8}"
  rm -f "$DB-wal" "$DB-shm"
  if "$py" -u "$ROOT/backend/scripts/load_launch_day.py" --zip "$zip" --only elements; then
    printf '%s\n' "$want" > "$stamp"
    echo "اسمبلی‌دیتا و گروه‌ها از روی شرکت پوشش‌دهنده به‌روز شد."
    return 0
  fi
  echo "ورود اسمبلی‌دیتا انجام نشد. صف‌ها و بقیهٔ جدول‌ها دست نخورده ماند." >&2
  return 1
}

if ! load_assembly_coatings; then
  echo "به‌روزرسانی شرکت پوشش‌دهنده انجام نشد. برنامه بالا می‌آید." >&2
fi

load_bundled_tafkik() {
  local xlsx="$ROOT/docs/plant-data/TAFKIK.xlsx"
  local stamp="$INSTANCE/launch-tafkik.sha"
  local py have sum
  if [[ ! -f "$xlsx" ]]; then
    echo "فایل تفکیک کنار برنامه نیست."
    return 0
  fi
  sum="$(sha256sum "$xlsx" | awk 'NR==1 {print $1}')"
  have=""
  if [[ -f "$stamp" ]]; then
    have="$(tr -d '[:space:]' < "$stamp")"
  fi
  if [[ -n "$sum" && "$have" == "$sum" ]]; then
    echo "همین فایل تفکیک قبلاً وارد پایگاه شده است."
    return 0
  fi
  py="$(python_bin)"
  [[ -n "$py" ]] || py="python3"
  say "ورود فایل تفکیک"
  export DATABASE_URL="sqlite:///${DB}"
  export PYTHONUTF8=1
  export PYTHONIOENCODING=utf-8
  export LANG="${LANG:-C.UTF-8}"
  export LC_ALL="${LC_ALL:-C.UTF-8}"
  rm -f "$DB-wal" "$DB-shm"
  if "$py" -u "$ROOT/backend/scripts/load_launch_day.py" --tafkik "$xlsx"; then
    printf '%s\n' "$sum" > "$stamp"
    echo "تفکیک وارد شد. ردیف‌های فایل‌های راه‌اندازی ماند."
    return 0
  fi
  echo "ورود تفکیک انجام نشد. بقیهٔ پایگاه دست نخورده ماند." >&2
  return 1
}

if ! load_bundled_tafkik; then
  echo "به‌روزرسانی تفکیک انجام نشد. برنامه بالا می‌آید." >&2
fi
start_backend
wait_http "http://127.0.0.1:${BACK_PORT}/health" 180 || {
  echo "بک‌اند قبل از فرانت‌اند بالا نیامد. اگر لاگ هنوز روی شروع برنامه است، چند دقیقه صبر کنید و دوباره همین دستور را نزنید تا استارت تمام شود. آخر لاگ:" >&2
  tail -n 40 "$LOG_DIR/backend.log" >&2 || true
  exit 1
}
start_frontend
check_all
say "آپدیت تمام شد. از این به بعد فقط همین دستور را اجرا کنید: bash deploy/update.sh"

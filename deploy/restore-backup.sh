#!/usr/bin/env bash
# Put one backup file back as the live database.
# The database that is live now is copied aside first, so this restore can be undone.
#
#   bash deploy/restore-backup.sh backend/instance/backups/pre_update_20261227_180717.db
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

INSTANCE="$ROOT/backend/instance"
DB="$INSTANCE/pvc_arvand.db"
SRC="${1:-}"

if [[ -z "$SRC" ]]; then
  echo "مسیر فایل پشتیبان را بدهید." >&2
  exit 1
fi
if [[ "$SRC" != /* ]]; then
  SRC="$ROOT/$SRC"
fi
if [[ ! -f "$SRC" ]]; then
  echo "فایل پشتیبان پیدا نشد: $SRC" >&2
  exit 1
fi
if [[ ! -f "$DB" ]]; then
  echo "پایگاه فعلی پیدا نشد: $DB" >&2
  exit 1
fi

mkdir -p "$INSTANCE/backups"
stamp="$(date +%Y%m%d_%H%M%S)"
keep="$INSTANCE/backups/before_restore_${stamp}.db"
echo "پایگاه فعلی کنار گذاشته می‌شود: $keep"
cp -a "$DB" "$keep"

stop_app() {
  local pid
  if [[ -f "$INSTANCE/backend.pid" ]]; then
    pid="$(cat "$INSTANCE/backend.pid")"
    kill "$pid" 2>/dev/null || true
  fi
  if [[ -f "$INSTANCE/frontend.pid" ]]; then
    pid="$(cat "$INSTANCE/frontend.pid")"
    kill "$pid" 2>/dev/null || true
  fi
  sleep 2
}

stop_app
cp -a "$SRC" "$DB"
rm -f "$DB-wal" "$DB-shm" "$INSTANCE/pvc_arvand.db-wal" "$INSTANCE/pvc_arvand.db-shm"
echo "پایگاه از این فایل برگشت: $SRC"
echo "برای اجرای دوباره: bash deploy/update.sh"

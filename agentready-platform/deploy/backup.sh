#!/usr/bin/env bash
# Encrypted backups of the three databases and the store data (restic).
#   once               back up now, drop old backups, check the repository
#   schedule           back up daily at 02:30 UTC, and prove once a week that the newest backup restores
#   list               show the backups
#   verify [id]        restore into temporary databases, then delete them; nothing live changes
#   restore [id]       replace the live databases and store data (use `make restore`, it stops the services first)
#   status             succeeds when the last backup is younger than 26 hours
set -euo pipefail
umask 077

STATE=${BACKUP_STATE:-/state}
STORE=${STORE_DATA:-/store-data}
WORK=$(mktemp -d "${TMPDIR:-/tmp}/ar-backup.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
declare -A OWNER=([commerceflow]=commerceflow [knowledgecore]=knowledgecore [platform]=gateway)
DATABASES=(commerceflow knowledgecore platform)

export PGOPTIONS="-c client_min_messages=warning"

say() { echo "$(date -u +%FT%TZ) $*" >&2; }
sql() { psql -qAt -v ON_ERROR_STOP=1 "$@"; }
age() { [ -f "$STATE/$1" ] && echo $(($(date +%s) - $(cat "$STATE/$1"))) || echo 999999999; }
ping() { # tells an outside monitor, for example healthchecks.io, how it went
  [ -z "${BACKUP_PING_URL:-}" ] || curl -fsS -m 10 --retry 3 -o /dev/null "$BACKUP_PING_URL$1" || say "monitor not reached"
}

open_repository() {
  : "${BACKUP_PASSWORD:?missing BACKUP_PASSWORD: run make env}"
  export RESTIC_PASSWORD=$BACKUP_PASSWORD RESTIC_REPOSITORY=${BACKUP_REPOSITORY:-/backups}
  export RESTIC_CACHE_DIR=$STATE/cache RESTIC_PROGRESS_FPS=0
  mkdir -p "$STATE"
  exec 9>"$STATE/lock"
  flock -w 600 9 || { say "another backup is still running"; exit 1; }
  restic cat config >/dev/null 2>"$WORK/open.log" || {
    if grep -qi "wrong password" "$WORK/open.log"; then
      say "BACKUP_PASSWORD does not open this repository. Use the password from when the backups were made."; exit 1
    fi
    [ "$1" = create ] || { say "no backups found in $RESTIC_REPOSITORY"; tail -n 3 "$WORK/open.log" >&2; exit 1; }
    restic init >/dev/null
    say "new encrypted repository in $RESTIC_REPOSITORY"
  }
  restic unlock >/dev/null 2>&1 || true # only locks left behind by a killed run
}

backup() { # tag: agentready, or before-restore for the copy that a restore makes first
  open_repository create
  mkdir -p "$WORK/agentready"
  for name in "${DATABASES[@]}"; do
    # Uncompressed: restic compresses, and stores unchanged parts only once.
    pg_dump -Fc -Z0 -d "$name" -f "$WORK/agentready/$name.dump"
    pg_restore --list "$WORK/agentready/$name.dump" >/dev/null
  done
  cp -a "$STORE" "$WORK/agentready/store-data"
  (cd "$WORK" && restic backup --quiet --host agentready --tag "$1" agentready)
  # Every backup of the last two days, then one a day and one a week. After about a month, data that was
  # deleted in the product is gone from the backups too.
  restic forget --quiet --host agentready --tag agentready --group-by host --keep-within 2d --keep-daily 7 --keep-weekly 4
  restic forget --quiet --host agentready --tag before-restore --group-by host --keep-within 30d --prune
  restic check --quiet
  rm -rf "$WORK/agentready"
  if [ "$1" = agentready ]; then date +%s > "$STATE/last-backup"; fi
  say "backup finished"
}

snapshot_id() {
  local found
  if [ "$1" = latest ]; then
    found=$(restic snapshots --json --host agentready --tag agentready latest 2>/dev/null || true)
  else
    found=$(restic snapshots --json "$1" 2>/dev/null || true)
  fi
  found=$(grep -o '"short_id":"[^"]*"' <<<"$found" | tail -n 1 | cut -d'"' -f4 || true)
  [ -n "$found" ] || { say "backup $1 not found, see: make backup-list"; exit 1; }
  echo "$found"
}

unpack() {
  rm -rf "$WORK/restored"
  restic restore --quiet "$1" --target "$WORK/restored"
  FILES=$(dirname "$(find "$WORK/restored" -name platform.dump | head -n 1)")
  for name in "${DATABASES[@]}"; do [ -s "$FILES/$name.dump" ] || { say "$name is missing in backup $1"; exit 1; }; done
}

# Loads every database under a temporary name first. A broken backup never touches the live data.
load() {
  for name in "${DATABASES[@]}"; do
    sql -d postgres -c "DROP DATABASE IF EXISTS \"$name$1\" WITH (FORCE)" -c "CREATE DATABASE \"$name$1\" OWNER \"${OWNER[$name]}\""
    pg_restore --exit-on-error -d "$name$1" "$FILES/$name.dump"
    tables=$(sql -d "$name$1" -c "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')")
    [ "$tables" -gt 0 ] || { say "$name came back empty"; exit 1; }
    say "$name: $tables tables"
  done
}

verify() {
  open_repository existing
  local id; id=$(snapshot_id "${1:-latest}")
  unpack "$id"
  load _verify
  for name in "${DATABASES[@]}"; do sql -d postgres -c "DROP DATABASE \"${name}_verify\" WITH (FORCE)"; done
  rm -rf "$WORK/restored"
  date +%s > "$STATE/last-verify"
  say "backup $id restores correctly"
}

restore() {
  open_repository existing
  local id people; id=$(snapshot_id "${1:-latest}")
  people=$(sql -d platform -c "SELECT count(*) FROM users" 2>/dev/null || echo 0)
  if [ "$people" -gt 0 ]; then
    say "saving the present state first"
    exec 9>&-
    "$0" once before-restore
    open_repository existing
  fi
  unpack "$id"
  load _restored
  for name in "${DATABASES[@]}"; do
    sql -d postgres -c "DROP DATABASE IF EXISTS \"$name\" WITH (FORCE)" -c "ALTER DATABASE \"${name}_restored\" RENAME TO \"$name\""
  done
  find "$STORE" -mindepth 1 -delete
  cp -a "$FILES/store-data/." "$STORE/"
  say "restored backup $id"
}

schedule() {
  while true; do
    if [ "$(age last-backup)" -ge 86000 ] || [ -f "$STATE/retry" ]; then
      touch "$STATE/retry"
      # Separate processes: inside an "if", bash would carry on after a failed dump.
      if "$0" once && { [ "$(age last-verify)" -lt 604800 ] || "$0" verify; }; then
        rm -f "$STATE/retry"
        ping ""
      else
        say "BACKUP FAILED, next try in 30 minutes"
        ping /fail
        sleep 1800 & wait $!
        continue
      fi
    fi
    next=$(($(date -u -d "02:30 today" +%s)))
    [ "$next" -gt "$(date +%s)" ] || next=$((next + 86400))
    sleep $((next - $(date +%s))) & wait $!
    touch "$STATE/retry"
  done
}

case ${1:-schedule} in
  once) backup "${2:-agentready}" ;;
  schedule) trap 'exit 0' TERM INT; schedule ;;
  list) open_repository existing; restic snapshots --host agentready --compact ;;
  verify) verify "${2:-latest}" ;;
  restore) restore "${2:-latest}" ;;
  status) [ "$(age last-backup)" -lt 93600 ] || { echo "no backup in the last 26 hours"; exit 1; } ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac

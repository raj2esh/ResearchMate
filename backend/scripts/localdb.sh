#!/usr/bin/env bash
# Private, user-owned Postgres 18 cluster for local tests (no sudo, no Docker, never a hosted DB).
# Usage: scripts/localdb.sh init|start|stop|status|reset|url
set -euo pipefail
PGBIN=${PGBIN:-/usr/lib/postgresql/18/bin}
ROOT=${RM_LOCALDB_DIR:-"$HOME/.local/share/researchmate/pg18"}
PORT=${RM_LOCALDB_PORT:-54329}
DB=researchmate_test
URL="postgresql://$USER@localhost:$PORT/$DB"

case "${1:-}" in
  init)
    [ -d "$ROOT/data" ] && { echo "already initialised: $ROOT"; exit 0; }
    mkdir -p "$ROOT"
    "$PGBIN/initdb" -D "$ROOT/data" -A trust -U "$USER" --no-instructions >/dev/null
    cat >> "$ROOT/data/postgresql.conf" <<CONF
port = $PORT
listen_addresses = 'localhost'
unix_socket_directories = '$ROOT'
shared_buffers = 64MB
max_connections = 30
fsync = off            # test cluster only
synchronous_commit = off
full_page_writes = off
CONF
    echo "initialised $ROOT (port $PORT)";;
  start)
    "$PGBIN/pg_ctl" -D "$ROOT/data" -l "$ROOT/server.log" -w status >/dev/null 2>&1 || \
      "$PGBIN/pg_ctl" -D "$ROOT/data" -l "$ROOT/server.log" -w start >/dev/null
    psql -h localhost -p "$PORT" -d postgres -tAc "select 1 from pg_database where datname='$DB'" | grep -q 1 || \
      createdb -h localhost -p "$PORT" "$DB"
    echo "running: $URL";;
  stop)  "$PGBIN/pg_ctl" -D "$ROOT/data" -w stop;;
  status) "$PGBIN/pg_ctl" -D "$ROOT/data" status;;
  reset)
    dropdb -h localhost -p "$PORT" --if-exists "$DB"; createdb -h localhost -p "$PORT" "$DB"; echo "reset $DB";;
  url) echo "$URL";;
  *) echo "usage: $0 init|start|stop|status|reset|url"; exit 2;;
esac

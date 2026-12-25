#!/usr/bin/env bash
# Локальный PostgreSQL для разработки, без root и без сетевого порта: только unix-сокет.
# scripts/pg_local.sh start|stop|status|psql
set -euo pipefail
PREFIX=${PG_PREFIX:-$HOME/.local/opt/postgresql-16}
BIN=${PG_BIN:-$PREFIX/usr/lib/postgresql/16/bin}
DATA=${PG_DATA:-$HOME/.local/share/auto-import/pg}
SOCK=${PG_SOCK:-$HOME/.local/share/auto-import/sock}
[ -d "$PREFIX/usr/lib/x86_64-linux-gnu" ] && export LD_LIBRARY_PATH="$PREFIX/usr/lib/x86_64-linux-gnu"
case "${1:-}" in
  start)
    if [ ! -f "$DATA/PG_VERSION" ]; then
      mkdir -p "$DATA" "$SOCK"; chmod 700 "$DATA" "$SOCK"
      "$BIN/initdb" -D "$DATA" -U app -E UTF8 --locale=C.UTF-8 --auth=peer --auth-host=reject >/dev/null
      echo "local all app peer map=me" > "$DATA/pg_hba.conf"
      echo "me $(id -un) app" > "$DATA/pg_ident.conf"
      printf "listen_addresses = ''\nunix_socket_directories = '%s'\nunix_socket_permissions = 0700\nshared_buffers = 256MB\nwork_mem = 16MB\nmax_connections = 40\njit = off\n" "$SOCK" >> "$DATA/postgresql.conf"
    fi
    "$BIN/pg_ctl" -D "$DATA" status >/dev/null || "$BIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" -w start >/dev/null
    for db in auto_import auto_import_test; do
      "$BIN/psql" -h "$SOCK" -U app -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 || "$BIN/createdb" -h "$SOCK" -U app "$db"
    done
    echo "DATABASE_URL=postgresql://app@/auto_import?host=$SOCK";;
  stop) "$BIN/pg_ctl" -D "$DATA" -m fast stop;;
  status) "$BIN/pg_ctl" -D "$DATA" status;;
  psql) shift; exec "$BIN/psql" -h "$SOCK" -U app -d auto_import "$@";;
  *) echo "Использование: $0 start|stop|status|psql"; exit 2;;
esac

#!/usr/bin/env bash
# Restore a dump made by backup.sh into a NEW database, so you can check it before switching anything over.
#
#   infra/backup/restore.sh /var/backups/vap/vap-20261202T020000Z.sql.gz vap_restore_test
#
# It never touches the live database: it creates the target database (and refuses if it already exists).
set -euo pipefail

dump="${1:?usage: restore.sh <dump.sql.gz> <new_database_name>}"
target="${2:?usage: restore.sh <dump.sql.gz> <new_database_name>}"
COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"
PG_USER="${POSTGRES_USER:-vap}"
LIVE_DB="${POSTGRES_DB:-vap}"

if [ "$target" = "$LIVE_DB" ]; then
  echo "refusing to restore over the live database ($LIVE_DB)" >&2
  exit 1
fi
[ -f "$dump" ] || { echo "no such file: $dump" >&2; exit 1; }

psql_exec() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" "$@"; }

if psql_exec -d postgres -Atc "select 1 from pg_database where datname = '$target'" | grep -q 1; then
  echo "database $target already exists; pick a new name or drop it yourself" >&2
  exit 1
fi
psql_exec -d postgres -c "create database \"$target\""
gunzip -c "$dump" | psql_exec -d "$target" -v ON_ERROR_STOP=1 -q
echo "restored into database $target. Check it, then see backend/docs/runbooks/backup-restore.md to switch over."

#!/usr/bin/env bash
# Nightly Postgres backup for the voice agent platform.
#
#   infra/backup/backup.sh                 # dump to $BACKUP_DIR, prune old dumps
#
# Run it from cron on the server (see backend/docs/runbooks/backup-restore.md). It talks to the compose "postgres" service,
# so it needs no database password on the command line. If BACKUP_S3_URI is set the dump is also copied there
# with the AWS CLI (works with MinIO / any S3-compatible bucket through BACKUP_S3_ENDPOINT).
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/vap}"
KEEP_DAYS="${KEEP_DAYS:-14}"
PG_USER="${POSTGRES_USER:-vap}"
PG_DB="${POSTGRES_DB:-vap}"

mkdir -p "$BACKUP_DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$BACKUP_DIR/vap-$stamp.sql.gz"
tmp="$file.partial"

docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres \
  pg_dump -U "$PG_USER" -d "$PG_DB" --no-owner --format=plain | gzip -9 > "$tmp"

# A dump that is tiny or not valid gzip means pg_dump failed: do not keep it as a "good" backup.
if ! gzip -t "$tmp" || [ "$(stat -c %s "$tmp")" -lt 1024 ]; then
  rm -f "$tmp"
  echo "backup failed: dump is empty or corrupt" >&2
  exit 1
fi
mv "$tmp" "$file"
echo "wrote $file ($(du -h "$file" | cut -f1))"

if [ -n "${BACKUP_S3_URI:-}" ]; then
  endpoint=()
  [ -n "${BACKUP_S3_ENDPOINT:-}" ] && endpoint=(--endpoint-url "$BACKUP_S3_ENDPOINT")
  aws "${endpoint[@]}" s3 cp "$file" "${BACKUP_S3_URI%/}/$(basename "$file")"
  echo "uploaded to $BACKUP_S3_URI"
fi

find "$BACKUP_DIR" -name 'vap-*.sql.gz' -mtime +"$KEEP_DAYS" -delete

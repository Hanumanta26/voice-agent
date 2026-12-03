# Backups and restore

Everything that matters is in Postgres: orgs, agents, calls, transcripts, campaigns, knowledge bases, usage.
Recordings (when enabled) live in the S3 bucket; use the bucket's own versioning or replication for those.

## What runs

`infra/backup/backup.sh` dumps the database through the compose `postgres` service, checks the dump is a valid
gzip of a sensible size, keeps it for `KEEP_DAYS` (default 14) and optionally copies it to an S3-compatible bucket.

Add it to the server's crontab (nightly at 02:00; run from the repo folder, load the values the script reads):

```cron
0 2 * * * cd /srv/voice-agent-platform && set -a && . ./.env && set +a && BACKUP_DIR=/var/backups/vap BACKUP_S3_URI=s3://vap-backups/db infra/backup/backup.sh >> /var/log/vap-backup.log 2>&1
```

Set `BACKUP_S3_ENDPOINT` for MinIO or another non-AWS store. Keep at least one copy on a different machine than the
database: a backup on the same disk is not a backup.

## Check a backup (do this monthly)

A backup you have never restored is a guess. Restore into a throwaway database and look at it:

```bash
infra/backup/restore.sh /var/backups/vap/vap-<stamp>.sql.gz vap_restore_test
docker compose -f infra/docker-compose.yml exec postgres psql -U vap -d vap_restore_test \
  -c "select count(*) from organizations" -c "select max(created_at) from calls"
docker compose -f infra/docker-compose.yml exec postgres psql -U vap -d postgres -c "drop database vap_restore_test"
```

The script refuses to restore over the live database. The newest `calls.created_at` should be close to the time of
the dump.

## Disaster recovery

1. Stop the API and worker so nothing writes: `docker compose -f infra/docker-compose.yml stop api worker agent`.
2. Restore the newest good dump into a new database with `restore.sh` (above).
3. Point the API at it: set `DATABASE_URL` in `.env` to the new database name, then `docker compose ... up -d api worker agent`.
   Alembic runs on start, so a dump from an older release is brought up to date.
4. Place one test call and open the call page. Then rename or drop the old database when you are sure.

Calls that were in flight at the time of the dump are lost; campaign contacts that were `CALLING` are put back in the
queue by the dialler (a call that never reports back is marked failed after about 25 minutes).

## Secrets

Tool headers and database URLs are encrypted with a key derived from `JWT_SECRET`. **Back up `.env` separately and
securely.** If `JWT_SECRET` is lost or changed, stored tool secrets cannot be decrypted and customers have to enter
them again (logins also stop working, because all tokens are signed with it).

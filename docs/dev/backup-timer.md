# Off-host backup timer

The compose `backup` sidecar is a **same-host** dump loop (non-DR). For a
deployment whose archive must leave the machine, schedule `scripts/backup.sh`
on the host with a systemd timer so the archive is uploaded off-host after
the dump.

`scripts/backup.sh` archives the Postgres dump, the uploads volume,
`installer.json` (when present), the resolved `.env` (mode `0600`) and a
manifest into a dated `career-assistant-YYYYMMDD-HHMMSS.tar.gz` archive,
records one `backup_runs` ledger row and optionally uploads the encrypted
archive to `BACKUP_REMOTE`.

## Prerequisites

- Docker and the compose plugin on the host, with the product checkout at
  the path the unit uses below (adjust it if your install differs).
- `CAREER_DB_OWNER_PASSWORD` (or `POSTGRES_PASSWORD`) in the resolved env
  file — `scripts/backup.sh` refuses to dump without it.
- `age` on the host and `BACKUP_AGE_RECIPIENT` set in the env file. The
  script refuses an unencrypted upload when `BACKUP_REMOTE` is set, because
  the archive contains `.env`; keep the age private key off the host.
- The uploader CLI for your destination: `awscli` (or `rclone`) for
  `s3://…`, `azcopy` for an Azure Blob URL, or `rclone` for any
  `remote:path` target.

An older install may keep its live env at `docker/.env` until the next
`--upgrade`; point the unit at `.env` after that migration. Run
`bash scripts/backup.sh --check` first: it is a read-only probe that checks
Docker, compose, DB credentials and the encryption posture before an
upgrade or a new timer.

```ini
# /etc/systemd/system/career-backup.service
[Unit]
Description=Career Assistant off-host backup
[Service]
Type=oneshot
WorkingDirectory=/srv/career-assistant
EnvironmentFile=/srv/career-assistant/.env
ExecStart=/srv/career-assistant/scripts/backup.sh
```

```ini
# /etc/systemd/system/career-backup.timer
[Unit]
Description=Daily Career Assistant backup
[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true
[Install]
WantedBy=timers.target
```

Install the uploader CLI (whichever `BACKUP_REMOTE` uses) on the host, set
`BACKUP_REMOTE` and `BACKUP_AGE_RECIPIENT`, then enable the timer:

```bash
systemctl daemon-reload
systemctl enable --now career-backup.timer
systemctl start career-backup.service
systemctl list-timers career-backup.timer
journalctl -u career-backup.service -n 50 --no-pager
```

## What the run records

- **Archive:** `career-assistant-YYYYMMDD-HHMMSS.tar.gz` (mode `0600`),
  containing `database.dump`, `uploads.tar.gz`, `env` and `manifest.json`,
  plus `installer.json` when present. It is written to an explicit
  output-dir argument, else `BACKUP_DIR`, else `backups/` when that
  directory exists, else
  `${XDG_DATA_HOME:-$HOME/.local/share}/neuronection/career/backups`.
- **Encryption:** with `BACKUP_AGE_RECIPIENT` set, the archive is written as
  `…tar.gz.age` before upload; the ledger records the encrypted `.age`
  file's size (`bytes`) but the pre-encryption archive's SHA-256
  (`checksum`, computed before encryption).
- **Ledger:** one `backup_runs` row per run — `started_at`, `finished_at`,
  `status`, `bytes`, `checksum`, destination (redacted) and `error_class`
  (`age-missing`, `unencrypted-secret`, `azcopy-missing`, `bad-remote`, …).
  A failed upload marks the run failed.
- **Retention:** optional `BACKUP_KEEP=N` prunes older local archives after
  the archive is written; remote copies and the newest N are never pruned.
  Remote retention is manual.
- **Local-only:** with `BACKUP_REMOTE` empty the archive stays on the host —
  label the install non-DR and copy archives off-machine yourself.

## Verify and alert

Query the ledger and confirm a recent successful row:

```bash
cd /srv/career-assistant
docker compose -f docker/docker-compose.prod.yml exec db \
  env PGPASSWORD="$CAREER_DB_OWNER_PASSWORD" \
  psql -U "${POSTGRES_USER:-neuronection_career_owner}" \
  -d "${POSTGRES_DB:-neuronection_career}" \
  -c "SELECT started_at, status, bytes, destination, error_class
      FROM backup_runs ORDER BY started_at DESC LIMIT 5;"
```

Alert when the newest `backup_runs` row is older than 2× the timer interval
or its status is not `ok`. A failed unit shows the reason in
`journalctl -u career-backup.service`; fix the cause and start the unit
again. Prove the archive restores with the [Restore drill](restore-drill.md)
whenever the deployment or credentials change.

## Related

- [Restore drill](restore-drill.md) — throwaway restore procedure and pass criteria
- [Deployment](deployment.md) — compose stacks, upgrades and backups
- [Backup, restore and migration](../user/backup-and-migration.md) — user-facing commands

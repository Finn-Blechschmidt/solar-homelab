# Runbook: restore a backup

Backups are in `/srv/data/backups/<date>` on `minipc`, inside the encrypted data. An encrypted copy is on
`gpu-server` ([role](../../ansible/roles/postgres_backup/README.md)). `pg-restore-test` checks the newest one
without touching anything; run it first.

| Content | File |
|---|---|
| One database | `<name>.dump` (custom format of `pg_dump`) |
| Roles and passwords | `globals.sql.gz` |
| Directories, e.g. the document archive | `files/<absolute path>` |

## One database, after a mistake

Stop the application first, then restore into a new database and look at it before switching:

```bash
cd /srv/data/backups/<date>
docker exec postgres createdb -U postgres --owner jobs jobs_restored
docker exec -i postgres pg_restore --exit-on-error -U postgres -d jobs_restored < jobs.dump
docker exec -it postgres psql -U postgres -d jobs_restored
```

If it is what you need, swap the names:

```bash
docker exec postgres psql -U postgres \
  -c 'ALTER DATABASE jobs RENAME TO jobs_broken' \
  -c 'ALTER DATABASE jobs_restored RENAME TO jobs'
```

## The whole mini PC, after a disk failure

You need from the password manager: the password of the copies, `compose/minipc/.env` and `local.yml`.

1. Install the host ([futro-setup](futro-setup.md)), set up new encrypted data and fetch the newest copy:

   ```bash
   export RESTIC_REPOSITORY=sftp:backup@gpu-server:/srv/backups/minipc     # or /mnt/disk/homelab
   export RESTIC_PASSWORD_FILE=/srv/data/secrets/backup-password
   sudo -E restic snapshots
   sudo -E restic restore latest --target /srv/data/restore
   cd /srv/data/restore/srv/data/backups/<date>
   ```

2. Copy `.env` back and start only `postgres`. `LOGIN_ENCRYPTION_KEY` must be the old one. Its first start
   creates the roles and empty databases.
3. Databases that were added later need `create-app-database <name>` first. Then restore every dump:

   ```bash
   docker exec -i postgres pg_restore --clean --if-exists --exit-on-error -U postgres -d <name> < <name>.dump
   ```

4. Copy the directories: `rsync --archive files/srv/data/documents/ /srv/data/documents/`.
5. Start the other services. For the document archive run
   `docker compose exec documents python3 manage.py document_sanity_checker`.
6. Run `homelab-data unlock` once more, which ends the restored web sessions. Delete `/srv/data/restore`.
7. Run `pg-backup` once.

Tested on 2026-12-28 with Paperless-ngx 3.6.3: documents, accounts, tokens and permissions came back. The
encrypted copy was read back with matching checksums. Not tested yet: passkeys after a complete restore. They
are part of the database `login` and belong to the address, so keep the name of the machine and of the tailnet.

The database and the files of the document archive belong together: always restore both from the same
backup.

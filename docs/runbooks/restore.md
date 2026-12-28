# Runbook: restore a backup

Backups are in `/var/backups/postgres/<date>` on `minipc`, a copy is on `gpu-server`
([role](../../ansible/roles/postgres_backup/README.md)). `pg-restore-test` checks the newest one
without touching anything; run it first.

| Content | File |
|---|---|
| One database | `<name>.dump` (custom format of `pg_dump`) |
| Roles and passwords | `globals.sql.gz` |
| Directories, e.g. the document archive | `files/<absolute path>` |

## One database, after a mistake

Stop the application first, then restore into a new database and look at it before switching:

```bash
cd /var/backups/postgres/<date>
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

1. Install the host with the playbook and copy the newest backup back from the GPU server.
2. Fill `compose/minipc/.env` from the password manager and start only `postgres`. Its first start
   creates the roles and empty databases.
3. Databases that were added later need `create-app-database <name>` first. Then restore every dump:

   ```bash
   docker exec -i postgres pg_restore --clean --if-exists --exit-on-error -U postgres -d <name> < <name>.dump
   ```

4. Copy the directories: `rsync --archive files/srv/documents/ /srv/documents/`.
5. Start the other services. For the document archive run
   `docker compose exec documents python3 manage.py document_sanity_checker`.
6. Run `pg-backup` once.

Tested on 2026-12-28 with Paperless-ngx 3.6.3: documents, accounts, tokens and permissions came back.

The database and the files of the document archive belong together: always restore both from the same
backup.

# Runbook: restore a backup

| What happened | Where the data comes from | Section |
|---|---|---|
| A mistake in one application, a deleted document | Local backup on `minipc`, up to 14 days old | [One database or file](#one-database-or-file-after-a-mistake) |
| The disk of `minipc` is broken | NAS | [The whole mini PC](#the-whole-mini-pc) |
| The place with `minipc` is lost | NAS, on new hardware | [The whole mini PC](#the-whole-mini-pc), read [The first place is lost](#the-first-place-is-lost) first |
| The place with the NAS is lost, or the NAS was stolen | Nothing to restore, `minipc` still runs | [The NAS is lost](#the-nas-is-lost) |
| Somebody had control over `minipc` | NAS, a copy from **before** the attack | [After an attack](#after-an-attack) |

A backup is one directory per day, `/srv/data/backups/<date>`. The copy on the NAS has the same contents, encrypted.

| Content | File |
|---|---|
| One database | `<name>.dump` (custom format of `pg_dump`) |
| Roles and their passwords | `globals.sql.gz` |
| Directories: stacks with `.env`, `config/` and `caddy/sites/`, documents | `files/<absolute path>` |
| Header of the encrypted partition | `luks-header.img` |
| Rows and checksum of every table at the time of the backup | `ROWS` |

`sudo homelab-backup restore-test` checks the newest copy without touching anything.

## One database or file, after a mistake

Stop the application first, then restore into a new database and look at it before switching:

```bash
sudo -i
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

The database and the files of the document archive belong together: always restore both from the same backup. A single
document is easier: copy it from `files/srv/data/documents/media/` and upload it again.

Something older than 14 days comes from the NAS, which is on from 09:00 to 11:30:

```bash
homelab-copies() {   # as root on minipc
  RESTIC_REST_USERNAME=minipc RESTIC_REST_PASSWORD="$(cat /srv/data/secrets/backup-login)" \
    restic -r rest:http://nas:8000/minipc/ --password-file /srv/data/secrets/backup-password "$@"
}
homelab-copies snapshots --compact
homelab-copies restore <ID> --target /srv/data/restore --include /jobs.dump     # without --include: everything
```

## The whole mini PC

You need the [recovery sheet](#recovery-sheet), a computer with this repository and access to the tailnet, and the NAS
switched on. **Switch off its scheduled shutdown** until you have finished.

1. Install the host up to and including the encrypted data ([futro-setup](futro-setup.md), then "Encrypted data" in
   [lock-and-unlock](lock-and-unlock.md)). In the Tailscale console, remove the old `minipc` **before** the new one joins, so
   that it gets the same name. Passkeys belong to the address: with another name nobody can sign in.
2. Set the three `postgres_backup_copy_*` values in `local.yml` from the recovery sheet. Run the playbook. It installs
   Docker and the backup, and does not start the stack because `.env` is missing. Stop the daily run until the end:

   ```bash
   sudo systemctl stop homelab-backup.timer
   ```

3. Fetch the newest copy:

   ```bash
   sudo -i
   export RESTIC_REPOSITORY=rest:http://nas:8000/minipc/          # or /mnt/disk/homelab
   export RESTIC_PASSWORD_FILE=/srv/data/secrets/backup-password
   export RESTIC_REST_USERNAME=minipc
   RESTIC_REST_PASSWORD="$(cat /srv/data/secrets/backup-login)"; export RESTIC_REST_PASSWORD
   restic snapshots --compact
   restic restore latest --target /srv/data/restore
   cd /srv/data/restore
   sha256sum --check SHA256SUMS
   ```

   If restic says that the repository is locked, or if the NAS is full, add `--no-lock` to the commands. It reads without
   writing anything to the NAS.
4. Put the files back. This includes `.env`, `config/` and `caddy/sites/` of the stack, and the stacks of own
   applications:

   ```bash
   rsync --archive files/srv/data/stacks/ /srv/data/stacks/
   rsync --archive files/srv/data/documents/ /srv/data/documents/
   ls -A /srv/data/stacks/minipc /srv/data/stacks/minipc/config /srv/data/stacks/minipc/caddy/sites
   ```

   If `postgres_backup_file_dirs` lists more directories, `find files -maxdepth 4 -type d` shows them. Copy them as well.
5. Start only the database. Its first start creates the roles and empty databases with the passwords from `.env`:

   ```bash
   docker compose --project-directory /srv/data/stacks/minipc up --detach --wait postgres
   ls *.dump
   docker exec postgres psql -U postgres -l
   ```

   Databases that were added later are missing in the second list. Create each one, any password will do for now:
   `echo temporary | docker exec -i postgres create-app-database <name>`.
6. Bring back the old passwords of the roles, then the contents:

   ```bash
   gunzip --stdout globals.sql.gz | grep '^ALTER ROLE' | docker exec -i postgres psql -q -v ON_ERROR_STOP=1 -U postgres
   for dump in *.dump; do
     docker exec -i postgres pg_restore --clean --if-exists --exit-on-error -U postgres -d "${dump%.dump}" < "$dump" || break
   done
   ```

7. Load the images of own applications ([how](../../compose/minipc/README.md#images-of-own-applications)), they are not in the
   backup. Run the playbook again. It starts the whole stack. Then start the stacks of own applications with
   `docker compose up --detach` in their directories.
8. Restart the host once. Every opening of the data ends old web sessions, also the restored ones, and you see that
   everything starts again.
9. Check: sign in with a passkey, open documents, and
   `docker compose exec documents python3 manage.py document_sanity_checker` in the directory of the stack.
10. Delete `/srv/data/restore`, start the timer again and make the first new backup. It continues the old copies:

    ```bash
    rm -r /srv/data/restore
    systemctl start homelab-backup.timer
    systemctl start homelab-backup.service; homelab-backup status
    ```

11. Switch the scheduled shutdown of the NAS on again.

**Not in the backup:** the contents of confidential jobs (on purpose), Docker volumes other than the databases, images of
own applications, the records of `homelab-guard` (which browsers are known), and the GPU server.

## The first place is lost

- **Protect the NAS first.** It now holds the only copy. Switch the scheduled shutdown off, and copy the folder `copies` to
  another disk before you do anything else. The copy stays encrypted.
- Remove `minipc` and all devices that were lost with it in the Tailscale console.
- You do not need the same hardware. Any amd64 computer with Debian 13 and enough memory will do; without a TPM see
  `encrypted_data_unlock` in the role [`encrypted_data`](../../ansible/roles/encrypted_data/README.md).
- The access data in the password manager and on paper must be somewhere else than `minipc`. That is what the recovery
  sheet is for.
- To get at documents quickly, no server is necessary. On any computer with [restic](https://restic.net) and access to the
  tailnet as an administrator, set the variables from step 3 (with the passwords from the recovery sheet:
  `RESTIC_PASSWORD` instead of `RESTIC_PASSWORD_FILE`) and run `restic restore latest --target copy --include /files`. The
  documents are in `files/srv/data/documents/media/documents/originals`.

## The NAS is lost

`minipc` still has everything, but **the second place is missing**, and the server page reports it after three days.

1. If it was stolen: remove `nas` in the Tailscale console. Nobody can read the copies without
   `postgres_backup_copy_password`. Do not reuse the passwords of the NAS.
2. As long as there is no replacement, make a copy on an attached disk and take it to another place
   ([role](../../ansible/roles/postgres_backup/README.md#attached-disk)).
3. Set up the new NAS ([nas-setup](nas-setup.md)) with a new "NAS login". Then once:
   `sudo homelab-backup init && sudo systemctl start homelab-backup`.

If only one disk is broken, the NAS keeps working. Replace the disk (*Storage Manager > Repair*) and look at the other one,
because it is usually just as old.

## After an attack

1. **Do not connect the attacked `minipc` to the network again.** It cannot delete the copies, but it can add worthless
   ones. Pull the plug.
2. Find out when the attack began, and choose a copy from before that day: `restic snapshots --compact`.
3. Follow "The whole mini PC" with that ID instead of `latest`. Compare newer documents one by one.
4. All secrets on the server are known to the attacker: replace every password in `.env`, `local.yml`, the "NAS login" and
   the tokens. For a new password of the copies, start a second repository: the old copies stay readable with the old one.

## A damaged header of the encrypted partition

The disk works, but the data cannot be opened although the password is right ("not a valid LUKS device"). Fetch
`luks-header.img` from the newest copy onto **another** computer, then to the host:

```bash
sudo cryptsetup open --test-passphrase --header luks-header.img /dev/disk/by-partlabel/homelab-data   # must accept it
sudo cryptsetup luksHeaderRestore /dev/disk/by-partlabel/homelab-data --header-backup-file luks-header.img
```

## Recovery sheet

Print this page, fill it in **by hand** and put one copy into a sealed envelope at a third place, neither with `minipc` nor
with the NAS. Do not photograph it, do not store the filled-in page on a computer.

| | Value | Also in the password manager |
|---|---|---|
| Password of the copies (`postgres_backup_copy_password`) | ______________________________ | yes |
| NAS login, user `minipc` (`postgres_backup_copy_login`) | ______________________________ | yes |
| Data password of `minipc` (`homelab-data`) | ______________________________ | yes |
| Account for Tailscale and its recovery code | ______________________________ | yes |
| Disablement secrets of Tailnet Lock | ______________________________ | yes |
| Administrator of the NAS and its recovery code | ______________________________ | yes |
| Main password and emergency kit of the password manager | ______________________________ | – |
| Address of this repository, place of the source of own applications | ______________________________ | – |
| Where the NAS stands, who has a key | ______________________________ | – |
| Filled in on, checked on | ______________________________ | – |

In an emergency:

1. Keep calm, the NAS deletes nothing by itself. Switch its scheduled shutdown off.
2. Is there anybody who can do this with you? Four eyes make fewer mistakes.
3. Follow this page from the top. Without the first line of the table, nothing can be restored.

**Once a year:** open the envelope, compare the values with the password manager, restore one document on an own computer
with them, seal it again.

## What was tested

| | Result |
|---|---|
| Complete restore into an empty PostgreSQL 17 from an append-only copy, with `.env`, `config/`, `caddy/sites/`, documents, old role passwords, and the next backup afterwards | Works, checked by `scripts/tests/test_backup.sh` in every pull request: all rows and files are the same |
| Copy with damaged, missing or forged data | Noticed by the restore test |
| Paperless-ngx 3.6.3 | Documents, accounts, tokens and permissions came back (2026-12-28, with the previous scripts) |
| All steps of "The whole mini PC" in a new, empty VM, with the login, the job system and an own application | Works (2026-12-29), about five minutes with little data. The next backup continued the old copies |
| Passkeys after a complete restore | Work with a passkey in software and the same address (2026-12-29). **Not tested yet** with a phone |
| Restoring from the real NAS onto the real mini PC | **Not tested yet.** Do it once before important documents are stored |

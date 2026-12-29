# postgres_backup

Saves the databases of the PostgreSQL container, directories and the header of the encrypted partition, and copies
them, encrypted, to a NAS at a second place. Background:
[ADR 0016](../../../docs/adr/0016-backup-to-a-nas-at-a-second-place.md), NAS:
[nas-setup](../../../docs/runbooks/nas-setup.md), restore: [runbook](../../../docs/runbooks/restore.md).

One command, one timer (`homelab-backup.timer`, daily at 09:00):

| Command | What it does |
|---|---|
| `homelab-backup` | The daily run: `local`, wait for the NAS, `copy`, once a month `restore-test` |
| `homelab-backup local` | One dump per database, global objects, a snapshot of `postgres_backup_file_dirs` |
| `homelab-backup copy` | Copies the newest local backup to the NAS and checks the copy |
| `homelab-backup restore-test` | Reads the newest copy back from the NAS, loads all databases into a throw-away container, compares all rows, some files, and reads a twelfth of the stored data |
| `homelab-backup status` | Shows `/var/lib/homelab-backup/status.json`, which the server page reads |

- A backup appears under its final name only when it is complete. An interrupted or failed one leaves nothing behind.
- Unchanged files are hard links to the previous backup, so 14 snapshots need little more space than one.
- Nothing starts if less than `postgres_backup_min_free_mb` would be left on the disk.
- With `postgres_backup_mount_point` nothing runs while the encrypted data is locked.
- **A NAS that is off or switches itself off is not an error.** The next run continues; restic keeps what it has
  uploaded, except for the last ten minutes. Everything else that goes wrong makes `homelab-backup.service` fail
  and is named in `last_error`.
- The copy never deletes anything. `homelab-backup init` is only for a NAS that was replaced: if all copies have
  disappeared, the daily run reports it instead of starting over.
- `postgres_backup_excluded_tables` are saved without their contents. A table that refers to such a table cannot be
  restored; the restore test would show it.

**An application that keeps files needs its directory in `postgres_backup_file_dirs`.** Docker volumes are not saved,
only the databases in PostgreSQL.

## Attached disk

An additional copy by hand. Here, copies older than `postgres_backup_disk_keep_days` are deleted.

```bash
sudo restic -r /mnt/disk/homelab --password-file /srv/data/secrets/backup-password init   # once
sudo homelab-backup copy /mnt/disk/homelab
```

## Test

`scripts/tests/test_backup.sh` runs all of this against a real PostgreSQL and a real rest-server with the options of
[`compose/nas`](../../../compose/nas/README.md), including attempts to delete the copies and a restore into an empty
system.

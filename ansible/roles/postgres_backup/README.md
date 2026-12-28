# postgres_backup

Backs up the databases of the PostgreSQL container and, if configured, directories such as the
document archive. Background: [ADR 0007](../../../docs/adr/0007-backups.md), restore steps:
[runbook](../../../docs/runbooks/restore.md).

| Command | Timer | What it does |
|---|---|---|
| `pg-backup` | nightly 02:30 | One dump per database, global objects, a snapshot of `postgres_backup_file_dirs` |
| `pg-backup-sync` | hourly, if a target is set | Copies the newest backup, encrypted, as soon as the target is on |
| `pg-restore-test` | monthly | Restores the newest backup into a throw-away container |

- Unchanged files are hard links to the previous backup, so 14 snapshots need little more space than one.
- A backup appears under its final name only when it is complete.
- The copy is a [restic](https://restic.net) repository. The target never gets the password, so whoever takes
  it cannot read anything. Unchanged data is stored once.
- The copy never deletes because something is missing here. On the target, backups are removed after
  `postgres_backup_copy_keep_days`, counted from the newest copy.
- Once a month a tenth of the copy is read back and checked.
- A failing backup or restore test raises an alert. A target that is off is normal; the alert comes
  after `postgres_backup_copy_alert_days`, at most once a day.
- With `postgres_backup_mount_point` nothing runs while the encrypted data is locked.

The copy runs as root and needs an SSH key that the target accepts for `sftp`. Until the GPU server is set up,
`postgres_backup_copy_repository` stays empty and there is **only one copy, on the same disk**.

The target can still delete the copies. An attached disk that is normally unplugged covers this:

```bash
sudo restic -r /mnt/disk/homelab --password-file /srv/data/secrets/backup-password init   # once
sudo pg-backup-sync /mnt/disk/homelab
```

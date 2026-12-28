# postgres_backup

Backs up the databases of the PostgreSQL container and, if configured, directories such as the
document archive. Background: [ADR 0007](../../../docs/adr/0007-backups.md), restore steps:
[runbook](../../../docs/runbooks/restore.md).

| Command | Timer | What it does |
|---|---|---|
| `pg-backup` | nightly 02:30 | One dump per database, global objects, a snapshot of `postgres_backup_file_dirs` |
| `pg-backup-sync` | hourly, if a target is set | Copies new backups to the second machine as soon as it is on |
| `pg-restore-test` | monthly | Restores the newest backup into a throw-away container |

- Unchanged files are hard links to the previous backup, so 14 snapshots need little more space than one.
- A backup appears under its final name only when it is complete.
- The copy never deletes because something is missing here. On the target, backups are removed after
  `postgres_backup_sync_keep_days`.
- A failing backup or restore test raises an alert. A target that is off is normal; the alert comes
  after `postgres_backup_sync_alert_days`, at most once a day.

The copy runs as root and needs an SSH key that the target accepts. Until the GPU server is set up,
`postgres_backup_sync_target` stays empty and there is **only one copy, on the same disk**.

# 0007: Backups

- **Status:** superseded by [0016](0016-backup-to-a-nas-at-a-second-place.md)
- **Date:** 2026-11-21

## Context and problem statement

Application data (PostgreSQL) lives on a single budget SATA SSD in the mini PC. The GPU
server is off at night. Data must survive disk failure, mistakes and ideally a site incident.

## Considered options

1. **Nightly local dump, morning copy to the GPU server, plus an external disk**
2. Cloud backup (free tiers are small; privacy and encryption concerns)
3. RAID/replication on the mini PC (only one disk slot)

## Decision

Chosen option: **1** (3-2-1 spirit within the constraints).

| Step | When | What |
|---|---|---|
| Dump | Nightly on `minipc` (systemd timer) | `pg_dump` per database to local storage, compressed, with rotation |
| Copy | After the GPU server wakes in the morning | Pushed/pulled to the GPU server over SSH (Tailscale) |
| Offline copy | Periodically (manual or when the disk is attached) | External disk |
| Restore test | Quarterly | Restore into a scratch database and verify |

Backups are encrypted at rest only where they leave the mini PC's trust zone (external
disk); keys stay in the password manager ([ADR 0006](0006-secrets-management.md)).
Failed or missing backups raise an alert ([ADR 0008](0008-monitoring-and-alerting.md)).

## Consequences

- Good: no external service, no cost, restores are routine.
- Bad: the GPU server and mini PC share a site; fire or theft takes both. The external disk
  only helps if stored apart. A "stay awake" gap or a failed wake delays the copy by a day.
- Follow-up: choose the external disk (open question).

## Update 2026-12-28

| Step | Change |
|---|---|
| Dump | Also saves configured directories, such as the document archive. Unchanged files are hard links to the previous backup. |
| Copy | An hourly timer starts it as soon as the GPU server is on. It never deletes because something is missing on the mini PC; the target keeps 90 days. |
| Restore test | Automatic and monthly instead of quarterly: the newest backup is loaded into a throw-away container. |

The copy on the GPU server is encrypted as well, see [ADR 0013](0013-encryption-at-rest.md).

Until the GPU server is set up, there is only one copy, on the same disk as the data. The external
disk is therefore needed before important documents are stored.

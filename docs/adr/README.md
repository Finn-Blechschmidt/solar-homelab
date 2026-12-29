# Architecture decision records

Each significant decision is recorded as a short ADR based on
[MADR](https://adr.github.io/madr/). Copy [`0000-template.md`](0000-template.md)
to the next free number to add one. Accepted ADRs are not edited later; a new ADR
supersedes them instead.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | accepted |
| [0002](0002-two-server-architecture.md) | Two-server architecture | accepted |
| [0003](0003-network-guest-lan-and-tailscale.md) | Network: guest LAN plus Tailscale | accepted (to verify on site) |
| [0004](0004-debian-and-ansible.md) | Debian stable and Ansible | accepted |
| [0005](0005-job-processing.md) | Job processing: pull model on PostgreSQL | accepted, Telegram replaced by 0014 |
| [0006](0006-secrets-management.md) | Secrets management | accepted |
| [0007](0007-backups.md) | Backups | superseded by 0016 |
| [0008](0008-monitoring-and-alerting.md) | Monitoring and alerting | superseded by 0017 |
| [0009](0009-pv-data-access.md) | PV data access from the guest LAN | proposed |
| [0010](0010-shared-postgresql-instance.md) | One PostgreSQL instance, separate databases | accepted |
| [0011](0011-tailnet-access-rules.md) | Access rules for the tailnet | accepted (to verify on site) |
| [0012](0012-login-read-confirmation-and-lock.md) | Login, confirmed reading and an emergency lock | accepted, in part replaced by 0014 and 0018 |
| [0013](0013-encryption-at-rest.md) | Encryption of data and backups | accepted, in part replaced by 0015 and 0016 |
| [0014](0014-telegram-only-sends.md) | Telegram only sends | accepted (to verify on the mini PC) |
| [0015](0015-data-opens-itself.md) | The data opens itself after a start | accepted (to verify on the mini PC) |
| [0016](0016-backup-to-a-nas-at-a-second-place.md) | Backup to a NAS at a second place | accepted (to verify with the real NAS) |
| [0017](0017-monitoring.md) | Monitoring without an outside service | accepted (to verify on the mini PC) |
| [0018](0018-separate-applications.md) | Separate networks, addresses and tokens for every application | accepted (to verify on the mini PC) |

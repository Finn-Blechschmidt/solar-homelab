# 0016: Backup to a NAS at a second place

- **Status:** accepted (tested in containers, to be verified with the real NAS)
- **Date:** 2026-12-29
- **Supersedes:** [0007](0007-backups.md)

## Context and problem statement

[ADR 0007](0007-backups.md) planned a second copy on the GPU server and a third one on an external disk. Neither
works for this site:

- The GPU server stands at the same place. Fire or water takes both. The copy also never worked as documented,
  because no role created the account on the other side.
- Nobody is on site who could attach a disk.
- The mini PC deleted old copies itself. Whoever takes it over could have deleted all of them.
- The files that are needed to start again (`.env`, `config/`, `caddy/sites/`) were in no backup.

A Synology NAS with two mirrored disks is available. Its model is not known yet.

## Decision drivers

- Works without anybody on site, and survives the loss of the first place
- A hacked server must not be able to delete or change old copies
- Whoever takes the NAS must not be able to read anything
- The NAS runs only as long as necessary; no cost, no cloud

## Considered options

1. **restic to an append-only [rest-server](https://github.com/restic/rest-server) on the NAS**
2. restic over SFTP to the NAS
3. The NAS fetches the backups (Synology Active Backup or rsync over SSH)
4. Synology Hyper Backup or a cloud service

## Decision

Chosen option: **1**. The NAS stands at a second place, is part of the tailnet and is on for one window a day.

| Topic | Rule |
|---|---|
| Time | The NAS switches itself on at 09:00 and off at 11:30. The mini PC starts its run at 09:00 |
| Order | Local backup, wait up to 60 minutes for the NAS, copy, check, status file |
| Content | Databases, documents, stacks with `.env`, `config/` and `caddy/sites/`, header of the encrypted partition. Not the contents of confidential jobs |
| Encryption | restic on the mini PC. The NAS never gets the password |
| Deleting | The server only adds. The NAS refuses everything else, tested with the credentials of the server |
| Access | Port 8000 from the mini PC only, inside Tailscale, with an own password. The NAS reaches nothing |
| NAS off | Not an error. The local backup counts, the status page reports a copy that is older than three days |
| Proof | Every month the newest copy is read back **from the NAS**, all databases are loaded and all rows compared, and a twelfth of the stored data is read |
| Old copies | Kept. Once a year an administrator deletes the oldest ones from an own computer |
| Attached disk | Still possible by hand, not part of the plan |

## Consequences

- Good: the data exists at two places, and nobody has to do anything in everyday life.
- Good: ransomware or a hacker on the mini PC cannot touch what is already on the NAS.
- Bad: up to a day of data is lost if the first place is lost.
- Bad: whoever controls the mini PC can still **read** all old copies, because it knows their password, and can
  add worthless ones or fill the NAS up to its limit. Copies with wrong contents are noticed by the restore test
  only if the attacker does not control that as well.
- Bad: the yearly tidy-up is the one moment in which something can be deleted. Forged copies can make old ones look
  superfluous. The [runbook](../runbooks/nas-setup.md#once-a-year-tidy-up) therefore allows only a rule by age.
- Bad: most Synology models forget their switch-on time after a power cut, says Synology. If the power fails while
  the NAS is off, somebody has to press its button. The status page shows it after three days.
- Bad: without a NAS model it is open whether it still gets security updates and offers snapshots
  ([open questions](../open-questions.md)).
- Bad: without the two passwords all copies are worthless. They have to exist on paper as well
  ([recovery sheet](../runbooks/restore.md#recovery-sheet)).

## Pros and cons of the other options

### 2. SFTP

- Good: nothing to install on the NAS. Bad: the account of the server could delete everything.

### 3. The NAS fetches

- Good: the server knows no password of the NAS. Bad: the NAS would need root access to the mini PC, and whoever
  takes the NAS would have readable data or a key to the server.

### 4. Hyper Backup or cloud

- Bad: Hyper Backup saves the NAS, not a Linux server. A cloud costs money and needs another contract.

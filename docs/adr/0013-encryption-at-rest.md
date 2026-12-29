# 0013: Encryption of data and backups

- **Status:** accepted; superseded in part by [0015](0015-data-opens-itself.md) (unlocking) and
  [0016](0016-backup-to-a-nas-at-a-second-place.md) (backup copies)
- **Date:** 2026-12-28

## Context and problem statement

The mini PC runs unattended. Whoever takes it, its disk or the GPU server must not be able to read documents,
databases or backups. The host has to start by itself after a power outage, when nobody can type a password at
the machine.

## Considered options

1. **Encrypted data partition, unlocked over SSH after every start**
2. Encryption of the whole system, unlocked over SSH in the initramfs
3. Encryption with the key in the TPM, unlocked automatically
4. Encryption inside the applications

## Decision

Chosen option: **1**, LUKS2 on a separate partition, mounted at `/srv/data`.

| Topic | Rule |
|---|---|
| Content | Everything of Docker and containerd, documents, backups, compose files with their `.env` |
| Outside | System, Tailscale, SSH, `homelab-guard`: what is needed to report and to unlock |
| Password | Typed on every unlock, never stored on a server. Password manager plus a sealed copy on paper |
| Unlock | Ends all web sessions first, then switches the web access on |
| Swap | None. Unencrypted swap could contain contents of the memory, so the role refuses to continue |
| Backup copy | [restic](https://restic.net) encrypts before anything leaves the mini PC. The target never has the key |

This changes [ADR 0007](0007-backups.md): the copy on the GPU server is encrypted as well, not only the
external disk.

## Consequences

- Good: a stolen or switched-off server gives nothing away. The lock button of
  [ADR 0012](0012-login-read-confirmation-and-lock.md) reaches the same state without switching off.
- Bad: **after every power outage and restart, all applications stand still** until an administrator has
  typed the password. The guard sends a message and repeats it once a day.
- Bad: while the server is running and unlocked, the data is readable for the system. This is the price for
  search, text recognition and automatic jobs. Documents that never need them can be encrypted on the own
  device before the upload.
- Bad: whoever loses the password loses the data. Two copies in different places are mandatory.
- Bad: the GPU server can delete the copies, although it cannot read them. An external disk that is normally
  unplugged covers this case.

## Pros and cons of the other options

### 2. Whole system

- Good: also protects the system files. Bad: before the system has started there is no Tailscale, and the
  guest network allows no access from outside, so nobody could type the password remotely.

### 3. TPM

- Good: no password. Bad: whoever takes the whole machine gets a machine that unlocks itself.

### 4. Inside the applications

- Bad: Paperless-ngx has no encryption of its own, and the databases would stay readable.

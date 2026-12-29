# encrypted_data

One encrypted partition for everything worth protecting: Docker and containerd, documents, backups, compose
files and their secrets. Background: [ADR 0013](../../../docs/adr/0013-encryption-at-rest.md),
[ADR 0015](../../../docs/adr/0015-data-opens-itself.md), use:
[runbook](../../../docs/runbooks/lock-and-unlock.md).

| Command | Effect |
|---|---|
| `homelab-data init` | Sets up the empty partition, once. Refuses if it finds anything on it |
| `homelab-data enroll` | Sets up, changes or removes the automatic key after a change of `encrypted_data_unlock`. Needs the password |
| `homelab-data unlock` | Asks for the password, ends an emergency lock and starts everything |
| `homelab-data lock` | Emergency lock. Stays locked after a restart, until somebody unlocks with the password |
| `homelab-data status` | |

## How it opens after a start

| `encrypted_data_unlock` | Opens itself | A removed or discarded disk | The whole machine is stolen |
|---|---|---|---|
| `tpm` | yes, with the security chip | closed | open |
| `keyfile`, for machines without a TPM | yes, with a file on the system disk | **open** | **open** |
| `password` | no, somebody types it | closed | closed |

- `keyfile` is no protection against anybody who holds the disk. What remains is the emergency lock over the network and
  that destroying the key slots makes the data unreadable at once.
- The password is an own key slot in every mode. It is never stored on the host and never known to Ansible.
- There is no silent fallback. If the automatic key does not work, the data stays closed and the web access off.
- Is there a TPM? `systemd-cryptenroll --tpm2-device=list`

## Units

| Unit | Task |
|---|---|
| `homelab-data.service` | At every start: open, start Docker, end old web sessions, then let the applications in |
| `homelab-web.service` | Sets `tailscale serve` as `encrypted_data_serve` says. Entries with `always` stay while the data is locked |
| `homelab-lock.path`, `homelab-lock.service` | Carry out the lock that the role `guard` asks for with a file |
| `homelab-lock-failed.service` | If a lock fails, the server page says so instead of "locked" |

`/run/homelab-data/state` is one of `starting`, `unlocked`, `start-failed`, `locking`, `locked`, `lock-failed`, `poweroff`. No
file means unknown, never locked.

## The emergency lock

1. Write the flag `/var/lib/homelab-data/locked`, take the applications off the tailnet.
2. Stop backups and Docker, kill what is left of the containers.
3. Unmount and close. Whatever still holds the data is killed, except SSH, process 1 and the lock itself.
4. If that does not work within a minute: remove the key from the memory. Remaining programs get errors, the host keeps
   running. It has to be restarted before the next unlock, and the command says so.
5. If that fails as well: switch off.

The role never formats anything. It reports what is missing and skips the parts that need the data. While the data is
locked, Docker does not start and the mount point is read-only, so nothing ends up on the unencrypted disk by mistake.

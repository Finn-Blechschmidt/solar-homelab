# encrypted_data

One encrypted partition for everything worth protecting: Docker and containerd, documents, backups, compose
files and their secrets. Background: [ADR 0013](../../../docs/adr/0013-encryption-at-rest.md), use:
[runbook](../../../docs/runbooks/lock-and-unlock.md).

| Command | Effect |
|---|---|
| `homelab-data init` | Sets up the empty partition, once. Refuses if it finds anything on it |
| `homelab-data unlock` | Asks for the password, starts Docker, ends old web sessions, then switches `tailscale serve` on |
| `homelab-data lock` | Web access off, containers stopped, data closed. Switches the host off if the data cannot be closed |
| `homelab-data status` | |

- The password is never stored on the host and never known to Ansible.
- While the data is locked, Docker does not start and the mount point is read-only, so nothing ends up on the
  unencrypted disk by mistake.
- The role never formats anything. It reports what is missing and skips the parts that need the data.
- `homelab-lock.path` carries out the request of the lock button of the role `guard`.

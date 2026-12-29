# Roles

Small, self-written roles, one concern each. Conventions:

- `defaults/main.yml` documents every variable with a safe default.
- Only `ansible.builtin.*` modules (fully qualified), so no collections are required
  and linting works with plain `ansible-core`.
- Architecture-agnostic: tested on an arm64 VM, deployed on amd64.
- Idempotent: a second run must report `changed=0`.
- No secrets in defaults; secrets come from gitignored `local.yml` files.

| Role | Host | Purpose |
|---|---|---|
| `base` | minipc | Packages, timezone, chrony, admin user + keys, unattended-upgrades |
| `network` | minipc | DHCP (default) or static IPv4 via ifupdown |
| `ssh_hardening` | minipc | Key-only login, no root, lock-out guard, optionally only keys with fingerprint or PIN |
| `firewall` | minipc | nftables, default-drop inbound, single ports for the tailnet |
| `tailscale` | minipc | Apt repo, install, join with auth key |
| `encrypted_data` | minipc | Encrypted partition for Docker, documents and backups; opens itself, emergency lock, `tailscale serve` |
| `docker` | minipc | Docker Engine + Compose plugin from the official repo |
| `compose_stack` | minipc | Copies `compose/minipc` to the host and starts it, also for updates |
| `wol` | minipc | `wake-gpu-server` command, also on request of the job scheduler |
| `guard` | minipc | Confirmation of new browsers, record of sign-ins, server page with lock, messages by Telegram |
| `status` | minipc | Checks the host every five minutes, for the server page and the morning briefing |
| `postgres_backup` | minipc | Daily backup of databases, documents and stacks, encrypted copy to a NAS that cannot be deleted from here, monthly restore test |
| `wol_enable` | gpu-server | Persistent Wake-on-LAN on the NIC (needs the BIOS setting too) |
| `nvidia_driver`, `nvidia_container_toolkit`, `llm_server`, `job_worker`, `auto_shutdown` | gpu-server | **Placeholders** (disabled, fail if enabled): design notes and TODOs in each README |

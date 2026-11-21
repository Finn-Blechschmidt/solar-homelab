# Roles

Small, self-written roles, one concern each. Conventions:

- `defaults/main.yml` documents every variable with a safe default.
- Fully qualified module names (`ansible.builtin.*`).
- Architecture-agnostic: tested on an arm64 VM, deployed on amd64.
- Idempotent: a second run must report `changed=0`.
- No secrets in defaults; secrets come from gitignored `local.yml` files.

| Role | Hosts | Phase |
|---|---|---|
| *planned:* `base`, `network`, `ssh_hardening`, `firewall`, `tailscale`, `docker`, `postgres_backup`, `wol`, `alerting` | minipc | 2 |
| *planned:* `nvidia_driver`, `nvidia_container_toolkit`, `llm_server`, `job_worker`, `auto_shutdown` | gpu-server | 3 |

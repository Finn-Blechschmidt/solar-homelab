# guard

`homelab-guard`: a new browser needs a confirmation, every reading sign-in sends a Telegram message, and every
message has a lock button. Reasons and limits:
[ADR 0012](../../../docs/adr/0012-login-read-confirmation-and-lock.md), use:
[runbook](../../../docs/runbooks/lock-and-unlock.md).

One Python file without dependencies, running as an own user. It cannot unlock and has no root rights; for the
lock it creates a file that `homelab-lock.path` of the role `encrypted_data` watches.

| Source | Way | Message |
|---|---|---|
| Caddy | `GET /gate` before every request | New browser: number to confirm for the owner of the device, information for the others |
| Pocket ID | `POST /events`, its audit log stream | Reading: the account's owner. Changed sign-in settings, foreign or unknown device: everybody |
| SSH | Journal | Administrators, once per 10 minutes and address |
| `homelab-data` | `/run/homelab-data/state` | Start, lock, unlock |

- Messages are queued on disk, so an outage of Telegram only delays them.
- Both endpoints need `guard_key`. The port is open only for the bridge of the proxy (role `firewall`).
- Which device it is comes from Tailscale (`tailscale whois`), not from the browser.
- All sign-ins are kept for a year in `/var/lib/homelab-guard/guard.db`, readable even while the data is locked.
- Telegram commands: `/status`, `/lock` (or `/sperren`).

Tests: `python3 ansible/roles/guard/tests/test_guard.py`

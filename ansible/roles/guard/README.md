# guard

`homelab-guard`: only known browsers reach the applications, every sign-in is recorded, and there is a server page
with the state of the machine and an emergency lock. Reasons and limits:
[ADR 0012](../../../docs/adr/0012-login-read-confirmation-and-lock.md),
[ADR 0014](../../../docs/adr/0014-telegram-only-sends.md), use:
[runbook](../../../docs/runbooks/lock-and-unlock.md).

One Python file without dependencies, running as an own user. It cannot unlock and has no root rights; for the
lock it creates a file that `homelab-lock.path` of the role `encrypted_data` watches.

| Port | For | What |
|---|---|---|
| `127.0.0.1:9098` | `tailscale serve`, port 443 | Server page. Works without Docker, so also while the data is locked |
| `9099`, `GET /gate` | Caddy, `guard_gate_key` | "Is this browser known?" before every request to an application |
| `9099`, `POST /events` | Pocket ID, `guard_events_key` | Its audit log |

The host firewall opens 9099 only for the network `front` of the containers (role `firewall`).

| Command (root) | |
|---|---|
| `homelab-guard approve <number>` | Confirm a waiting browser. Needed for the very first one, later the server page does it |
| `homelab-guard browsers` | Known and waiting browsers |
| `homelab-guard events [count]` | What happened, kept for a year, readable while the data is locked |

- **Fails closed.** No known browser, no answer from Tailscale, or data that is not unlocked: nobody gets through.
- Which device it is comes from Tailscale (`tailscale whois`), not from the browser. For the server page the address
  comes from `X-Forwarded-For`, which tailscaled overwrites. Programs on the host itself could forge it, but
  they still need the cookie of a known browser.
- Telegram is optional and only gets messages: a sign-in to an application, SSH, new browser, unknown device,
  changed sign-in settings. Messages wait on disk during an outage, for a day at most.
- `/run/homelab-guard/health.json` tells the role `status` about problems: Tailscale does not answer, Pocket ID does not
  report sign-ins although people open applications, a lock did not happen, messages do not leave.

Tests: `python3 ansible/roles/guard/tests/test_guard.py`

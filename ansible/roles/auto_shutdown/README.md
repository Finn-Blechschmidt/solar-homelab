# auto_shutdown

**Status: placeholder (phase 3).** Powers the GPU server off when the queue has been empty for a grace period.

Setting `auto_shutdown_enabled: true` fails on purpose until the role is implemented. The hardware
of the GPU server is not final yet, so nothing here has been tested.

## Design notes

- A systemd timer runs a small script every minute. It shuts the host down only if
  (a) the job API reports an empty queue and no running job for `auto_shutdown_grace_minutes`,
  and (b) the "stay awake" flag is absent.
- Also wait while a backup copy is running (`pgrep rsync`); an interrupted copy is only repeated an hour later.
- The flag lets the admin keep the machine on while working manually (`touch` it over SSH, or
  set it through the dashboard/Telegram later). The script must fail safe: if the job API is
  unreachable it does **not** shut down and raises an alert.
- Shut down fully (S5) or suspend: open question 5, NVIDIA suspend is often unreliable.
- Consider a boot grace period so the host does not power off before the first poll.

## TODO

- [x] Queue-status endpoint in the job API (`GET /v1/worker/shutdown-status`, includes "stay awake")
- [ ] Script + timer + flag handling, with unit tests for the decision logic
- [ ] Telegram alert when the shutdown is skipped because the API is unreachable

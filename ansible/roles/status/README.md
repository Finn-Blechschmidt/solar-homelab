# status

`homelab-status` checks the host every five minutes and writes `/run/homelab-status/status.json`. The server page of
[`guard`](../guard/README.md) shows it, and the morning briefing adds one line about it. There is no outside service
and no alarm: [ADR 0017](../../../docs/adr/0017-monitoring.md).

```json
{"at": "2027-01-15T09:00:00+01:00", "ok": false,
 "problems": [{"id": "disk-root", "text": "System disk 92 % full"}],
 "backup": {"local": "2027-01-15T09:04:00+01:00", "copy": null, "restore_test": null}}
```

| Check | Problem if |
|---|---|
| Data | Locked, not opened, or **a lock that did not happen** |
| homelab-guard | Not running, or it reports a problem itself |
| Containers | Restart policy `always` or `unless-stopped`, but not running or not healthy |
| systemd | A unit has failed |
| Disks | Nearly full, SMART reports a failure or unreadable sectors |
| Backup | Local backup, copy or restore test too old (`/var/lib/homelab-backup/status.json`) |
| Updates | A restart waits for more than 7 days, or no successful run for 14 days |
| Clock | Not synchronised |
| SSH | Keys without fingerprint or PIN are accepted |

A check that does not work is reported as a problem, too. Readers must treat a missing or old file as a problem.
Limits are in `defaults/main.yml`. By hand: `sudo homelab-status`.

Tests: `python3 ansible/roles/status/tests/test_status.py`

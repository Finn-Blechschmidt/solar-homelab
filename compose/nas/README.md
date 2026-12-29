# Store for the backups on the NAS

[rest-server](https://github.com/restic/rest-server) 0.15.0 in append-only mode, for a Synology NAS with or without
Container Manager. Follow the [runbook](../../docs/runbooks/nas-setup.md).

| File | Purpose |
|---|---|
| `docker-compose.yml` | Project for Container Manager |
| `setup.sh` | Once as root: permissions, user ID, and without Container Manager the program with a checked checksum |
| `start.sh` | Without Container Manager: runs the program, started at boot |
| `tidy-up.sh` | Once a year by hand: a second server that may delete, for three hours |
| `htpasswd` | Not in the repository: name and hash of the password of the mini PC |

All of them go into the folder `server` of the shared folder `homelab`. The copies are next to it in `copies`.

**The options `--append-only` and `--private-repos` protect the copies from a hacked server. Never remove them.**
`scripts/tests/test_backup.sh` takes the image and the options from `docker-compose.yml` and tries to delete and
replace every file.

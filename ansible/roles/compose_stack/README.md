# compose_stack

Copies `compose/<host>` to `/srv/data/stacks/<host>` and starts it. This is also the way to install updates: merge
the pull request of Dependabot, then run

```bash
ansible-playbook ansible/playbooks/minipc.yml --tags stack
```

- Copied are only files that belong to the repository. `.env`, `config/` and `caddy/sites/*.caddy` exist only on the
  host and are never touched; the [backup](../postgres_backup/README.md) saves them.
- Without `.env`, or with a `CHANGE_ME` in it, nothing is started. While the data is locked, nothing is done.
- Files that were removed from the repository stay on the host.
- After a change of your own `caddy/sites/*.caddy`, run `docker compose restart caddy` in the directory.
- Read the release notes before an update of Pocket ID or Paperless-ngx, and make a backup first:
  `sudo homelab-backup local`.

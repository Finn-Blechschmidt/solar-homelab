# Compose stack: minipc

| Profile | Services |
|---|---|
| (always) | `postgres`, one database per application; `caddy`, the only way in; `pocket-id`, the login |
| `apps` | `job-api`, `job-scheduler`, `job-bot` (all from `solar-job-runner`), own applications |
| `documents` | `documents` (Paperless-ngx) and its message broker |

Every image must run on amd64 **without AVX**; results are tracked in
[`docs/hardware.md`](../../docs/hardware.md).

## Set up

On the mini PC the stack lives in `/srv/data/stacks/minipc`, inside the encrypted data, because `.env` contains
all passwords. Copy this directory there and continue in it:

```bash
cp .env.example .env     # gitignored, fill in real values
mkdir -p config          # gitignored: which jobs run when, which pages are watched
cp <solar-job-runner>/config/schedules.example.toml config/schedules.toml
cp <solar-job-runner>/config/watches.example.toml config/watches.toml
cp <solar-job-runner>/config/briefing.toml config/
docker compose up -d                   # database, proxy and login
docker compose --profile apps up -d    # job system
```

Then set up the sign-in: [runbook](../../docs/runbooks/lock-and-unlock.md).

## Document archive

Run [`documents/setup.py`](documents/setup.py) before anybody signs in, see "Applications" in the
[runbook](../../docs/runbooks/lock-and-unlock.md). There are no passwords and no administrator account.

- Everybody gets an account at the first sign-in with a passkey. Documents belong to the account that uploads
  them and are visible to others only if they are shared.
- An application that searches the archive uses the API token of the person it works for (Paperless: *My
  profile*).
- An application that only hands over documents uses the token of the account `upload`, which sees nothing. If the
  file is called `alex__invoice.pdf`, it belongs to alex. **Without such a prefix every reader sees it.**
- Tokens work only inside the server. From the tailnet the proxy removes them.

## Own web applications

Copy `caddy/sites/example.caddy.example` to `caddy/sites/<name>.caddy` (gitignored) and restart `caddy`. The
application joins the network `minipc_web` and publishes no port. Pass on only its own cookies: cookies ignore the
port, so the browser also sends the session of the login.

## Notes

- `job-scheduler` uses the host network, because Wake-on-LAN packets do not leave a bridge network.
- Another application gets its database with
  `docker exec -i postgres create-app-database <name>` (password on standard input) and joins the
  network `minipc_backend`.
- The document archive stores everything below `DOCUMENTS_DIR`. Add this directory to
  `postgres_backup_file_dirs`, otherwise only its database is backed up.

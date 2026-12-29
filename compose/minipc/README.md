# Compose stack: minipc

| Profile | Services |
|---|---|
| (always) | `postgres`, one database per application; `caddy`, the only way in; `pocket-id`, the login |
| `apps` | `job-api`, `job-scheduler`, `job-web` (all from `solar-job-runner`) |
| `documents` | `documents` (Paperless-ngx) and its message broker |
| `timeblocking` | Example of an own application. Its image does not exist yet |

Every image must run on amd64 **without AVX**; results are tracked in
[`docs/hardware.md`](../../docs/hardware.md).

## Set up

On the mini PC the stack lives in `/srv/data/stacks/minipc`, inside the encrypted data, because `.env` contains
all passwords. The role [`compose_stack`](../../ansible/roles/compose_stack/README.md) copies this directory there and
starts it:

1. Run the playbook. It copies the files and says that `.env` is missing.
2. On the mini PC, as root in that directory:

   ```bash
   install -m 600 .env.example .env     # gitignored, fill in real values
   mkdir -p config                      # gitignored: which jobs run when, which pages are watched
   ```

   For the job system, copy `schedules.example.toml` as `schedules.toml`, `watches.example.toml` as `watches.toml` and
   `briefing.toml` from its `config/` into this `config/`.
3. Run the playbook again. It starts database, proxy and login.
4. Applications: after their client in Pocket ID exists, add them to `compose_stack_profiles` in `local.yml`, e.g.
   `[apps, documents]`, and run the playbook once more. The same command installs updates later.

Then set up the sign-in: [runbook](../../docs/runbooks/lock-and-unlock.md).

### Images of own applications

They are in no registry. Build them for the processor of the mini PC on a computer with their source, and hand them over:

```bash
docker build --platform linux/amd64 --tag solar-job-runner:local <solar-job-runner>
docker save solar-job-runner:local --output image.tar
scp image.tar ops@minipc: && ssh -t ops@minipc 'sudo docker load --input image.tar && rm image.tar'
```

`JOB_RUNNER_IMAGE=solar-job-runner:local` in `.env` selects it. Then run the playbook with `--tags stack`.

**Neither these images nor their source are part of the backup.** Without the source, a restored database is of little use.
Keep it in a second place, for example as a bare Git repository below `/srv/data/stacks`, which is saved every day.

## Networks

Every application has its own network and none of them reaches another one. The shared services (`postgres`, `caddy`,
`pocket-id`) join each. Only `job-scheduler` has access to the internet. Reasons and the complete list:
[ADR 0018](../../docs/adr/0018-separate-applications.md).

| Port of the tailnet | Goes to |
|---|---|
| 443 | Server page of `homelab-guard`, not part of this stack |
| 8444 | `documents` |
| 8445 | `pocket-id` |
| 8446 | `job-web` |
| 8447, 8448 | Own applications, networks `minipc_app1` and `minipc_app2` |
| 8080 | `job-api`, for the GPU server only |

The network `front` needs the host firewall (role `firewall`), which closes its way to the internet and opens the port of
the guard. Without the guard Caddy lets nobody through.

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

Two places are prepared, ports 8447 and 8448. The application can have an own compose file in its own directory. It
publishes no port and joins the network of its place:

```yaml
services:
  my-application:
    image: ghcr.io/example/my-application:1.0.0
    networks: [place]
networks:
  place: {name: minipc_app1, external: true}
```

1. Copy `caddy/sites/example.caddy.example` to `caddy/sites/<name>.caddy` (gitignored), enter port, name and cookies, and
   restart `caddy`. Pass on only its own cookies: cookies ignore the port, so the browser also sends the session of
   the login.
2. Add it to `guard_apps`, and to `encrypted_data_sessions` if it keeps web sessions, both in the inventory.
3. Sign-in through a client in Pocket ID. Inside the network its address is `http://pocket-id:1411`.
4. Database: `docker exec -i postgres create-app-database <name>` (password on standard input), address `postgres:5432`.

Only if it needs them: the network `minipc_link-documents` for the API of the archive (`http://documents:8000`) or
`minipc_link-jobs` for the job API (`http://job-api:8080`, with an own token in `JOB_API_CLIENTS`). Each is meant for
**one** application, because its members reach each other. A second one needs a second network in `compose.yml`.
Docker creates them only together with their service: `link-documents` needs the profile `documents`, `link-jobs` the profile
`apps`. Start the stack with both before such an application.

## Notes

- `job-scheduler` cannot send Wake-on-LAN packets, because they do not leave its network. It creates
  `/run/homelab-wake/request`, and the role `wol` sends the packet.
- `job-scheduler` reads `/run/homelab-status/status.json` of the role `status` for its line in the briefing.
- PostgreSQL has no port on the host: `docker exec -it postgres psql -U postgres`.
- After a change in `caddy/` restart the proxy: `docker compose restart caddy`.
- The document archive stores everything below `DOCUMENTS_DIR`. The default is part of the backup. Add another directory to
  `postgres_backup_file_dirs`, otherwise only the database is saved.

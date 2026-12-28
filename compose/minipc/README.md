# Compose stack: minipc

| Profile | Services |
|---|---|
| (always) | `postgres`, one database per application |
| `apps` | `job-api`, `job-scheduler`, `job-bot` (all from `solar-job-runner`), own applications |
| `documents` | `documents` (Paperless-ngx) and its message broker |

Every image must run on amd64 **without AVX**; results are tracked in
[`docs/hardware.md`](../../docs/hardware.md).

## Set up

```bash
cp .env.example .env     # gitignored, fill in real values
mkdir -p config          # gitignored: which jobs run when, which pages are watched
cp <solar-job-runner>/config/schedules.example.toml config/schedules.toml
cp <solar-job-runner>/config/watches.example.toml config/watches.toml
cp <solar-job-runner>/config/briefing.toml config/
docker compose --profile apps up -d
```

## Document archive

```bash
docker compose --profile documents up -d
docker compose exec documents python3 manage.py createsuperuser
```

Give every person an own account without administrator rights. Documents belong to the account that
uploads them and are visible to others only if they are shared. An application that searches the
archive uses the API token of the person it works for (Paperless: *My profile*); the account needs the
permission to view documents.

## Notes

- `job-scheduler` uses the host network, because Wake-on-LAN packets do not leave a bridge network.
- Another application gets its database with
  `docker exec -i postgres create-app-database <name>` (password on standard input) and joins the
  network `minipc_backend`.
- The document archive stores everything below `DOCUMENTS_DIR`. Add this directory to
  `postgres_backup_file_dirs`, otherwise only its database is backed up.

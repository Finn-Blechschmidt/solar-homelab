# Architecture

Two machines, one control plane. The mini PC (`minipc`) is on 24/7 and owns state
and scheduling. The GPU server (`gpu-server`) is powered on only when there is work
and pulls that work from the mini PC. Decisions behind this are in [`adr/`](adr/).

## Components

| Component | Runs on | Purpose |
|---|---|---|
| PostgreSQL (one instance, separate databases) | minipc | App data and the job queue ([ADR 0010](adr/0010-shared-postgresql-instance.md)) |
| Job API, scheduler and private page (`solar-job-runner`, own repo) | minipc | Accept jobs, wake the GPU node, expose jobs to the worker, answer questions on the page, send the morning briefing by Telegram |
| Proxy (Caddy) and login (Pocket ID, passkeys only) | minipc | The only way to the web applications ([ADR 0012](adr/0012-login-read-confirmation-and-lock.md)), one port and one network for each ([ADR 0018](adr/0018-separate-applications.md)) |
| `homelab-guard` | minipc, outside Docker | Lets only confirmed browsers through, records every sign-in, server page with status and emergency lock, messages about sign-ins by Telegram ([ADR 0014](adr/0014-telegram-only-sends.md)) |
| Encrypted data partition | minipc | Everything of Docker, documents, backups ([ADR 0013](adr/0013-encryption-at-rest.md)). Opens itself with the security chip ([ADR 0015](adr/0015-data-opens-itself.md)) |
| Document archive (Paperless-ngx) | minipc | Scanned documents with full-text search |
| App containers (e.g. timeblocking app) | minipc | Built in their own repos, deployed here as images |
| Wake-on-LAN sender | minipc, outside Docker | Powers on `gpu-server` when the scheduler asks for it |
| `homelab-status` | minipc, outside Docker | Checks the host every five minutes, for the server page and one line in the briefing ([ADR 0017](adr/0017-monitoring.md)) |
| Backup, encrypted copy and restore test | minipc, copy to the NAS at a second place | [ADR 0016](adr/0016-backup-to-a-nas-at-a-second-place.md) |
| Job worker (`solar-job-runner`) | gpu-server | Pulls jobs, runs them with the local LLM, returns results |
| LLM server (Ollama or llama.cpp) | gpu-server | Local inference |
| Speech server (Kokoro) | gpu-server | Reads the briefing aloud, on the CPU |
| Auto-shutdown | gpu-server | Powers off after the queue stayed empty for a grace period |
| Tailscale | all machines | Remote admin and inter-node traffic ([ADR 0003](adr/0003-network-guest-lan-and-tailscale.md)) |

## Network

```mermaid
flowchart TB
    internet((Internet))
    subgraph router[Router]
        home[Home network<br/>other devices, inverter]
        guest[Guest LAN port<br/>isolated from home network]
    end
    internet --- router
    guest --- sw[Optional small switch]
    sw --- minipc[minipc]
    sw --- gpu[gpu-server]
    minipc -. Tailscale .- laptop([Admin laptop])
    gpu -. Tailscale .- laptop
```

- Both servers sit in the router's guest LAN, so a compromised server cannot reach the
  home network. No port forwarding; remote access is Tailscale only,
  with [access rules](adr/0011-tailnet-access-rules.md) per person and server.
- On `tailscale0` the host firewall admits only SSH. Web traffic goes through `tailscale serve`:

  | Port | Content | While locked |
  |---|---|---|
  | 443 | Server page of `homelab-guard` | stays |
  | 8444 | Document archive | off |
  | 8445 | Login | off |
  | 8446 | Private page of the job system | off |
  | 8447, 8448 | Own applications | off |
  | 8080 | Job API, for `gpu-server` only | off |

- Every application has its own container network without internet access. Only the job scheduler has one
  ([ADR 0018](adr/0018-separate-applications.md)).
- Known consequence: the mini PC cannot reach devices in the home network, including a
  PV inverter ([ADR 0009](adr/0009-pv-data-access.md)).

## Job flow (pull model)

```mermaid
sequenceDiagram
    autonumber
    participant App as App / private page
    participant API as Job API + scheduler (minipc)
    participant DB as PostgreSQL (minipc)
    participant GPU as gpu-server (worker + LLM)

    App->>API: create job (type, payload, deadline)
    API->>DB: INSERT job (status = queued)
    Note over API: Scheduler decides when to wake:<br/>fixed time, PV surplus, or on demand
    API->>GPU: Wake-on-LAN
    GPU->>API: boot done, worker pulls next job (token auth)
    API->>DB: claim job (FOR UPDATE SKIP LOCKED)
    GPU->>GPU: run with local LLM
    GPU->>API: submit result
    API->>App: result available
    Note over GPU: queue empty for N minutes<br/>and no "stay awake" flag
    GPU->>GPU: shut down
```

### Job types

| Type | Example | Wake-up rule |
|---|---|---|
| Fixed schedule | Morning briefing, ready before 08:00 | Wake around 07:15, independent of PV |
| PV-dependent | Batch processing, documents | As soon as PV surplus exceeds a threshold, at the latest at the deadline |
| On demand | Question on the private page, request of an app | Wake immediately |

### Failure handling

| Failure | Detection | Reaction |
|---|---|---|
| GPU server does not wake | No worker heartbeat within timeout after WoL | Retry WoL, then a notice on the private page; fixed-schedule jobs use their fallback |
| Job hangs | Visibility timeout expires | Job returns to the queue (bounded retries), a notice after the last one |
| Power outage | The morning briefing is missing ([ADR 0017](adr/0017-monitoring.md)) | The mini PC boots after AC loss, opens its data and starts everything by itself |
| Something on the mini PC does not work | `homelab-status` | Server page and one line in the briefing |
| Somebody else uses an account | Telegram message at every sign-in | Lock on the server page: applications off, data closed, also after a restart |
| LLM unavailable | Job fails or deadline reached | Fallback, e.g. morning briefing without LLM summary |

## Environments

| Environment | Where | Purpose |
|---|---|---|
| Development | Laptop, Docker Compose | App development |
| Test | Debian 13 VM (QEMU) on the laptop (arm64) | Verify Ansible roles |
| Target | Real `minipc` / `gpu-server` | Production; AVX-specific checks only here |

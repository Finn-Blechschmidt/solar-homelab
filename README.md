# solar-homelab

[![lint](https://github.com/Finn-Blechschmidt/solar-homelab/actions/workflows/lint.yml/badge.svg)](https://github.com/Finn-Blechschmidt/solar-homelab/actions/workflows/lint.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Infrastructure as code for a **solar-aware two-node homelab**: a low-power mini PC
runs 24/7 as the control plane, and a GPU server wakes up only when there is work
to do, preferably when the photovoltaic (PV) system produces surplus power.

> **Status:** 🚧 Built and tested on a laptop and in a VM, not yet running on the real machines.
> See the [roadmap](#roadmap).

## Why

Running a GPU server around the clock for a few LLM jobs per day wastes energy.
This setup keeps a ~5–9 W mini PC always on, queues work there and powers the
GPU node on demand: on a fixed schedule, when solar surplus is available, or
immediately for interactive requests.

## Architecture

```mermaid
flowchart LR
    subgraph internet[Internet]
        ts[(Tailscale<br/>coordination)]
        tg[Telegram API]
    end

    subgraph guest[Router guest LAN – isolated from home network]
        subgraph minipc[minipc · 24/7 · control plane]
            apps[App containers]
            api[Job API<br/>+ scheduler]
            pg[(PostgreSQL<br/>job queue + app DBs)]
            guard[Guard<br/>server page, status, lock]
        end
        subgraph gpu[gpu-server · on demand]
            worker[Job worker]
            llm[Local LLM server]
        end
    end

    laptop([Admin laptop]) -- Tailscale --> minipc
    laptop -- Tailscale --> gpu
    apps -- enqueue jobs --> api
    api --> pg
    api -- Wake-on-LAN --> gpu
    worker -- pull jobs / push results<br/>HTTP + token --> api
    worker --> llm
    api -- morning briefing --> tg
    guard -- sign-ins --> tg
    minipc -- encrypted backup, Tailscale --> nas[(NAS at a<br/>second place)]
    minipc -.-> ts
    gpu -.-> ts
```

Key ideas (details and trade-offs in [`docs/adr/`](docs/adr/)):

| Topic | Decision |
|---|---|
| Roles | `minipc` = always-on control plane, `gpu-server` = on-demand compute |
| OS / config | Debian stable (minimal) + Ansible |
| Network | Router guest LAN for isolation, remote access only via Tailscale, no port forwarding |
| Jobs | Pull model: the GPU worker fetches jobs from a PostgreSQL queue after wake-up |
| Access | Passkeys only, every new browser has to be confirmed once, every sign-in is reported. Telegram only receives messages and can control nothing |
| Emergency | A lock on the server page closes the data and stays closed after a restart |
| Separation | One network, one address and one token per application |
| Data | Encrypted partition that opens itself after a power cut, encrypted copy on a NAS at a second place that the server cannot delete |
| Secrets | Never in this repository – not even encrypted |
| Apps | Built and versioned in their own repositories, deployed here as container images |

## Repository layout

```text
.
├── ansible/            # inventory examples, roles, playbooks
├── compose/
│   ├── minipc/         # Docker Compose stack for the control plane
│   └── gpu-server/     # Docker Compose stack for the GPU node
├── docs/
│   ├── architecture.md
│   ├── adr/            # architecture decision records
│   ├── runbooks/       # step-by-step operational guides
│   └── hardware.md
├── tailscale/          # example access rules for the tailnet
├── scripts/            # helper and CI scripts
└── .github/workflows/  # lint + secret scanning
```

## Getting started

Prerequisites on the admin machine: `ansible-core`, `pre-commit`, `gitleaks`.

```bash
git clone https://github.com/Finn-Blechschmidt/solar-homelab.git
cd solar-homelab
pre-commit install

# Real values live in gitignored files – start from the examples:
cp ansible/inventory/hosts.example.yml ansible/inventory/hosts.yml
cp ansible/inventory/group_vars/all/local.yml.example ansible/inventory/group_vars/all/local.yml
cp ansible/inventory/host_vars/minipc/local.yml.example ansible/inventory/host_vars/minipc/local.yml

ansible-playbook ansible/playbooks/site.yml --check --diff
```

## Public-repo hygiene

This repository is public, so it contains **placeholders only**:

- hosts are called `minipc`, `gpu-server` and `nas`, the tailnet is `example.ts.net`
- IP and MAC addresses use documentation ranges (RFC 5737 / RFC 7042)
- real values live in gitignored `local.yml`, `hosts.yml` and `.env` files,
  each with a committed `*.example` template next to it

Two hooks enforce this on every commit and in CI:
[gitleaks](https://github.com/gitleaks/gitleaks) for credentials and
[`scripts/check_private_data.py`](scripts/check_private_data.py) for IPs, MACs,
tailnet names, chat IDs and e-mail addresses.

## Roadmap

| Milestone | Goal |
|---|---|
| M1 | Mini PC provisioned and hardened |
| M2 | Go-live at the target site |
| M3 | GPU server provisioned |
| M4 | Job system (queue, wake-up, worker, auto-shutdown) |
| M5 | PV-surplus-driven scheduling |

## License

[MIT](LICENSE)

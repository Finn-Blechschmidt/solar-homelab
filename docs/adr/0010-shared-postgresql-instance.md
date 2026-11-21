# 0010: One PostgreSQL instance with separate databases

- **Status:** accepted
- **Date:** 2026-11-21

## Context and problem statement

The timeblocking app and the job queue both need PostgreSQL on a mini PC with 16 GB RAM
(vendor-rated for 8 GB) and a single SSD.

## Considered options

1. **One instance, one database and one role per application**
2. One instance, one database, separate schemas
3. One instance per application

## Decision

Chosen option: **1**. Each app gets its own database and its own role, with privileges
limited to that database. An init script in `compose/minipc/` creates them from variables.

## Consequences

- Good: lowest RAM and operational overhead; one backup job (per-database dumps); isolation
  by role means one app cannot read another's data.
- Bad: shared failure domain and shared major-version upgrades; one noisy app can affect the
  others (acceptable at this scale; revisit if load grows).
- Bad: no transactional enqueue across databases; the job API owns its own database.

## Pros and cons of the options

### 2. Schemas

- Good: slightly simpler. Bad: weaker isolation and awkward per-app dumps/restores.

### 3. Instance per app

- Good: strongest isolation. Bad: multiplies RAM use and maintenance on constrained hardware.

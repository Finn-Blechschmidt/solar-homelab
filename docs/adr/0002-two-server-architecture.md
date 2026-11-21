# 0002: Two-server architecture (always-on control plane + on-demand GPU node)

- **Status:** accepted
- **Date:** 2026-11-21

## Context and problem statement

A GPU server draws far more power than a mini PC. LLM jobs are needed only a few times a
day, and the site has a PV system, so running them when solar surplus exists is cheaper
and greener. Some services (apps, Telegram bots, scheduling, backups) must be available
around the clock.

## Decision drivers

- Low idle power for everything that must always run
- GPU node should be off unless needed
- Apps must not depend on the GPU node being awake
- Few moving parts, operable by one person

## Considered options

1. One big server running 24/7
2. One big server with suspend/wake and all services on it
3. **Mini PC as control plane, GPU server as on-demand worker**

## Decision

Chosen option: **3**.

- `minipc` (≈5–9 W idle) runs PostgreSQL, apps, the job API/scheduler, Wake-on-LAN, monitoring
  and backups.
- `gpu-server` runs the LLM and a worker that pulls jobs. It is powered on by Wake-on-LAN
  and shuts itself down when idle.
- Apps never talk to the GPU server directly; they create jobs on the mini PC
  ([ADR 0005](0005-job-processing.md)).

## Consequences

- Good: lowest always-on power; apps keep working while the GPU node is off; a clear
  security boundary (only the mini PC faces apps).
- Bad: two machines to maintain; jobs have wake-up latency; the mini PC is a single point
  of failure for scheduling (mitigated by backups and alerting).
- The mini PC's CPU has no AVX, which constrains container images
  ([hardware.md](../hardware.md)).

## Pros and cons of the options

### 1. One server 24/7

- Good: simplest. Bad: continuous high idle draw; defeats the solar idea.

### 2. One server with suspend

- Good: one machine. Bad: apps go down when it sleeps; NVIDIA suspend/resume is often
  unreliable; no always-on host for scheduling and alerting.

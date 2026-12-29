# 0008: Monitoring and alerting

- **Status:** superseded by [0017](0017-monitoring.md), never carried out as proposed
- **Date:** 2026-11-21

## Context and problem statement

The servers run unattended. Failures (failed wake-up, hung job, failed backup, host down, power or
internet outage) must reach the admin quickly via Telegram, at no cost, on a mini PC with
limited RAM and no AVX. A monitor running only on the mini PC cannot report that the mini PC
itself, or the site's internet connection, is down.

## Decision drivers

- Detect total outage (power, internet, host) from outside
- Low resource use, no AVX requirement
- Free, little maintenance, Telegram notifications

## Considered options

1. **Uptime Kuma** (self-hosted)
2. **Healthchecks.io** (hosted dead-man's-switch; free Hobbyist plan with a limited number
   of checks, 20 at time of writing, verify before relying on it)
3. Prometheus + Alertmanager + Grafana (self-hosted)
4. Combination of 1/2 with a small local Telegram helper

## Comparison

| Criterion | Uptime Kuma | Healthchecks.io | Prometheus stack |
|---|---|---|---|
| Detects host/site down | No (dies with the host) | **Yes** (missing ping) | No (unless remote) |
| Detects failed cron/timer (backup, wake) | Push monitors | **Yes** (core purpose) | With extra work |
| Service/HTTP checks and dashboard | **Yes** | Limited | Yes |
| Metrics/graphs (CPU, power, GPU) | No | No | **Yes** |
| RAM on the mini PC | Moderate (Node.js) | None | High |
| Telegram | Built in | Built in | Via Alertmanager config |
| Setup/maintenance | Low | Very low | High |
| Cost | Free | Free tier | Free |

## Proposed decision

**Healthchecks.io for "is it alive and did the jobs run" (heartbeat from timers and the
mini PC) plus a small local alert helper (`alerting` role) that sends Telegram messages
directly for local failures.** Add Uptime Kuma later only if a status dashboard for
services is wanted. Skip Prometheus/Grafana for now: too heavy for the mini PC and the
questions we ask are binary.

## Consequences

- Good: the only option that notices a dead site; almost no resource use; trivial to run.
- Bad: depends on a third-party service (free tier); heartbeat URLs are secrets
  ([ADR 0006](0006-secrets-management.md)); no historical metrics.
- Follow-up: define the checks (host heartbeat, nightly backup, morning wake, job queue age).

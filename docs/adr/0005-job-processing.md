# 0005: Job processing – pull model on a PostgreSQL queue

- **Status:** accepted; superseded in part by [0014](0014-telegram-only-sends.md) (Telegram only gets the briefing)
- **Date:** 2026-11-21

## Context and problem statement

Apps need LLM results, but the GPU server is usually off. Work must be queued, the GPU
node woken at the right time, and results returned reliably, with fallbacks when it fails.

## Decision drivers

- Apps must never depend on the GPU node being reachable
- Few moving parts and low RAM use on the mini PC
- Survive power loss, failed wake-ups and hanging jobs
- Support three job kinds: fixed schedule, PV-dependent, on demand

## Considered options (transport)

1. **Pull:** after waking, a worker on the GPU server fetches jobs from the mini PC
2. Push: the mini PC calls an API on the GPU server

## Considered options (queue)

1. **PostgreSQL** with `SELECT … FOR UPDATE SKIP LOCKED`
2. Redis/Valkey streams
3. RabbitMQ or NATS JetStream

## Decision

Chosen: **pull model on a PostgreSQL queue**.

- Apps create jobs through the job API on the mini PC (`solar-job-runner`, separate
  repository; this repository only holds deployment and configuration).
- A scheduler wakes the GPU node by Wake-on-LAN according to the job kind
  (see [architecture](../architecture.md#job-types)).
- The worker authenticates with a token over HTTP (Tailscale/LAN), claims jobs, returns
  results, and keeps sending heartbeats.
- Claimed jobs carry a visibility timeout; expired jobs return to the queue with bounded retries.
- When the queue has been empty for a grace period and no "stay awake" flag is set, the GPU
  node shuts down.
- Failures raise a Telegram alert and trigger fallbacks (e.g. morning briefing without LLM
  summary).

## Consequences

- Good: the GPU node needs no inbound exposure; state lives in the database that is backed
  up anyway; no extra broker (saves RAM; PostgreSQL already runs).
- Good: transactional enqueue together with app data is possible.
- Bad: polling adds a little latency; throughput is limited versus a broker (irrelevant at
  a few jobs per day).
- Follow-up: define the job API contract and schema in `solar-job-runner`.

## Pros and cons of the options

### Push

- Bad: needs the GPU node reachable and awake; an app request would fail whenever it is off.

### Redis/Valkey streams

- Good: purpose-built, fast. Bad: one more service and persistence setup for little gain.

### RabbitMQ / NATS

- Good: rich routing and delivery guarantees. Bad: too heavy for a 16 GB mini PC and a
  handful of jobs.

# 0017: Monitoring without an outside service

- **Status:** accepted (tested in a VM, to be verified on the mini PC)
- **Date:** 2026-12-29
- **Supersedes:** the proposal in [0008](0008-monitoring-and-alerting.md)

## Context and problem statement

[ADR 0008](0008-monitoring-and-alerting.md) proposed Healthchecks.io and failure messages by Telegram. Telegram is now
reserved for the briefing and for sign-ins ([ADR 0014](0014-telegram-only-sends.md)), and an outside service would be
another account and another party that knows when the server runs. Still, the server runs unattended, and problems such
as a missing backup must not stay unnoticed.

## Considered options

1. **A status file on the host**, shown on the server page and summarised in the morning briefing
2. Healthchecks.io plus messages by Telegram (the proposal of 0008)
3. Uptime Kuma or Prometheus on the mini PC

## Decision

Chosen option: **1**.

- `homelab-status` checks the host every five minutes and writes `/run/homelab-status/status.json`. It contains no personal
  data. The list of checks is in the [role](../../ansible/roles/status/README.md).
- The **server page** shows it, also while the data is locked.
- The job scheduler reads it and adds **one line to the briefing**: everything in order, or the problems.
- **No briefing means: the server, its internet connection or its power is down.** The briefing also comes without
  the GPU server, so that is not the reason. This replaces a monitor on another machine.
- A missing or old file counts as a problem, not as "everything in order". So does a check that does not work.

## Consequences

- Good: no account, no further service, almost no load.
- Good: one place that says what is wrong, instead of messages that nobody reads after a few weeks.
- Bad: **a failure is noticed the next morning, not at once.** For a server that nobody depends on by the minute this is
  enough.
- Bad: somebody has to notice that something is *missing*. If the briefing is switched off, nobody
  watches, except whoever opens the server page.
- Bad: whoever has root rights on the server can write "everything in order". This is monitoring against
  failures, not against attackers.

## Pros and cons of the other options

### 2. Healthchecks.io

- Good: notices an outage within minutes. Bad: a further party, and a message channel that no longer exists. It can be
  added later without changing anything else.

### 3. On the mini PC

- Bad: more to maintain, and it cannot report that the mini PC itself is down either.

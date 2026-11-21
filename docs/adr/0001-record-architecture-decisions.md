# 0001: Record architecture decisions

- **Status:** accepted
- **Date:** 2026-11-21

## Context and problem statement

The repository doubles as a portfolio project and a long-lived operations reference.
Decisions must stay understandable months later, also for readers who were not involved.

## Considered options

1. No written decisions, rely on commit history
2. Wiki or notes outside the repository
3. ADRs in the repository

## Decision

Chosen option: **ADRs in `docs/adr/`**, using a trimmed [MADR](https://adr.github.io/madr/)
template. They are versioned with the code, reviewed like code and never edited after
acceptance; a new ADR supersedes an old one.

## Consequences

- Good: decisions and their trade-offs live next to the code they affect.
- Bad: small overhead per decision; keep ADRs short.

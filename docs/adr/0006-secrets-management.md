# 0006: Secrets management – never in the repository

- **Status:** accepted
- **Date:** 2026-11-21

## Context and problem statement

The repository is public. Tokens (Telegram, job API), database passwords, OAuth tokens and
Tailscale auth keys are needed to run the stack but must never be exposed.

## Considered options

1. **Secrets only outside Git:** password manager as source of truth, gitignored local files
   on the admin machine, files with mode `0600` on the servers
2. Encrypted secrets in the repository (Ansible Vault, SOPS/age)
3. A secrets service (HashiCorp Vault, cloud secret manager)

## Decision

Chosen option: **1**.

- Source of truth: the admin's password manager.
- On the admin machine: gitignored files (`ansible/inventory/**/local.yml`, `.env`);
  committed `*.example` files list every variable with a `CHANGE_ME` placeholder.
- On the servers: Ansible writes them to root-owned files with mode `0600`
  (or container env files), never into images.
- Tailscale auth keys: one-off, short-lived, pre-approved; rotate after use.
- Enforcement: gitleaks and `scripts/check_private_data.py` as pre-commit hooks and in CI.
- Compromised value: revoke and rotate at the source; history rewrite is not enough on a
  public repository.

## Consequences

- Good: nothing sensitive can leak through Git, even from a stolen laptop clone or a
  future cryptographic weakness; zero extra services.
- Bad: no single-command rebuild from the repository alone; the password manager is a
  required part of the recovery procedure (documented in the runbooks).

## Pros and cons of the options

### 2. Encrypted in the repo

- Good: complete rebuild from Git. Bad: ciphertext in a public repo is permanent and
  attackable offline; key management still needed.

### 3. Secrets service

- Bad: heavy for two hosts and one admin; extra RAM and operations.

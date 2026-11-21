# 0004: Debian stable and Ansible for host configuration

- **Status:** accepted
- **Date:** 2026-11-21

## Context and problem statement

Both hosts need a reproducible, low-maintenance operating system setup that can be rebuilt
from scratch and reviewed as code.

## Decision drivers

- Long-term stability, security updates without babysitting
- Small footprint on a 16 GB mini PC
- Reproducibility and idempotency; rebuild after disk failure
- Good NVIDIA driver support for the GPU node

## Considered options

1. **Debian stable (minimal, no desktop) + Ansible**
2. Ubuntu Server + cloud-init + Ansible
3. NixOS
4. Manual setup with documentation

## Decision

Chosen option: **Debian 13 "Trixie" + Ansible** (agentless, over SSH). Fall back to
Debian 12 only if Trixie proves problematic on the mini PC hardware.

- Own small roles with fully qualified module names instead of large community roles, so
  every line is understood and reviewable.
- Roles are architecture-agnostic: tested on an arm64 VM, deployed on amd64.
- Idempotency is a requirement: a second run reports `changed=0`.
- The OS install itself stays manual (runbook); Ansible takes over after the first SSH login.

## Consequences

- Good: familiar tooling, readable YAML, no agent on hosts, unattended security updates.
- Bad: the VM test target is arm64, so AVX-related issues can only be tested on real hardware.
- Bad: OS install is not fully automated; acceptable for two hosts.

## Pros and cons of the options

### 2. Ubuntu

- Good: popular. Bad: snap and extra services; no advantage here.

### 3. NixOS

- Good: declarative OS. Bad: steep learning curve, smaller overlap with common job skills.

### 4. Manual

- Bad: not reproducible; rejected.

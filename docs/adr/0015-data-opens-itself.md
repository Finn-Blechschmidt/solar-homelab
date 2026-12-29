# 0015: The data opens itself after a start

- **Status:** accepted (tested in a VM with a simulated TPM, to be verified on the mini PC)
- **Date:** 2026-12-29
- **Supersedes:** the rules for unlocking in [0013](0013-encryption-at-rest.md)

## Context and problem statement

[ADR 0013](0013-encryption-at-rest.md) wants a password after every start. After a power cut all applications stand
still until an administrator has time. The owner rates the theft of the machine as a low risk and accepts it. Encryption
stays as a reasonable measure against the more likely cases: a disk that is replaced, sold or thrown away.

## Considered options

1. **Key in the security chip (TPM)**, the password stays valid
2. Key in a file on the system disk
3. Password after every start, as before
4. No encryption

## Decision

Chosen option: **1**, and 2 for machines without a TPM. `encrypted_data_unlock` selects it.

| What happens | `tpm` | `keyfile` | `password` |
|---|---|---|---|
| Power cut, restart | Opens itself | Opens itself | Waits for the password |
| Disk removed, sold, thrown away | **Closed** | Open: the key is on the same disk | **Closed** |
| Whole machine stolen | Open | Open | **Closed** |
| Emergency lock, then used over the network | **Closed** | **Closed** | **Closed** |
| Quick erasure (destroy the key slots) | Possible | Possible | Possible |

- **The password stays** as an own key slot in all modes, and is needed for `homelab-data unlock` and `enroll`.
- **No silent fallback.** If the chip does not give the key, the data stays closed, the web access stays off, and the
  server page says so. Nothing switches to a weaker mode.
- **An emergency lock survives restarts.** The lock first writes a flag to the system disk. As long as it exists, no start
  opens the data. Only `homelab-data unlock` with the password removes it.
- A start ends all old web sessions **before** the web access comes back. If that fails, the web access stays off.
- The key is **not bound to the state of the firmware** (no PCRs). The system disk is not encrypted, so a thief with the
  whole machine could change the system anyway. Binding it would only lock out the owner after an update.

If the lock cannot close the data because a program still holds it, it removes the key from the memory and replaces
the device with one that only returns errors. If even that fails, it switches the server off.

## Consequences

- Good: after a power cut everything runs again without anybody.
- Bad: **whoever has the whole machine gets the data**, with some knowledge. That is the accepted risk.
- Bad: this also applies after an emergency lock. The flag stops the server, not a person who holds the machine or has
  root rights: they can delete it. If that is the concern, change to `password` and run `homelab-data enroll`, which
  removes the key from the chip.
- Bad: if the mainboard breaks, the key in it is gone. The password or the copy of the backup is needed then.
- Not a statement about legal requirements. Whether the measures are enough for the data stored here is a question for
  the person responsible.

## Pros and cons of the other options

### 3. Password after every start

- Good: also protects a stolen machine. Bad: every power cut becomes an outage of hours or days.

### 4. No encryption

- Bad: a disk that fails cannot be erased any more before it goes back to the seller, and there is no emergency lock.

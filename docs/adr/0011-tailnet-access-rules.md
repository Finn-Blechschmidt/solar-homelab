# 0011: Access rules for the tailnet

- **Status:** accepted (to be verified on site)
- **Date:** 2026-12-28

## Context and problem statement

[ADR 0003](0003-network-guest-lan-and-tailscale.md) puts both servers into the router's guest
network and uses Tailscale for remote access. It does not say who may reach what. This matters,
because the host firewall trusts everything that arrives on `tailscale0`: without access rules,
every device in the tailnet reaches every port on both servers.

The VPN built into the router was considered again. It leads into the home network, and according
to user reports it does not reach the guest network. Port forwarding is not available there.

## Decision drivers

- Sensitive documents are stored on the servers
- A lost device or a stolen password must not be enough to reach the data
- One administrator, a few users without technical knowledge, no recurring cost

## Considered options

1. **Tailscale with least-privilege rules, own SSH keys and Tailnet Lock**
2. Tailscale with its default rules
3. Tailscale SSH instead of own SSH keys
4. A small firewall router between the home network and the servers, using the router's VPN

## Decision

Chosen option: **1**.

| Topic | Rule |
|---|---|
| Accounts | One account per person, never shared, with a second factor at the identity provider |
| Rules | Deny by default, see [`policy.example.hujson`](../../tailscale/policy.example.hujson) |
| Users | Web applications only, no SSH |
| Administrator | SSH and web applications |
| Servers | Tagged devices; they reach each other only for jobs and backups, never a user's device |
| New devices | Tailnet Lock: a new device works only after a trusted device has signed it |
| Expiry | User devices sign in again every 30 days; tagged servers do not expire |
| Shell access | OpenSSH with keys. Tailscale SSH stays off |
| Connection | Servers use a cable on the LAN guest port, the guest Wi-Fi is switched off |

Tailnet Lock and Tailscale's device approval exclude each other. Tailnet Lock is preferred: with it,
Tailscale itself cannot add a device either.

## Consequences

- Good: no open port and no extra hardware. A user's stolen device reaches a login page, not a shell.
- Good: a compromised worker reaches only the job API.
- Bad: remote access depends on an external service. On site, SSH with the key still works from the
  guest network.
- Bad: if all disablement secrets of Tailnet Lock are lost, the tailnet has to be created again.
- Bad: the free plan is for non-commercial use only. Check that this fits before going live;
  option 4 is the fallback.
- Bad: with HTTPS certificates for the tailnet, the machine names and the tailnet's DNS name become
  public. The names must not identify anyone.
- **The network is only the first barrier.** It does not replace the following, which are still open:
  - a login with a second factor in front of the web applications
  - an SSH key that needs a fingerprint or PIN for every login
  - host firewall rules on `tailscale0` for single ports instead of trusting the interface
  - encryption of the data and of the backup copies

## Pros and cons of the options

### 2. Default rules

- Good: nothing to configure. Bad: broader access than needed.

### 3. Tailscale SSH

- Good: can ask for a new sign-in before a connection. Bad: the account at the identity provider alone
  would then decide about a shell; own keys keep two independent barriers.

### 4. Firewall router

- Good: no external service, the router's VPN can be used. Bad: extra hardware to buy and maintain.

## Update 2026-12-28

| Open point | Solution |
|---|---|
| Login for the web applications | [ADR 0012](0012-login-read-confirmation-and-lock.md) |
| SSH key with fingerprint or PIN | `ssh_hardening_require_verification`, off until a suitable key has been tried out |
| Firewall rules on `tailscale0` | Only SSH is open. Web traffic goes through `tailscale serve` |
| Encryption of data and copies | [ADR 0013](0013-encryption-at-rest.md) |

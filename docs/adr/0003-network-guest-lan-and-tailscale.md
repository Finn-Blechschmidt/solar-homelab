# 0003: Network – router guest LAN plus Tailscale (variant A)

- **Status:** accepted (working assumption, to be verified on site)
- **Date:** 2026-11-21

## Context and problem statement

The servers are installed in a family home that shares its network with other people's
devices. A compromised server must not reach the home network, and the home network should
not depend on the servers. Remote access is needed without opening ports.

## Decision drivers

- Isolation from the home network
- No port forwarding on the router
- No recurring cost, little extra hardware
- Simple enough for non-experts on site to keep running

## Considered options

- **A:** Both servers on the router's guest LAN port, remote access via Tailscale
- **B:** Second router in front of the servers (own subnet/VLAN), WireGuard or Tailscale
- **C:** Servers in the home network, host firewalls only

## Decision

Chosen option: **A**. Servers connect to the guest LAN port (via a small switch if both
need a port). Admin access and inter-node traffic use Tailscale (free Personal plan).
No port forwarding. Server addresses are fixed on the hosts themselves
(`network_mode: static`), not assumed from the router.

## Consequences

- Good: no extra hardware; strong isolation by the router; no inbound exposure.
- Bad / to verify on site:
  - Guest-LAN devices may not be able to reach each other (needed for Wake-on-LAN and
    local traffic). Fallback: Tailscale between the nodes, but a powered-off node cannot
    receive WoL over Tailscale; see [open questions](../open-questions.md).
  - The mini PC cannot reach the home network, including a PV inverter
    ([ADR 0009](0009-pv-data-access.md)).
  - Depends on the router model offering a LAN guest port.
- Tailscale's Personal plan is free for non-commercial use with a limited number of users
  (verify current limits on the pricing page).

## Pros and cons of the options

### B: Second router

- Good: full control (VLANs, WireGuard), independent of the ISP router.
- Bad: extra hardware and complexity at a site without an admin. Kept as the alternative
  if A fails the on-site tests.

### C: Home network

- Good: simplest. Bad: no isolation; rejected.

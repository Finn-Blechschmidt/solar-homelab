# firewall

Default-drop inbound filter in its own nftables table (`inet homelab`).

- Trusted: loopback, established traffic, everything on `tailscale0`.
- Open on the LAN: only `firewall_lan_tcp_ports` / `firewall_lan_udp_ports` (SSH by default).

## Docker interaction

Docker publishes container ports through its own iptables/nftables rules in the
*forward/NAT* path, which bypass this `input` chain. Therefore:

- Publish container ports only on `127.0.0.1` or on the Tailscale address,
  never on `0.0.0.0` (see `compose/minipc/compose.yml`).
- The table is replaced with `delete table` + recreate, never `flush ruleset`,
  so Docker's tables survive a reload.

# firewall

Default-drop inbound filter in its own nftables table (`inet homelab`).

- Trusted: loopback and established traffic.
- Open on `tailscale0`: only `firewall_tailscale_tcp_ports` (SSH by default).
- Open for containers of one bridge: `firewall_container_ports`, e.g. the guard for the proxy.
- Open on the network card of the LAN: only `firewall_lan_tcp_ports` / `firewall_lan_udp_ports` (SSH by default).
  Containers are not part of the LAN: they cannot reach SSH of the host.
- `firewall_containers_to_tailnet: false`: containers cannot use the host as a way into the tailnet. The other
  direction, `tailscale serve`, does not pass this filter.
- `firewall_isolated_bridges`: containers on these bridges reach only the host. Docker's `internal` networks cannot be
  used there, because they publish no ports.

## Docker interaction

Docker publishes container ports through its own iptables/nftables rules in the
*forward/NAT* path, which bypass this `input` chain. Therefore:

- Publish container ports only on `127.0.0.1`, never on `0.0.0.0` or the Tailscale address. What the
  tailnet needs is published with `tailscale serve` (role `encrypted_data`).
- The table is replaced with `delete table` + recreate, never `flush ruleset`,
  so Docker's tables survive a reload.

## Tailscale interaction

`tailscaled` accepts the ports of `tailscale serve` itself. These packets never reach the `input` chain, so a
rule here can neither allow nor block them. Access rules of the tailnet do.

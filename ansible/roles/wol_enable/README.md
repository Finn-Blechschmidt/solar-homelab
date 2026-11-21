# wol_enable

Makes the GPU server's NIC accept Wake-on-LAN magic packets after every boot (counterpart to
the `wol` role on the mini PC, which *sends* the packet).

This is only the OS half. Wake-on-LAN from a fully powered-off state (S5) must also be enabled
in the mainboard BIOS/UEFI (names: "Wake on LAN", "Power On By PCI-E", "ErP/EuP off") and
depends on the board; whether it works is open question 1. Check after a shutdown:

```bash
ethtool <nic> | grep -i wake      # "Wake-on: g" means magic packet is enabled
```

The role is inert until `wol_enable_nic_mac` is set.

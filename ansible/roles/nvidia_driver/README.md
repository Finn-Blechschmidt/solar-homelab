# nvidia_driver

**Status: placeholder (phase 3).** Installs the NVIDIA kernel driver on the GPU server (RTX 4070 Ti, Ada Lovelace).

Setting `nvidia_driver_enabled: true` fails on purpose until the role is implemented. The hardware
of the GPU server is not final yet, so nothing here has been tested.

## Design notes (verified 2026-11-21)

- Debian 13 ships `nvidia-driver` 550.163.01 in the `non-free` component
  (`trixie-backports` carries the same upstream branch). Ada Lovelace cards are supported.
- Needs `non-free` and `non-free-firmware` in the apt sources and matching kernel headers.
- `nouveau` must be blacklisted (the Debian package does this); a reboot is required after install.
- **Secure Boot:** with Secure Boot enabled the DKMS module must be signed (MOK enrolment is
  interactive). Simplest: disable Secure Boot on the headless GPU server.
- Verify with `nvidia-smi`; make the role report the driver version.

## TODO

- [ ] Enable `non-free` / `non-free-firmware` components idempotently
- [ ] Install `linux-headers-amd64` and the driver package, blacklist nouveau
- [ ] Reboot handler, then assert `nvidia-smi` works
- [ ] Decide: stock Debian driver vs. NVIDIA's own repository (newer CUDA)

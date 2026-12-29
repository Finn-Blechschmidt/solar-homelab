# Open questions

Items that need an answer from the maintainer or a check on site. Not decided here.

| # | Question | Affects | Status |
|---|---|---|---|
| 1 | Which hardware does the GPU server use? Can its mainboard Wake-on-LAN from a fully powered-off state (S5)? | Phase 3, [ADR 0002](adr/0002-two-server-architecture.md) | open |
| 2 | Which PV inverter and electricity meter? Local API (Modbus/SunSpec), cloud API, or optical meter interface? | [ADR 0009](adr/0009-pv-data-access.md), M5 | open |
| 3 | In the guest LAN, can two devices on the same switch reach each other? Does the Wake-on-LAN packet arrive? Can guest Wi-Fi and guest LAN devices reach each other? | [ADR 0003](adr/0003-network-guest-lan-and-tailscale.md) | open, test on site |
| 4 | Can a fixed address (outside the router's DHCP pool) be used in the guest network? Which address range does it use? | [ADR 0003](adr/0003-network-guest-lan-and-tailscale.md) | open, test on site |
| 5 | Standby (suspend) instead of full shutdown for the GPU server? Faster wake-up, but often unreliable with NVIDIA. | [ADR 0002](adr/0002-two-server-architecture.md) | open |
| 6 | Which LLM for the morning briefing (English, about 1,300–1,500 words)? | Phase 3 | open |
| 7 | Which router model is installed at the site, and does it have a LAN guest port? | [ADR 0003](adr/0003-network-guest-lan-and-tailscale.md) | open |
| 8 | External backup disk: model and storage location. | [ADR 0016](adr/0016-backup-to-a-nas-at-a-second-place.md) | answered: not needed, a NAS at a second place takes the copies |
| 9 | Monitoring: accept the proposal (Healthchecks.io + local alert helper)? | [ADR 0017](adr/0017-monitoring.md) | answered: no, a status file for the server page and the briefing |
| 10 | Debian 13 on the Futro: any hardware problems? Fall back to Debian 12 if so. | [ADR 0004](adr/0004-debian-and-ansible.md) | open, test in phase 2 |
| 11 | LLM server backend: Ollama or llama.cpp server? (see `ansible/roles/llm_server/README.md`) | Phase 3, ADR to follow | open |
| 12 | GPU server: Secure Boot on or off (NVIDIA DKMS modules need signing)? | `nvidia_driver` role | open |
| 13 | Does the LAN guest port stay a guest port when the guest Wi-Fi is off? Does the guest network allow outgoing UDP? | [ADR 0011](adr/0011-tailnet-access-rules.md) | open, test on site |
| 14 | Does the intended use fit Tailscale's free plan (non-commercial use only)? | [ADR 0011](adr/0011-tailnet-access-rules.md) | open, before go-live |
| 15 | Does an SSH key in the laptop's security chip work together with `ssh_hardening_require_verification`? | [remote-access](runbooks/remote-access.md) | open, before go-live |
| 16 | Do passkeys on the phones of all users work with the tailnet address, also after a restore? | [ADR 0012](adr/0012-login-read-confirmation-and-lock.md) | open, during setup |
| 17 | Which model is the NAS, and which DSM version runs on it? This decides about security updates, Container Manager and snapshots. | [nas-setup](runbooks/nas-setup.md) | open |
| 18 | The NAS was used before: is anything on it that somebody still needs, and are the disks healthy? | [nas-setup](runbooks/nas-setup.md#1-a-nas-that-was-used-before) | open, before anything is changed on it |
| 19 | Does the NAS switch itself on after a power cut that happens while it is off? Do the rights of the folder work with the store? How fast is the upload at the first place? | [nas-setup](runbooks/nas-setup.md) | open, during setup |
| 20 | Complete restore from the NAS onto the real mini PC, including passkeys. | [restore](runbooks/restore.md) | open, before important documents are stored |
| 21 | Does the Futro have a TPM 2.0 that `systemd-cryptenroll` can use? Without one, the key file is the alternative. | [ADR 0015](adr/0015-data-opens-itself.md) | open, before the data is set up |

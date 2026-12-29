# Runbook: set up the Futro mini PC (`minipc`)

Goal: a hardened Debian 13 host that Ansible can manage. Do this once on the bench;
the machine moves to the target site afterwards. Expected time: 1 h hands-on plus
an overnight memory test.

**You need:** the Futro with its power supply, a monitor (DisplayPort, use an adapter if
your monitor has HDMI/VGA), USB keyboard, a USB stick (≥ 2 GB), a wired network connection,
your SSH public key.

## 1. Inspect the hardware

1. Boot into the BIOS/UEFI setup (usually `F2` or `Del` during the Fujitsu logo).
2. Check and note:

   | Item | Expected | If not |
   |---|---|---|
   | BIOS password | not set by the previous owner (or known to you) | Reset per Fujitsu docs before continuing; without it you cannot change boot settings |
   | Memory | 16 GB detected | Re-seat the module; if only 8 GB show up, test each module separately (vendor spec says max 8 GB) |
   | SSD | 256 GB SATA detected | Re-seat cable/drive |

3. Set a BIOS administrator password and store it in the password manager.
4. Switch on the security chip (names vary: "TPM", "Security Chip", "PTT"). It opens the encrypted data after a start
   ([ADR 0015](../adr/0015-data-opens-itself.md)). Do this **before** the installation and do not reset the chip later,
   otherwise its key is gone and the password is needed. No such setting: note it, there is a mode without the chip.

## 2. Power and Wake-on-LAN settings

In the BIOS:

- **Power on after AC loss:** enable (names vary: "After Power Failure: Power On", "Restore on AC Power Loss"). The host must come back by itself after a power outage.
- **Wake on LAN:** enable (only relevant if the mini PC is ever woken itself; the main use of WoL is for the GPU server).
- Boot order: USB first for the install, then SSD.

## 3. Memory test (overnight)

1. Download Memtest86+ from <https://memtest.org> and write it to the USB stick
   (e.g. with Balena Etcher). Verify the download with the checksum on the site.
2. Boot the Futro from the stick and let at least **4 passes** run overnight.
3. Any error means: do not use this RAM. Swap or retest modules individually.

## 4. Disk health

Boot any Linux live system (or do this after step 5) and run:

```bash
sudo smartctl -a /dev/sda
```

Note `Reallocated_Sector_Ct`, `Current_Pending_Sector`, `Power_On_Hours` and the wear
indicator. Non-zero reallocated/pending sectors on a new budget SSD are a reason to return it.

## 5. Install Debian 13 (minimal)

1. Download the **amd64 netinst** image from <https://www.debian.org/distrib/netinst>
   and write it to the USB stick. Verify the SHA256 checksum.
2. Boot from the stick, choose *Install* (text mode is fine).
3. Language and keyboard as you like. Hostname: `minipc`. Domain: leave empty.
4. Create the **root** password (store it in the password manager; root SSH login will be disabled later)
   and a regular user named `ops` (or your `admin_user` value).
5. Partitioning: *Manual*, with a new GPT partition table. **No swap**, it could contain parts of the
   encrypted data.

   | Partition | Size | Use as |
   |---|---|---|
   | EFI system partition | 512 MB | EFI system partition |
   | System | 40 GB | ext4, mounted at `/` |
   | Data | the rest | *do not use*, name `homelab-data` |

   Confirm that you want to continue without swap.
6. Mirror: any nearby `deb.debian.org` mirror.
7. Software selection: **untick** every desktop environment. Keep only
   *SSH server* and *standard system utilities*.
8. Install GRUB to the SSD. Reboot, remove the stick.
9. Keep DHCP (the installer default). **Do not enter a fixed address now**: it is
   configured later by Ansible (`network_mode: static`) for the target site.

## 6. First login and key

From your laptop, with the address shown on the Futro's console (`ip -br a`):

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub ops@<address>
ssh ops@<address>        # must work without a password prompt
```

The data partition must have its name and no swap may be active:

```bash
lsblk -o NAME,SIZE,PARTLABEL,MOUNTPOINTS; cat /proc/swaps
sudo sfdisk --part-label /dev/sda 3 homelab-data     # only if the name is missing, check the number first
```

Check the CPU flags (expected: no AVX, which is the reason for the image checks in
[`hardware.md`](../hardware.md)):

```bash
grep -c avx /proc/cpuinfo   # expect 0
```

## 7. First Ansible run

```bash
# once, from the repository root
cp ansible/inventory/hosts.example.yml ansible/inventory/hosts.yml
cp ansible/inventory/group_vars/all/local.yml.example ansible/inventory/group_vars/all/local.yml
cp ansible/inventory/host_vars/minipc/local.yml.example ansible/inventory/host_vars/minipc/local.yml
```

Edit the three copies (all gitignored):

- `hosts.yml`: set `ansible_host` of `minipc` to the address from step 6.
- `group_vars/all/local.yml`: add your SSH public key to `admin_ssh_public_keys`. Leave
  `tailscale_authkey` empty for now if you have no key yet.
- `host_vars/minipc/local.yml`: **delete the static-network block** for now so the host
  stays on DHCP (`network_mode: dhcp`). Set `encrypted_data_device`. Leave the values of the guard on `CHANGE_ME` for
  now, its role is skipped until then.

Dry run, then the real run:

```bash
ansible-playbook ansible/playbooks/minipc.yml --limit minipc --check --diff
ansible-playbook ansible/playbooks/minipc.yml --limit minipc
ansible-playbook ansible/playbooks/minipc.yml --limit minipc   # expect changed=0
```

The first run reports that the encrypted data is not set up yet and leaves Docker switched off. Continue with
"Encrypted data" in [lock-and-unlock](lock-and-unlock.md), then run the playbook again.

Open a **second terminal** with an SSH session before the first real run, so a mistake in
SSH or firewall configuration cannot lock you out.

Is the security chip there? If this lists nothing, set `encrypted_data_unlock: keyfile` before you set up the data:

```bash
ssh ops@minipc sudo systemd-cryptenroll --tpm2-device=list
```

## 8. Verify

```bash
ssh ops@minipc 'sudo nft list table inet homelab && systemctl is-active docker chrony nftables'
ssh -o PreferredAuthentications=password ops@minipc   # must be refused
ssh root@minipc                                       # must be refused
```

## 9. Before moving to the target site

- [ ] Set `network_mode: static` and real values in `host_vars/minipc/local.yml` (see the
      site's guest-network range, [open questions](../open-questions.md) 3 and 4).
- [ ] Join Tailscale ([remote-access](remote-access.md)) and confirm you can reach the host over the tailnet.
- [ ] Finish [lock-and-unlock](lock-and-unlock.md), including the checks at its end.
- [ ] Unplug and plug the power: the host must boot by itself, and all applications must work again without anybody
      doing anything.
- [ ] Lock on the server page, then unlock from another network with the password.
- [ ] `sudo homelab-status` reports no problem that you cannot explain.
- [ ] Sign in to an application: the message of the bot arrives.

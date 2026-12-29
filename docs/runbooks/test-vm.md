# Runbook: Debian 13 test VM on the laptop

Playbooks are tested against a throw-away Debian 13 VM before they touch the real mini PC.
The laptop is Apple Silicon, so the VM is **arm64**; it verifies that the roles are correct
and idempotent, but it cannot show AVX-related problems (those need the real Futro).

## What the VM cannot test

| Area | Why | Where it is tested |
|---|---|---|
| AVX-dependent images | different CPU architecture | on the Futro |
| Static network on the real NIC name | VM NIC differs | on the Futro / on site |
| Wake-on-LAN across the guest LAN | no physical LAN | on site |
| Tailscale join | needs a real auth key | when the key exists |
| Security chip | the VM has none. A simulated one works, see below | on the Futro |

## Prerequisites

```bash
brew install qemu ansible-core
```

[`scripts/test-vm.sh`](../../scripts/test-vm.sh) uses QEMU with the macOS hypervisor
framework and the official Debian cloud image plus cloud-init, so no interactive
installation is needed. All VM files live outside the repository in
`~/.cache/solar-homelab/test-vm` (override with `VM_DIR`).

## Create and boot

```bash
scripts/test-vm.sh create     # downloads ~340 MB, verifies the SHA512 checksum
scripts/test-vm.sh start      # SSH on 127.0.0.1:2222, user ops, key-only
scripts/test-vm.sh ssh        # shell in the VM
```

## Point Ansible at the VM

```bash
scripts/test-vm.sh inventory > ansible/inventory/hosts.yml     # gitignored
```

In `ansible/inventory/group_vars/all/local.yml` (gitignored) set `admin_ssh_public_keys` to the
content of `~/.cache/solar-homelab/test-vm/test_key.pub`, and leave `tailscale_authkey` empty. In
`host_vars/minipc/local.yml` set `network_mode: dhcp` and two random values for the keys of the guard.

## Test procedure

```bash
ansible-playbook ansible/playbooks/minipc.yml           # first run, changes expected
ansible-playbook ansible/playbooks/minipc.yml           # must report changed=0
ansible-playbook ansible/playbooks/minipc.yml --check --diff   # must report changed=0
```

A `--check` run on a *fresh* image fails at the first package install because the apt cache
is still empty; that is expected. The real Futro has a populated cache after installation.

Afterwards verify on the VM:

```bash
scripts/test-vm.sh ssh 'sudo sshd -T | grep -E "permitrootlogin|passwordauthentication"; sudo nft list table inet homelab; systemctl list-timers | grep homelab; sudo homelab-status'
```

## Encrypted data and lock

The VM has a second, empty disk. Set `encrypted_data_device: /dev/disk/by-id/virtio-homelab-data`, run the
playbook, then `scripts/test-vm.sh ssh -t sudo homelab-data init` and the playbook again. Use a password that
is not used anywhere else. Without a security chip, set `encrypted_data_unlock` to `keyfile` or `password`.

To test `tpm`, simulate a chip inside the VM (`apt install swtpm`). It needs the kernel module `tpm_vtpm_proxy`, and to
survive a restart it needs a unit that starts before `homelab-data.service`:

```bash
sudo modprobe tpm_vtpm_proxy && sudo mkdir -p /var/lib/swtpm-test
sudo swtpm chardev --vtpm-proxy --tpm2 --tpmstate dir=/var/lib/swtpm-test --flags startup-clear
```

| Try | Expected |
|---|---|
| Restart, and a hard stop of the VM | The data is open, the containers run |
| `homelab-data lock`, restart | Still locked, Docker is off |
| `homelab-data unlock`, wrong password | Still locked |
| `homelab-data unlock` | Everything runs, the sessions in the databases are gone |
| Delete the state of the simulated chip, restart | "could not be opened automatically", the web access stays off |

The backup test needs Docker and restic, which the playbook installs:

```bash
tar cf - scripts/tests ansible/roles/postgres_backup/files compose/minipc/postgres \
  | scripts/test-vm.sh ssh 'mkdir -p test && tar xf - -C test'
scripts/test-vm.sh ssh 'cd test && sudo scripts/tests/test_backup.sh'
```

## Reset

```bash
scripts/test-vm.sh stop
scripts/test-vm.sh reset      # removes both disks; `create` + `start` gives a fresh VM
```

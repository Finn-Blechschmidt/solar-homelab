#!/usr/bin/env bash
# Manage a throw-away Debian 13 (arm64) test VM for the Ansible roles.
# Requires macOS on Apple Silicon with `brew install qemu`; uses the official
# Debian cloud image and cloud-init, so no interactive installation is needed.
#
#   scripts/test-vm.sh create   # download + verify image, build seed and overlay disk
#   scripts/test-vm.sh start    # boot; SSH on 127.0.0.1:2222 (user ops)
#   scripts/test-vm.sh ssh      # open a shell in the VM
#   scripts/test-vm.sh stop     # power off
#   scripts/test-vm.sh reset    # delete both disks and the seed (keeps the image)
#   scripts/test-vm.sh inventory   # print a matching Ansible inventory
#
# Everything lives outside the repository in $VM_DIR (default ~/.cache/solar-homelab/test-vm).
set -euo pipefail

VM_DIR="${VM_DIR:-$HOME/.cache/solar-homelab/test-vm}"
IMAGE_URL="${IMAGE_URL:-https://cdimage.debian.org/images/cloud/trixie/latest}"
IMAGE_NAME="debian-13-genericcloud-arm64.qcow2"
SSH_PORT="${SSH_PORT:-2222}"
FIRMWARE="${FIRMWARE:-/opt/homebrew/share/qemu/edk2-aarch64-code.fd}"

ssh_opts=(-i "$VM_DIR/test_key" -p "$SSH_PORT" -o "UserKnownHostsFile=$VM_DIR/known_hosts"
  -o StrictHostKeyChecking=no -o BatchMode=yes)

create() {
  mkdir -p "$VM_DIR/dl"
  if [[ ! -f "$VM_DIR/dl/$IMAGE_NAME" ]]; then
    curl -fsSL -o "$VM_DIR/dl/$IMAGE_NAME" "$IMAGE_URL/$IMAGE_NAME"
    curl -fsSL -o "$VM_DIR/dl/SHA512SUMS" "$IMAGE_URL/SHA512SUMS"
    (cd "$VM_DIR/dl" && grep " $IMAGE_NAME\$" SHA512SUMS | shasum -a 512 -c -)
  fi

  [[ -f "$VM_DIR/test_key" ]] ||
    ssh-keygen -q -t ed25519 -N '' -C 'vm-test@example.com' -f "$VM_DIR/test_key"

  rm -rf "$VM_DIR/seed" "$VM_DIR/seed.iso"
  mkdir -p "$VM_DIR/seed"
  cat >"$VM_DIR/seed/user-data" <<EOF
#cloud-config
hostname: minipc
users:
  - name: ops
    groups: sudo
    shell: /bin/bash
    sudo: ALL=(ALL) NOPASSWD:ALL
    lock_passwd: true
    ssh_authorized_keys:
      - $(cat "$VM_DIR/test_key.pub")
ssh_pwauth: false
EOF
  printf 'instance-id: minipc-test-%s\nlocal-hostname: minipc\n' "$(date +%s)" >"$VM_DIR/seed/meta-data"
  hdiutil makehybrid -quiet -iso -joliet -default-volume-name cidata -o "$VM_DIR/seed.iso" "$VM_DIR/seed"

  rm -f "$VM_DIR/disk.qcow2"
  qemu-img create -q -f qcow2 -b "dl/$IMAGE_NAME" -F qcow2 "$VM_DIR/disk.qcow2" 10G
  # Empty second disk for the encrypted data area (role encrypted_data)
  rm -f "$VM_DIR/data.qcow2"
  qemu-img create -q -f qcow2 "$VM_DIR/data.qcow2" 8G
  dd if=/dev/zero of="$VM_DIR/vars.fd" bs=1m count=64 2>/dev/null
  echo "VM created in $VM_DIR. Next: $0 start"
}

start() {
  qemu-system-aarch64 -M virt -accel hvf -cpu host -smp 2 -m 2048 \
    -drive "if=pflash,format=raw,readonly=on,file=$FIRMWARE" \
    -drive "if=pflash,format=raw,file=$VM_DIR/vars.fd" \
    -drive "if=virtio,format=qcow2,file=$VM_DIR/disk.qcow2" \
    -drive "if=virtio,format=raw,media=cdrom,readonly=on,file=$VM_DIR/seed.iso" \
    -drive "if=none,id=data,format=qcow2,file=$VM_DIR/data.qcow2" -device virtio-blk-pci,drive=data,serial=homelab-data \
    -netdev "user,id=n0,hostfwd=tcp:127.0.0.1:${SSH_PORT}-:22" -device virtio-net-pci,netdev=n0 \
    -display none -serial "file:$VM_DIR/console.log" -daemonize -pidfile "$VM_DIR/qemu.pid"
  echo "Booting; waiting for SSH on 127.0.0.1:$SSH_PORT ..."
  for _ in $(seq 1 60); do
    if ssh "${ssh_opts[@]}" -o ConnectTimeout=3 ops@127.0.0.1 true 2>/dev/null; then
      echo "VM is up."
      return 0
    fi
    sleep 5
  done
  echo "VM did not become reachable; see $VM_DIR/console.log" >&2
  return 1
}

stop() {
  if [[ -f "$VM_DIR/qemu.pid" ]]; then
    kill "$(cat "$VM_DIR/qemu.pid")" 2>/dev/null || true
    rm -f "$VM_DIR/qemu.pid"
  fi
}

inventory() {
  cat <<EOF
---
all:
  children:
    controllers:
      hosts:
        minipc:
          ansible_host: 127.0.0.1
          ansible_port: $SSH_PORT
    gpu_nodes:
      hosts: {}
  vars:
    ansible_user: ops
    ansible_ssh_private_key_file: $VM_DIR/test_key
    ansible_ssh_common_args: "-o StrictHostKeyChecking=no -o UserKnownHostsFile=$VM_DIR/known_hosts"
EOF
}

case "${1:-}" in
  create) create ;;
  start) start ;;
  ssh) shift && exec ssh "${ssh_opts[@]}" ops@127.0.0.1 "$@" ;;
  stop) stop ;;
  reset) stop && rm -f "$VM_DIR/disk.qcow2" "$VM_DIR/data.qcow2" "$VM_DIR/seed.iso" "$VM_DIR/vars.fd" && rm -rf "$VM_DIR/seed" ;;
  inventory) inventory ;;
  *)
    echo "usage: $0 {create|start|ssh|stop|reset|inventory}" >&2
    exit 2
    ;;
esac

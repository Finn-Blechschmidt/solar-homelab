# Runbook: remote access with Tailscale

Goal: users reach the web applications from anywhere, the administrator also gets a shell, nobody
else reaches anything. Rules and reasons: [ADR 0011](../adr/0011-tailnet-access-rules.md).

Not tried out yet. Correct this page during the first setup.

## 1. Before you start

- [ ] The free plan is for non-commercial use only. Check that this fits your use.
- [ ] Every person has an own account at an identity provider (e.g. Google, Apple, Microsoft)
      with a second factor switched on. Tailscale uses that sign-in.
- [ ] The router runs its newest firmware.

## 2. Router

1. Switch on guest access for the LAN port (LAN 4 on many models).
2. Connect that port to a small switch and both servers to the switch.
3. Switch off the guest Wi-Fi. If the LAN guest port then stops being a guest port, leave the Wi-Fi on
   with a new, long password that nobody else gets.

Check from a laptop on that switch:

| Check | Expected |
|---|---|
| Open the router's page and a device in the home network | Not reachable |
| `ping` between the two servers | Works |
| Wake the GPU server with `wake-gpu-server` | It starts |
| `tailscale netcheck` on a server | Reports `UDP: true` |

Without UDP, Tailscale still works through its relays, but slower. Look for a setting that restricts
guests to browsing and e-mail.

## 3. Tailnet

1. Sign in at <https://login.tailscale.com> with the administrator's account.
2. Copy `tailscale/policy.example.hujson` to `tailscale/policy.hujson` (gitignored), fill in the accounts and
   paste it under *Access controls*. Do this **before** adding devices.
3. Under *Device management*, set the key expiry to 30 days and leave device approval off (it cannot be
   combined with Tailnet Lock).
4. Switch on user approval, then invite the users as *Member*.
5. Under *DNS*, switch on MagicDNS and HTTPS certificates. The names of the machines and of the tailnet then
   become public in the certificate logs, so choose names that identify nobody. **Do not change them later**:
   passkeys belong to the address.

## 4. Servers

For each server, create an auth key: one-off, short expiry, with the tag `tag:controller` (minipc) or
`tag:worker` (gpu-server). Put it into the gitignored `local.yml` and run the playbook:

```bash
ansible-playbook ansible/playbooks/minipc.yml --limit minipc --tags tailscale
```

Remove the key from `local.yml` afterwards. The machine list must show the tag and *Expiry disabled*.

## 5. Devices of the users

Install the app, sign in with the own account, done. Switch on the screen lock and disk encryption of
the device: whoever unlocks it is already inside the VPN.

## 6. SSH key that needs a fingerprint

An SSH key in a file works for everybody who copies it, and SSH is the way to root rights. A key in a security chip
cannot be copied and needs a fingerprint or PIN every time. It is off during the first setup. Until it is on, the server
page and the briefing name it as a problem.

**Two keys are necessary**, on different devices. If the only one is lost, you need a monitor and a keyboard at the
machine.

On a Mac with Touch ID. The commands are from the manual of macOS, **not tried out yet**:

```bash
sc_auth create-ctk-identity -l homelab -k p-256-ne -t bio
cd ~/.ssh && ssh-keygen -w /usr/lib/ssh-keychain.dylib -K -N ""      # writes a reference to the key, not the key
ssh -o SecurityKeyProvider=/usr/lib/ssh-keychain.dylib -i <written file> ops@minipc
```

With a USB security key (FIDO2) that has a PIN or a fingerprint reader:

```bash
ssh-keygen -t ed25519-sk -O verify-required -f ~/.ssh/id_homelab_usb
```

1. Add both public keys to `admin_ssh_public_keys` **in addition** to the old one and run the playbook.
2. Try them without a risk: start a second, strict SSH server that listens inside the host only. The normal one
   keeps accepting the old key.

   ```bash
   ssh ops@minipc "sudo systemd-run --unit=ssh-test /usr/sbin/sshd -D -e -p 2222 -o ListenAddress=127.0.0.1 \
     -o PubkeyAuthOptions=verify-required -o 'PubkeyAcceptedAlgorithms=sk-*' -o PidFile=none"
   ssh -J ops@minipc -p 2222 -i <new key> ops@localhost     # has to work with both new keys
   ssh -J ops@minipc -p 2222 -i <old key> -o IdentitiesOnly=yes ops@localhost     # has to be refused
   ssh ops@minipc sudo systemctl stop ssh-test
   ```

   For the key of the Mac, add `-o SecurityKeyProvider=/usr/lib/ssh-keychain.dylib` as above.
3. Only if both work: set `ssh_hardening_require_verification: true` in `local.yml`, keep one session open and run the
   playbook. From now on the server refuses ordinary keys. Test in a second terminal before you close the first one.
4. Remove the old key from `admin_ssh_public_keys` and run the playbook again.

Ansible signs in with the same key, so every run asks for a fingerprint.

## 7. Tailnet Lock

Do this last, when all devices are listed. At least two signing devices are required.

1. Choose two devices of trusted people, not the servers: the signing key is stored on the device.
2. Start it under *Device management* and run the displayed `tailscale lock init` command on one of them.
3. The command prints ten disablement secrets **once**. Store them in the password manager and on paper.
4. Check with `tailscale lock status` on every computer.

From now on a new device needs a signature: `tailscale lock sign <node key> <lock key>`, the admin
console shows the full command.

## 8. Verify

| From | Try | Expected |
|---|---|---|
| Administrator's laptop, mobile network | `ssh ops@minipc` | Works |
| User's device, mobile network | Server page | A number to confirm in a browser that already works |
| User's device, confirmed browser | Web application | The login |
| User's device | `ssh ops@minipc` | Times out |
| Any device, Tailscale switched off | Web application and SSH | Not reachable |

## Lost or stolen device

1. Remove the device in the machine list.
2. Change the password at the identity provider and end all sessions there.
3. Remove its browsers on the server page. Lock and unlock the server, this ends all web sessions. Delete the passkeys
   of the device in Pocket ID ([lock-and-unlock](lock-and-unlock.md)).
4. If it was the administrator's laptop: replace its key in `admin_ssh_public_keys` and run the playbooks
   from another computer (they write exactly the listed keys). Replace the secrets stored on the laptop.
5. If it was a signing device: remove its lock key with `tailscale lock remove`.

## Tailscale is down or the account is lost

Connect a laptop to the switch of the servers and use SSH with the key and the local address. This
works without Tailscale.

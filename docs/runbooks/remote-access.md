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

## 6. Tailnet Lock

Do this last, when all devices are listed. At least two signing devices are required.

1. Choose two devices of trusted people, not the servers: the signing key is stored on the device.
2. Start it under *Device management* and run the displayed `tailscale lock init` command on one of them.
3. The command prints ten disablement secrets **once**. Store them in the password manager and on paper.
4. Check with `tailscale lock status` on every computer.

From now on a new device needs a signature: `tailscale lock sign <node key> <lock key>`, the admin
console shows the full command.

## 7. Verify

| From | Try | Expected |
|---|---|---|
| Administrator's laptop, mobile network | `ssh ops@minipc` | Works |
| User's device, mobile network | Web application | Login page |
| User's device | `ssh ops@minipc` | Times out |
| Any device, Tailscale switched off | Web application and SSH | Not reachable |

## Lost or stolen device

1. Remove the device in the machine list.
2. Change the password at the identity provider and end all sessions there.
3. End the sessions in the web applications.
4. If it was the administrator's laptop: replace its key in `admin_ssh_public_keys` and run the playbooks
   from another computer (they write exactly the listed keys). Replace the secrets stored on the laptop.
5. If it was a signing device: remove its lock key with `tailscale lock remove`.

## Tailscale is down or the account is lost

Connect a laptop to the switch of the servers and use SSH with the key and the local address. This
works without Tailscale.

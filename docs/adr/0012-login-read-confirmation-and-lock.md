# 0012: Login, confirmed reading and an emergency lock

- **Status:** accepted; superseded in part by [0014](0014-telegram-only-sends.md) (everything that Telegram could
  do) and [0018](0018-separate-applications.md) (networks and addresses)
- **Date:** 2026-12-28

## Context and problem statement

[ADR 0011](0011-tailnet-access-rules.md) makes the network the first barrier and leaves the login open.
The web applications hold sensitive documents. Adding something is harmless, reading is not. Every person
wants to know when their account is used for reading, and wants to stop it at once if it was not them.

## Decision drivers

- No password that can be stolen or guessed
- An unlocked laptop or a stolen session must not open the documents
- The alarm must work for people without technical knowledge, on the phone
- After an alarm, the cause has to be found without travelling to the server

## Considered options

Login:

1. **Pocket ID**: passkeys only
2. Authelia: password plus second factor. A passkey counts as one factor and the password is still asked for;
   changing that is marked experimental
3. The login of every application

Reaction to an alarm:

1. **Lock**: stop everything and close the encrypted data, keep the host and SSH running
2. Switch the server off
3. End only the affected session

## Decision

Pocket ID, and **lock**.

```mermaid
flowchart LR
    device([Device in the tailnet]) --> serve[tailscale serve<br/>HTTPS]
    serve --> proxy[Caddy]
    proxy -- "known device and browser?" --> guard[homelab-guard]
    proxy --> login[Pocket ID]
    proxy --> apps[Applications]
    login -- "every sign-in" --> guard
    guard <--> phone([Telegram])
    guard -- "lock" --> data[(Encrypted data)]
```

| Step | Rule |
|---|---|
| Browser | A new device or browser sees nothing, not even the login page, until its owner has picked the number shown in the browser in Telegram |
| Sign in | Passkey with fingerprint, face or PIN |
| Write | Applications may accept new data after a normal sign-in |
| Read | Needs a passkey confirmation at every sign-in (*Requires re-authentication* in Pocket ID), valid for 30 minutes |
| Message | The person whose account was used for reading gets a message with a lock button. Several cases go to everybody, see below |
| Lock | Any person can lock. Only an administrator can unlock, with the SSH key and the data password. Telegram can never unlock |

Everybody is informed about: a new device or browser, new or removed passkeys, recovery codes, changed
rights or applications, an account used on another person's device, and every lock and unlock.
An unknown kind of event also goes to everybody, so a new version of Pocket ID cannot add a silent one.

`homelab-guard` runs on the host, outside the encrypted data, without root rights. It can only place a
request; a separate root service carries out the lock. If it cannot close the data, it switches the
server off.

## Consequences

- Good: a stolen password, session or Telegram account does not open the documents.
- Good: the browser check happens before any code of the applications runs.
- Good: after a lock the host still answers over SSH, and the guard has its own record of all sign-ins.
- Bad: the message comes after the sign-in. Until somebody presses the button, documents can be read.
- Bad: malware on a device that is signed in can read along. No server setting prevents this.
- Bad: with root rights on the server an attacker can switch the guard off. Then remove the device in the
  Tailscale console or pull the plug.
- Bad: the bot token is on the unencrypted system disk. A thief of the server could write as the bot, but
  gets no data. Revoke the token in that case.
- Bad: Telegram can read the messages. They contain the application, the device and the time, never contents.
- Bad: without Telegram, reading from a known browser still works and the message arrives late; a new browser
  has to wait. Otherwise an outage of Telegram would lock everybody out.
- Bad: Pocket ID had many security advisories in 2026. It is reachable only after the browser check, but still
  needs prompt updates.
- Bad: phone apps that sign in with a token do not pass the browser check. Use the browser instead.
- `tailscale serve` handles web traffic before the host firewall sees it. The lock therefore switches it off
  itself; a firewall rule would have no effect.

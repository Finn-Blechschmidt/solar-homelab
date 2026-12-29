# Runbook: sign-in, lock and unlock

Reasons and limits: [ADR 0012](../adr/0012-login-read-confirmation-and-lock.md) (sign-in and lock),
[ADR 0014](../adr/0014-telegram-only-sends.md) (messages), [ADR 0015](../adr/0015-data-opens-itself.md) (encryption).

Tested in a VM with a simulated security chip and a test network of its own. Correct this page during the first real
setup.

## Every day

The **server page** is `https://minipc.example.ts.net/`. Everybody puts it on the home screen of the phone. It shows
whether everything is in order, who signed in, and it has the lock.

| Situation | What to do |
|---|---|
| Message "… opened", and it was you | Nothing |
| Message "… opened", and it was **not** you | Server page, *Lock*, confirm. Then call the administrator |
| Your new browser shows a number | On a device that already works: server page, *New browsers*, type the number |
| Message "A new browser is waiting", and it was not you | Server page, *Refuse*. Then call the administrator |
| After a power cut | Nothing. The server starts by itself within a few minutes |
| No morning briefing | The server, its power or its internet is down. Is the server page reachable? |
| The briefing or the server page names a problem | See [Problems](#problems-on-the-server-page) |

Messages by Telegram only inform. **No message ever asks for a password, a number or a tap.** One that does is forged.

Locking by mistake does no harm. It costs a few minutes until the administrator has unlocked.

## Unlock

Only after an emergency lock. A restart or a power cut needs nothing. From an administrator's computer:

```bash
ssh -t ops@minipc sudo homelab-data unlock
```

It asks for the data password, starts everything, ends all old web sessions and then lets the applications in again. After
a hard stop the login needs up to 90 seconds. Everybody has to sign in again.

| Message | Meaning |
|---|---|
| "a process still holds the data from before the lock" | Restart the host (`sudo systemctl reboot`), then unlock |
| "could not end the old sessions" | The web access stays off on purpose: an update has probably moved the sessions to another place. Correct `encrypted_data_sessions` first |

## After an alarm

The server is locked, but SSH and the server page still work. **Find the cause before unlocking.** A restart does not
unlock, but a person with root rights or with the machine in their hands could
([ADR 0015](../adr/0015-data-opens-itself.md)).

1. Look at the record of the guard. It is readable while the data is locked:

   ```bash
   sudo homelab-guard events 100
   sudo homelab-guard browsers
   sudo journalctl -u homelab-guard -u ssh --since "2 days ago"
   ```

2. Compare the device and the time with what the person did. A forgotten open browser is the most likely cause.
3. A device you do not know, or a stolen one: remove it in the Tailscale console first
   ([remote-access](remote-access.md), "Lost or stolen device"), then its browser on the server page.
4. Unlock.
5. In Pocket ID, open the account of the person: delete passkeys that nobody recognizes, look at the audit log.
6. In the document archive, delete and recreate the API token of the person under *My profile*.

If somebody could have had root rights on the server, do not unlock it. Pull the plug, install it again and
restore the backup ([restore](restore.md)).

**"THE LOCK FAILED"** on the server page means that the data may still be readable. Try `sudo homelab-data lock` over SSH. If
that does not help or nobody can sign in, somebody has to unplug the server. After that it starts locked, if the lock
got far enough to write its flag. Check with `sudo homelab-data status`.

## First setup

Many messages arrive during the setup, because every step changes the sign-in. That is normal.

### 1. Encrypted data

1. Is there a security chip? If the command lists none, set `encrypted_data_unlock: keyfile` and read
   what that means in the [role](../../ansible/roles/encrypted_data/README.md):

   ```bash
   sudo systemd-cryptenroll --tpm2-device=list
   ```

   The package `systemd-cryptsetup` contains the command. If it is missing, run the playbook first.
2. Set `encrypted_data_device` in `local.yml` and run the playbook. It reports that the data is not set up yet.
3. Set it up. Choose a password of at least six random words:

   ```bash
   ssh -t ops@minipc sudo homelab-data init
   ```

   It asks for the password several times: to set it, to open the data, and to add the automatic key.
4. Store the password in the password manager **and** on paper in a sealed envelope at another place. It is needed after
   every emergency lock and when the mainboard breaks. Nobody can recover it.
5. Run the playbook again, now it also sets up Docker and the backup. The backup saves the header of the partition as
   well.

### 2. Guard and bot

1. Create two different keys with `openssl rand -hex 24`. They are `guard_gate_key` and `guard_events_key` in the
   gitignored `local.yml` of the mini PC, and `GUARD_GATE_KEY` and `GUARD_EVENTS_KEY` in the `.env` of the stack.
2. Enter the people in `guard_people`. `tailscale_login` is the address of their account in Tailscale.
3. Optional, for messages about sign-ins: create a **new** bot with [@BotFather](https://t.me/BotFather). It is not the bot
   of the briefing. Everybody who wants messages writes anything to it. The server cannot read that, so ask for the
   chat IDs on your own computer. The command asks for the token and shows one line per person:

   ```bash
   scripts/telegram_chat_id.py
   ```

4. Enter `guard_bot_token` and the `chat_id` of everybody who wants messages, and run the playbook.
5. The bot of the briefing works the same way: `BRIEFING_BOT_TOKEN` and `BRIEFING_CHAT_ID` in the `.env` of the stack.

Everybody protects the own Telegram account with a second password (*Two-Step Verification*).

### 3. The first browser

1. Open the server page on the administrator's computer. It shows a number.
2. Confirm it on the host. This is only necessary for the very first browser:

   ```bash
   ssh -t ops@minipc sudo homelab-guard approve <number>
   ```

3. Open the server page on the phone and confirm it from the computer, on the server page. Do the same for the devices of
   the others. Everybody needs **two** confirmed browsers on different devices, otherwise a lost phone means a detour.

One confirmation is enough for all applications on this server, until the browser deletes its cookies or was not used
for 90 days.

### 4. Login

1. Set up the stack ([compose/minipc](../../compose/minipc/README.md)) and start it without a profile.
2. Open `https://minipc.example.ts.net:8445/setup` and create the administrator. Use the same user name as in
   `guard_people`.
3. Add a passkey, and a **second one on another device**. A session lasts 60 minutes. Passkeys can only be added during
   that time.
4. Create the accounts of the others. Each gets a one-time link from the administration, opens it on the own
   device and adds the passkeys.
5. **Everybody signs out of Pocket ID once** after adding the passkeys, and signs in again with a passkey. Pocket ID
   remembers that the first sign-in used a one-time code, and the page of the job system refuses such a session.
6. The ID of each account is at the end of its address in Pocket ID. Enter it as `login_user_id` in `local.yml`
   and run the playbook. Until then the guard cannot say whose account it was and informs all administrators.

### 5. Applications

Every application is an *OIDC client* in Pocket ID.

| Client | Callback | *Requires re-authentication* |
|---|---|---|
| Documents | `https://minipc.example.ts.net:8444/accounts/oidc/pocket-id/login/callback/` | **on** |
| Jobs | `https://minipc.example.ts.net:8446/login/done` | **on** |
| Own application that shows data | see the application | **on** |
| Own application that only accepts new data | see the application | off, and its exact name in `guard_quiet_apps` |

Enter ID and secret in `.env`: `DOCUMENTS_CLIENT_ID` and `DOCUMENTS_CLIENT_SECRET`, `JOB_WEB_CLIENT_ID` and
`JOB_WEB_CLIENT_SECRET`. `JOB_WEB_USERS` lists the IDs of the accounts that may open the page of the job system.

For the document archive, start it and run the setup script **before anybody signs in**, because Paperless-ngx makes the
first account an administrator who sees everything:

```bash
docker compose --profile documents up -d
docker compose exec -T -e PEOPLE="alex sam" documents python3 manage.py shell < documents/setup.py
```

Everybody signs in once. Then run the script again.

An application that keeps own web sessions also needs an entry in `encrypted_data_sessions`, otherwise an open
session survives a lock.

### 6. Check

| Try | Expected |
|---|---|
| Open the archive in a private window | A number, and a message from the bot |
| Sign in with a known browser | Passkey, then a message |
| Lock on the server page | "Locked" within a minute. No application opens any more, the server page and SSH work |
| Restart the server while it is locked | It is still locked |
| Unlock, then reload an application that was open before | It asks for a new sign-in |
| Pull the plug and put it back | Everything runs again by itself, and every open page asks for a new sign-in |

## Problems on the server page

| Problem | What to do |
|---|---|
| The data is locked | Somebody pressed *Lock*: ask who and why, then [unlock](#unlock) |
| The data did not open | `sudo journalctl -u homelab-data -b`. With "the data could not be opened automatically" the security chip has lost the key, for example after a reset in the BIOS: `sudo homelab-data unlock`, then `sudo homelab-data enroll` |
| No copy of the backup | Is the NAS on between 09:00 and 11:30? See [restore](restore.md) for the commands |
| Pocket ID reports no sign-ins | Are both keys of the guard the same on both sides? `docker logs pocket-id` |
| Tailscale does not answer | `systemctl status tailscaled` |
| A restart is necessary | `sudo systemctl reboot`, best outside of the backup |
| A disk reports a failure | Check the last backup copy **now**, then replace the disk |
| SSH accepts keys without a fingerprint or PIN | [remote-access](remote-access.md), step 6 |

## After an update of Pocket ID or Paperless-ngx

Read the release notes, then repeat the last three checks. The places where sessions are stored are not a public
interface and can change with any version.

## Lost or forgotten

| Lost | Way back |
|---|---|
| Phone with the passkey | Sign in with the second passkey, delete the lost one, remove the device from the tailnet and its browser on the server page |
| All confirmed browsers | `sudo homelab-guard approve <number>` on the host |
| All passkeys of a person | `docker exec pocket-id /app/pocket-id one-time-access-token <user name>` prints a one-time link. Administrators get a message. After adding new passkeys, sign out once |
| Telegram account | Replace `chat_id` in `local.yml`, run the playbook |
| Bot token, or the server was stolen | Revoke the tokens of both bots with BotFather |
| Data password | As long as the data is open: `sudo cryptsetup luksAddKey` needs an existing password, so save the data first, then new `init` and [restore](restore.md). Otherwise the sealed envelope, or [restore](restore.md) with the password of the backup copies |

## Documents that the server must not read either

While the server is running, it can read the documents; otherwise there would be no search. For a few
documents, such as copies of identity cards, encrypt them on the own device before the upload, for example with
[Cryptomator](https://cryptomator.org). There is no search and no preview for them, and whoever loses that
password loses the documents.

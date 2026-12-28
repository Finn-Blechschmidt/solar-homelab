# Runbook: sign-in, lock and unlock

Reasons and limits: [ADR 0012](../adr/0012-login-read-confirmation-and-lock.md) (sign-in, messages, lock) and
[ADR 0013](../adr/0013-encryption-at-rest.md) (encryption).

Tested on a laptop and in a VM with a simulated phone. Correct this page during the first real setup.

## Every day

| Situation | What to do |
|---|---|
| Message "… opened", and it was you | Nothing |
| Message "… opened", and it was **not** you | Tap *That wasn't me: lock*, then *Yes, lock now*. Afterwards call the administrator |
| Message "A new browser wants access", and it was you | Tap the number that the browser shows |
| The same message, and it was not you | Do not tap any number. Lock |
| Message "The server has started, the data is still locked" | The administrator unlocks |
| Lock without a message | Write `/lock` (or `/sperren`) to the bot. `/status` shows the current state |

Locking by mistake does no harm. It costs a few minutes until the administrator has unlocked.

## Unlock

After every restart, power outage and lock, from an administrator's computer:

```bash
ssh -t ops@minipc sudo homelab-data unlock
```

It asks for the data password, starts everything, ends all old web sessions and then switches the web access
on. After a hard stop the login needs up to 90 seconds. Everybody has to sign in again.

If it ends with "could not end the old sessions", the web access stays off on purpose: an update has probably
moved the sessions to another place. Correct `encrypted_data_sessions` before anything else.

## After an alarm

The server is locked, but SSH still works. **Find the cause before unlocking.**

1. Look at the record of the guard. It is readable while the data is locked:

   ```bash
   sudo python3 -c 'import sqlite3
   for row in sqlite3.connect("file:/var/lib/homelab-guard/guard.db?mode=ro", uri=True).execute(
       "SELECT datetime(at, \"unixepoch\", \"localtime\"), kind, person, device, detail"
       " FROM events ORDER BY at DESC LIMIT 50"): print(*row, sep=" | ")'
   sudo journalctl -u homelab-guard -u ssh --since "2 days ago"
   ```

2. Compare the device and the time with what the person did. A forgotten open browser is the most likely cause.
3. A device you do not know, or a stolen one: remove it in the Tailscale console first
   ([remote-access](remote-access.md), "Lost or stolen device").
4. Unlock.
5. In Pocket ID, open the account of the person: delete passkeys that nobody recognizes, look at the audit log.
6. In the document archive, delete and recreate the API token of the person under *My profile*.

If somebody could have had root rights on the server, do not unlock it. Pull the plug, install it again and
restore the backup ([restore](restore.md)).

## First setup

Many messages arrive during the setup, because every step changes the sign-in. That is normal.

### 1. Bot

1. Create a **new** bot with [@BotFather](https://t.me/BotFather). Do not reuse one: only one program can receive
   the taps on the buttons of a bot.
2. Everybody writes one message to the bot.
3. Enter the token, the key and the people in the gitignored `local.yml` of the mini PC, and run the playbook.
   As long as you do not know the chat IDs, use 1 for the first person, 2 for the second and so on. The guard
   writes the real numbers to its log:

   ```bash
   sudo journalctl -u homelab-guard | grep "unknown chat"
   ```

4. Enter the numbers, run the playbook again and test `/status`.

Everybody protects the own Telegram account with a second password (*Two-Step Verification*).

### 2. Encrypted data

1. Set `encrypted_data_device` in `local.yml` and run the playbook. It reports that the data is not set up yet.
2. Set it up. Choose a password of at least six random words:

   ```bash
   ssh -t ops@minipc sudo homelab-data init
   ```

3. Store the password in the password manager **and** on paper in a sealed envelope at another place. Nobody can
   recover it, and without it all data is lost.
4. Save the header of the partition, on another device. If it is damaged, the password alone does not help:

   ```bash
   sudo cryptsetup luksHeaderBackup /dev/disk/by-partlabel/homelab-data --header-backup-file header.img
   ```

5. Run the playbook again, now it also sets up Docker and the backup.

### 3. Login

1. Set up the stack ([compose/minipc](../../compose/minipc/README.md)) and start it without a profile.
2. Open `https://minipc.example.ts.net:8445/setup`, confirm the browser in Telegram and create the administrator.
   Use the same user name as in `guard_people`.
3. Add a passkey, and a **second one on another device**. Without a second one, a lost phone means a detour
   (see below).
4. Create the accounts of the others. Each gets a one-time link from the administration, opens it on the own
   device and adds the passkeys.
5. The ID of each account is at the end of its address in Pocket ID. Enter it as `login_user_id` in `local.yml`
   and run the playbook. Until then the guard cannot say whose account it was and informs everybody.

### 4. Applications

Every application is an *OIDC client* in Pocket ID.

| Kind | *Requires re-authentication* | In `guard_quiet_apps` |
|---|---|---|
| Shows data, e.g. the document archive | **on** | no |
| Only accepts new data | off | yes, with exactly the same name |

For the document archive:

1. Create the client with the callback `https://minipc.example.ts.net:8444/accounts/oidc/pocket-id/login/callback/`
   and enter ID and secret in `.env`.
2. Start it and run the setup script **before anybody signs in**, because Paperless-ngx makes the first account an
   administrator who sees everything:

   ```bash
   docker compose --profile documents up -d
   docker compose exec -T -e PEOPLE="alex sam" documents python3 manage.py shell < documents/setup.py
   ```

3. Everybody signs in once. Then run the script again.

An application that keeps own web sessions also needs an entry in `encrypted_data_sessions`, otherwise an open
session survives a lock.

### 5. Check

| Try | Expected |
|---|---|
| Open the archive in a private window | A number, and a message from the bot |
| Sign in with a known browser | Passkey, then a message to this person only |
| Tap the lock button | "Locked" within a minute, no page opens any more, SSH works |
| Unlock, then reload a page that was open before | It asks for a new sign-in |
| Restart the server | A message that the data is locked |

## After an update of Pocket ID or Paperless-ngx

Read the release notes, then repeat the last three checks. The places where sessions are stored are not a public
interface and can change with any version.

## Lost or forgotten

| Lost | Way back |
|---|---|
| Phone with the passkey | Sign in with the second passkey, delete the lost one, remove the device from the tailnet |
| All passkeys of a person | `docker exec pocket-id /app/pocket-id one-time-access-token <user name>` prints a one-time link. Everybody gets a message |
| Telegram account | Replace `chat_id` in `local.yml`, run the playbook |
| Bot token, or the server was stolen | Revoke the token with BotFather |
| Data password | The sealed envelope. Without it: new `init`, then [restore](restore.md) with the password of the backup copies |

## Documents that the server must not read either

While the server is unlocked, it can read the documents; otherwise there would be no search. For a few
documents, such as copies of identity cards, encrypt them on the own device before the upload, for example with
[Cryptomator](https://cryptomator.org). There is no search and no preview for them, and whoever loses that
password loses the documents.

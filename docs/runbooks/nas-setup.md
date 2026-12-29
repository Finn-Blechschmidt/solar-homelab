# Runbook: set up the NAS for the backups

Goal: a Synology NAS at a second place that switches itself on every morning, takes in the encrypted copies of
`minipc` and switches itself off again. Reasons: [ADR 0016](../adr/0016-backup-to-a-nas-at-a-second-place.md).

You do not need technical knowledge for the steps on the NAS. One person with access to `minipc` does part 7 at the
same time. Expected time: an evening, plus waiting for disk tests, plus one or more nights for the first copy.

**You need:** the NAS with both disks, a computer in the same network, a password manager, the files from
[`compose/nas`](../../compose/nas/), an account in the tailnet with administrator rights.

Names of menus are those of DSM 7 in English. DSM 6 has most of them in similar places.

> Checked on 2026-12-29 against Synology's and Tailscale's own pages (linked at each step), but **not yet with a real
> NAS**. What none of these pages confirms is marked with **[unverified]**. Correct this page during the first setup.

## 1. A NAS that was used before

Skip this part only for a new device. **Do it in this order.**

### Look for old files first

**Do not reset the NAS, do not erase it and do not create new storage before somebody has looked.** Do not press the
button at the back yet either.

1. Note the model. It is on a label on the device **[unverified]** and in *Control Panel > Info Center* **[unverified]**.
2. Ask everybody who used the NAS what might be on it: photos, scans, backups of old computers.
3. Sign in to DSM: open `finds.synology.com` in a browser in the same network, it finds the device. Unknown password: see
   [the end of this part](#if-nobody-knows-the-administrator-password).
4. Open *File Station* and look into every shared folder. Folders with a lock are encrypted and need the key file
   or the password from back then.
5. Copy everything that somebody still needs to another disk, **not** only to another folder on the NAS.
6. Check that copy on another computer: number of files, size, and open a few from different folders.

Only then decide:

| Situation | Do |
|---|---|
| Disks healthy, enough free space, DSM can be updated | **Keep the existing storage** and create a new shared folder next to the old data (part 3). Nothing gets lost by mistake |
| Nothing on it is needed any more, or the storage is damaged, too full or was set up without a mirror | Start over with *Control Panel > Update & Restore > System Reset*. This factory reset [deletes all user data](https://global.download.synology.com/download/Document/Software/UserGuide/Os/DSM/7.4/enu/Syno_UsersGuide_NAServer_7_4_enu.pdf). Choose SHR or RAID 1 and, if offered, Btrfs |

### Does it still get security updates?

1. *Control Panel > Update & Restore* shows the version and offers a newer one if there is one for this model.
   Install updates until nothing is offered any more. Synology says that
   [updates do not affect the data, but recommends a backup first](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_dsmupdate?version=7).
   They cannot be undone.
2. Compare the version with Synology's
   [life cycle table](https://global.download.synology.com/download/Document/Software/WhitePaper/Os/DSM/All/enu/Software_Life_Cycle_Policy_enu.pdf).
   As of December 2026:

   | Version | Security updates |
   |---|---|
   | DSM 7.4 | until about June 2028 |
   | DSM 7.3 | until about October 2027, the most serious ones until October 2028 |
   | DSM 7.2 and older, DSM 6 | **ended** (single exceptions happen) |

3. The [support status](https://www.synology.com/en-us/products/status) of the model is a second indication.

**If the model gets no updates any more**, it can still store the copies, because they are encrypted before they reach
it and are read back every month. But treat it as a device that somebody could take over:

- Reachable only through Tailscale: no QuickConnect, no port forwarding, no other package, no shared folder for
  daily use. Tailscale still offers packages for DSM 6.
- Do not store anything else on it, and do not use its password anywhere else.
- Plan a replacement. The best place for the money is a model with *Container Manager* and Btrfs.

### Are the disks still good?

A backup on two worn-out disks is no backup.

1. *Storage Manager > Storage*: the storage pool must be *Healthy* and of the type **SHR or RAID 1** with both disks
   **[unverified: exact place of the type]**. *Degraded* means that one disk is missing or broken: replace it before
   anything else. *Basic*, *JBOD* or *RAID 0* are not a mirror: start over, see above.
2. *Storage Manager > HDD/SSD*, select a disk, *Health Info*: note the power-on time and look for warnings
   ([Synology](https://kb.synology.com/en-global/DSM/help/DSM/StorageManager/disk?version=7)). More than about 40,000
   hours (four and a half years of continuous use) is a reason to replace a disk soon. This number is experience, not
   a limit by the manufacturer.
3. Same window, tab *S.M.A.R.T.*: start the **Extended Test** for both disks. It takes hours, so the NAS has to stay on.
   Anything other than *Healthy* afterwards: replace the disk.
4. If both disks are equally old, replace one now and the other one a few months later. Disks of the same age like to
   fail together. The NAS copies the data to the new one (*Repair*). **Only ever one disk at a time.**

### Remove what is left from earlier

| What | Where |
|---|---|
| Old accounts | *Control Panel > User & Group*: delete or deactivate all except your own |
| Default account `admin` | Create an own administrator account with another name, sign in with it, then [deactivate `admin`](https://kb.synology.com/en-us/DSM/tutorial/How_to_add_extra_security_to_your_Synology_NAS) |
| Password and second factor | New password for your account, then *Options > Personal > Security > 2-Factor Authentication*. Store the recovery codes on paper |
| QuickConnect | *Control Panel > External Access > QuickConnect*: switch off |
| Port forwarding | *Control Panel > External Access > Router Configuration*: delete all rules. **Also look into the router itself**: no rule may point to the NAS, and devices may not open ports on their own (UPnP) |
| DDNS | *Control Panel > External Access > DDNS*: delete all entries |
| Packages | *Package Center > Installed*: remove everything that nobody needs, above all Web Station, Download Station, Surveillance Station and third-party packages |
| Old tasks | *Control Panel > Task Scheduler*, *Hyper Backup*, *Cloud Sync*: delete what nobody knows any more |
| Old shares | *Control Panel > Shared Folder*: only after the old files are safe. Deleting one [deletes its data and snapshots](https://global.download.synology.com/download/Document/Software/UserGuide/Os/DSM/7.4/enu/Syno_UsersGuide_NAServer_7_4_enu.pdf) |
| File services, SSH | *Control Panel > File Services* and *Terminal & SNMP* **[unverified: name of the second one]**: switch off SMB, AFP, NFS, FTP, Telnet and SSH, if nobody uses them |

### If nobody knows the administrator password

There are two resets with the same button, and a third function with a similar name. **Only the first one is meant here.**

| | Reset of the password ("Mode 1") | Reinstallation ("Mode 2") | Factory reset in DSM |
|---|---|---|---|
| How | Hold RESET for about 4 seconds until **one** beep, let go **at once** | The same, and within 10 seconds hold it **again** until three more beeps | A menu inside DSM |
| Password, network settings | reset | reset | reset |
| Accounts, packages, other settings | stay | **gone** | **gone** |
| Files in shared folders | stay | stay according to Synology, but DSM has to be installed again | **deleted** |

Source: [How do I reset my Synology NAS?](https://kb.synology.com/en-us/DSM/tutorial/How_to_reset_my_Synology_NAS_7)
(DSM 6.2.4 and newer) and [the version for older systems](https://kb.synology.com/en-br/DSM/tutorial/How_to_reset_my_Synology_NAS).

1. **Encrypted folders:** with DSM 7.2 and older they are locked by this reset, and a key that was stored on the NAS is
   deleted. Without the key file or the password from back then their contents are lost. If you cannot rule out that
   there are any, ask a specialist first.
2. Switch the NAS on, wait until it is ready, hold the RESET button with a paper clip as described for Mode 1, and let
   go after the first beep. Do not press it a second time.
3. Open `finds.synology.com`, select the device, sign in as `admin` with an empty password and set a new one.
4. Continue with "Look for old files first". The reset also switches the firewall and the automatic blocking off, and
   the second factor of `admin`.

If the password is still refused, the option "keep admin password unchanged" was active. Synology then leaves only Mode 2.
**Stop here** and have the files saved by somebody who knows their way around before you go on.

## 2. Basic settings

1. Place: dry, not on the floor, network cable to the router, the plug where nobody pulls it out.
2. *Control Panel > Network > General*: *Server name* `nas`. It becomes the name in the tailnet.
3. *Control Panel > Regional Options > Time*: the right time zone, set automatically by a network time
   server. The power schedule depends on the clock.
4. *Control Panel > Update & Restore > Update Settings*: *Automatically install important updates*, check **daily at
   11:00**. The time has to be inside the window in which the NAS is on.
5. *Control Panel > Login Portal > DSM*: redirect HTTP to HTTPS automatically.
6. *Control Panel > Hardware & Power > General*: switch the restart after a power failure on
   ([Power Recovery](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_hardware_general?version=7)).
7. *Control Panel > Notification*: messages about disks to your e-mail address.

## 3. Folder and account

1. *Control Panel > User & Group > Create*: user `homelab`, with a long random password that nobody needs again. Only
   the group `users`, no access to any other folder, and no permission for any application **[unverified: whether tasks
   of the Task Scheduler still run then. If not, allow DSM]**.
2. *Control Panel > Shared Folder > Create*
   ([Synology](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/file_share_create?version=7)):

   | Setting | Value |
   |---|---|
   | Name | `homelab` |
   | *Hide this shared folder in "My Network Places"* | on |
   | *Recycle Bin* | off, otherwise tidying up frees no space **[unverified]** |
   | Encryption | off. The copies are encrypted already, and a locked folder would stop the backup after every start |
   | *Enable data checksum for advanced data integrity* | on, only offered with Btrfs |
   | Permissions | You: Read/Write. `homelab`: **Read only**, so that the store cannot change the scripts that run as root. Everybody else: No access |

3. In *File Station*, create the folder `server` in it and upload all files from `compose/nas`. The setup in part 5 creates
   the folder `copies`, the only place where `homelab` may write **[unverified with Synology's own permissions; if the store
   reports "permission denied", see [below](#if-something-is-wrong)]**.

## 4. Password for the mini PC

The mini PC signs in with a name and a password. On a Mac or on `minipc`:

```bash
openssl rand -hex 24                     # the password: into the password manager as "NAS login"
htpasswd -nB minipc                      # asks for it and prints one line that starts with minipc:$2y$
```

`htpasswd` is part of macOS. On `minipc`:
`docker run --rm -it --entrypoint htpasswd restic/rest-server:0.15.0 -nB minipc`.

Save the printed line as a text file with the name `htpasswd` (no ending) and upload it to `homelab/server`.

## 5. Start the store

1. How much space may the copies use? Take about 80 % of the free space in *Storage Manager*. Enter it in **bytes**
   (1 TB = 1000000000000) after `--max-size=` in `docker-compose.yml` **and** in `start.sh` before the upload.
2. Look for *Container Manager* in the *Package Center* and install it. Synology offers it for
   [these models](https://www.synology.com/en-global/dsm/packages/ContainerManager), with DSM 7.2 or newer. If it is not
   there, go on without it.
3. *Control Panel > Task Scheduler > Create > Scheduled Task > User-defined script*
   ([Synology](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_taskscheduler?version=7)):
   name `homelab setup`, user `root`, **not enabled**, script (your folder may be on `volume2`):

   ```sh
   sh /volume1/homelab/server/setup.sh
   ```

4. In the Task Scheduler under *Settings*, switch *Save output results* on and choose a folder. Select the task, *Run*,
   then *Action > View Result*. It must end with `setup: OK` and say what comes next. Otherwise it says what is missing.

### 5a. With Container Manager

1. *Container Manager > Project > Create*
   ([Synology](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project?version=7)): name
   `homelab-backup`, path `homelab/server`, use the `docker-compose.yml` that is already there, no web portal. Start it.
2. After a minute the project is green and the container *healthy*.

### 5b. Without Container Manager

`setup.sh` has downloaded the same program from its makers, compared its checksum and started it once. Whether it runs on
the old system of a very old model is **[unverified]**; `setup.sh` says so if it does not.

1. *Task Scheduler > Create > Triggered Task > User-defined script*: name `homelab store`, user **`homelab`**, event
   *Boot-up*, enabled, script:

   ```sh
   sh /volume1/homelab/server/start.sh
   ```

2. Select it and press *Run*. It keeps running, that is intended.

## 6. Tailscale

The NAS is reached only through Tailscale. No port is opened in any router.

1. Install the package **from Tailscale**, not the one in the Package Center, which is
   [no longer supported](https://tailscale.com/docs/integrations/synology). The page explains which file belongs to the
   model.
2. Open Tailscale on the NAS and sign in as an administrator of the tailnet.
3. In the [admin console](https://login.tailscale.com/admin/machines): rename the device to `nas` if necessary, and give
   it the tag `tag:backup`. If Tailnet Lock is active, sign the device ([remote-access](remote-access.md)).
4. Take over the rules from [`policy.example.hujson`](../../tailscale/policy.example.hujson). They allow the mini PC only
   port 8000, and the NAS nothing.
5. Automatic updates: *Task Scheduler > Scheduled Task*, user `root`, daily at 10:45, script `tailscale update --yes`.

You do not need the section "Enable outbound connections" on Tailscale's page. Without it, connections arrive at
`127.0.0.1` on the NAS, so the home network cannot reach the store at all. If you have set it up or use DSM 6, change the
address as described in `docker-compose.yml` or `start.sh`.

## 7. Connect the mini PC

In `ansible/inventory/host_vars/minipc/local.yml`:

```yaml
postgres_backup_copy_repository: rest:http://nas:8000/minipc/
postgres_backup_copy_login: CHANGE_ME      # "NAS login" from part 4
postgres_backup_copy_password: CHANGE_ME   # openssl rand -hex 24, encrypts the copies
```

**`postgres_backup_copy_password` is the most important password of all.** Without it the copies are worthless. Write
it on the [recovery sheet](restore.md#recovery-sheet) now, before the first copy.

```bash
ansible-playbook ansible/playbooks/minipc.yml --tags backup
ssh ops@minipc curl -sS -o /dev/null -w '%{http_code}\\n' http://nas:8000/healthz   # 204: the connection works
```

## 8. First copy

It can take a night or longer. 100 GB need about 6 hours with an upload of 40 Mbit/s.

1. Leave the NAS on. **Do not set up the power schedule yet.**
2. Start it and watch. You can close the window, it continues:

   ```bash
   ssh ops@minipc
   sudo systemctl start --no-block homelab-backup
   sudo journalctl -fu homelab-backup
   ```

3. It is done when `… can be restored` appears: the first run also reads the copy back from the NAS and tests it.
   `sudo homelab-backup status` then shows times for all four steps and `"last_error": null`.

If the first copy is interrupted, start it again. It continues where it stopped.

## 9. Switch on and off by itself

*Control Panel > Hardware & Power > Power Schedule*
([Synology](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_hardware_schedule?version=7)):

| | Daily at |
|---|---|
| Startup | 09:00 |
| Shutdown | 11:30 |

Everything that the NAS does on its own has to happen in this window, otherwise it never happens:

| What | Where | When |
|---|---|---|
| S.M.A.R.T. *Quick Test*, and the extended one twice a year with the NAS left on | *Storage Manager > HDD/SSD > Settings > Test Scheduler* | Sundays, 11:00 |
| *Data Scrubbing*, only with Btrfs | *Storage Manager > Storage > Schedule Data Scrubbing* | Every six months. It takes many hours. [Synology says](https://kb.synology.com/en-global/DSM/help/DSM/StorageManager/storage_pool_data_scrubbing?version=7) that it continues after an improper shutdown. Whether it also does so after a scheduled one is **[unverified]**, so leave the NAS on for this day |
| Snapshots, see below | *Snapshot Replication* | daily, 11:15 |

**After a power cut**, three things are different:

- The power fails while the NAS is on: it starts again by itself (part 2) and switches itself off at 11:30.
- The power fails while it is off: most models **forget their switch-on time**. Synology lists only a few types that
  keep it. Then somebody has to press the power button once. The page of the server reports it after three days as "copy
  is too old".
- It does not start in the morning, although there was no power cut: Synology names
  [an empty battery on the mainboard](https://kb.synology.com/en-us/DSM/tutorial/Why_doesnt_schedule_startup_work_on_my_Synology_NAS)
  as a cause.

Test it: enter a startup in ten minutes, shut the NAS down, wait. Then check on the next day that `homelab-backup status`
shows a new copy.

### Snapshots, if the model has them

They protect against mistakes and attacks on the NAS itself. They need Btrfs and one of
[these models](https://www.synology.com/en-global/dsm/packages/SnapshotReplication).

*Snapshot Replication > Snapshots*, select `homelab`, *Settings*
([Synology](https://kb.synology.com/en-global/DSM/help/SnapshotReplication/snapshots?version=7)): daily at 11:15, keep
all for 30 days, and *Enable immutable snapshots* with 14 days if it is offered.

Without Btrfs there is no replacement. The copies are still safe from the mini PC, but not from somebody who has an
administrator account of the NAS.

## 10. Check

| Try | Expected |
|---|---|
| `sudo homelab-backup status` on the next day | New times, `last_error` is `null` |
| A browser in the home network of the NAS: `http://<address of the NAS>:8000` | No connection |
| `http://nas:5001` from a user's phone | No connection |
| Unplug the NAS while it is on, plug it in again | It starts by itself, and the store too |

Finally, fill in the [recovery sheet](restore.md#recovery-sheet).

## Updates of the store

Dependabot proposes a new version of the image. After merging: upload the new files from `compose/nas` (check
`--max-size` first), run the task `homelab setup`, then *Container Manager > Project > Action > Build* and start it. Without
Container Manager: change version and checksums in `setup.sh` as well, they are in the file `SHA256SUMS` of the
[release](https://github.com/restic/rest-server/releases), run the task and restart the NAS.

## If something is wrong

| Message in `homelab-backup status` or the log | Meaning |
|---|---|
| "did not answer" for one day | Normal, for example after an update of the NAS |
| The copy is too old | Is the NAS on? Press the button. Is Tailscale connected (admin console)? Is the project running? |
| "refuses the user name or password" | The line in `htpasswd` and `postgres_backup_copy_login` do not belong together. Repeat part 4 |
| "is full or its size limit is reached" | Tidy up (below), or increase `--max-size` |
| "permission denied" in the log of the container | Run the task `homelab setup` again. If this does not help: *File Station > Properties* of the folder `copies`, permission Read/Write for `homelab` **[unverified]** |
| "copies … have disappeared" | The NAS answers, but the folder is empty. **Do not change anything**, look for the cause first: another volume, a deleted folder, a reset. If the copies are really gone, start new ones with `sudo homelab-backup init` |
| "the copy is damaged", "restore test: …" | Do not delete anything. Check the disks (part 1). Then make an additional copy on an attached disk ([role](../../ansible/roles/postgres_backup/README.md)) |

## Once a year: tidy up

The mini PC cannot delete, so the copies grow. An administrator removes the oldest ones **from an own computer**, never
from `minipc`. Skip it as long as there is enough space.

> **This is the only moment in which copies can be lost.** Somebody who had control over the mini PC could have added
> forged copies to make you delete the real ones. That is why only a rule by age is used here. Never use
> `--keep-last`, `--keep-daily` or similar, and never a script that does this automatically.

1. Install restic on the computer (`brew install restic`). Create a second line as in part 4, with a **new** password and the
   same name `minipc`, save it as `htpasswd-tidy-up` and upload it to `homelab/server`.
2. In the Task Scheduler of the NAS, create the task `homelab tidy-up`, user `root`, not enabled, script
   `sh /volume1/homelab/server/tidy-up.sh`, and run it. For three hours, a second server on port 8001 allows deleting.
   If you need longer, move the scheduled shutdown of the NAS.
3. On the computer:

   ```bash
   export RESTIC_REPOSITORY=rest:http://nas:8001/minipc/ RESTIC_REST_USERNAME=minipc
   read -rs RESTIC_REST_PASSWORD; read -rs RESTIC_PASSWORD     # new password from step 1, password of the copies
   export RESTIC_REST_PASSWORD RESTIC_PASSWORD
   restic snapshots --compact
   ```

4. **Look at the list before you go on.** There should be one copy per day, of similar size, none from the future and no
   unknown host. Gaps are days on which the NAS was off. Anything else: stop, and look for the cause.
5. Restore one file from the oldest copy that will stay, and open it.
6. First only show what would happen, then do it:

   ```bash
   restic forget --host minipc --tag daily --group-by host --keep-within 1y --dry-run
   restic forget --host minipc --tag daily --group-by host --keep-within 1y --prune
   restic check
   ```

   The dry run must keep about one copy for each day of the last year. If it wants to keep only a few, stop.
   With snapshots on the NAS, the space becomes free only after they have expired.
7. End the task on the NAS or wait until it closes itself. It deletes `htpasswd-tidy-up`.

`--keep-within` counts from the newest copy, not from today, and ignores copies from the future
([restic](https://restic.readthedocs.io/en/v0.18.0/060_forget.html#security-considerations-in-append-only-mode)).

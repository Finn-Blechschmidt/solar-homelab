#!/usr/bin/python3
"""homelab-status: check this host and write the result to /run/homelab-status/status.json.

Started by a timer. Readers are the server page of homelab-guard and the morning briefing. There is no
alarm: if the whole server is down, the missing briefing is the sign. See docs/adr/0017-monitoring.md

    {"at": "<ISO 8601 with offset>", "ok": bool, "problems": [{"id": "disk-root", "text": "..."}],
     "backup": {"local": iso|null, "copy": iso|null, "restore_test": iso|null}}

The file is readable by everybody on the host, so the texts contain no personal data.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

MINUTE, HOUR, DAY = 60, 3600, 86400
STARTING = 30 * MINUTE  # after a start of the host or the applications, some things take time
LOCKING = 3 * MINUTE
GUARD_SILENT = 3 * MINUTE

GUARD_PROBLEMS = {
    "whois": "Tailscale does not answer, so nobody gets through to the applications",
    "login-silent": "The login does not report sign-ins any more, so there are no messages about them",
    "lock-failed": "THE LOCK FAILED: the data may still be readable",
    "messages": "Messages about sign-ins cannot be sent to Telegram",
}

Problem = tuple[str, str]


def run(*command: str) -> str:
    """Output of a command. Exit codes are ignored, a missing answer is an error."""
    return subprocess.run(command, capture_output=True, text=True, timeout=30, check=False).stdout


def time_of(text: Any) -> float | None:
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


class Host:
    def __init__(self, config: dict[str, Any], root: Path = Path("/"), now: float | None = None) -> None:
        self.config, self.root = config, root
        self.now = time.time() if now is None else now

    def path(self, name: str) -> Path:
        return self.root / name.lstrip("/")

    def age(self, name: str) -> float | None:
        try:
            return self.now - self.path(name).stat().st_mtime
        except OSError:
            return None

    def uptime(self) -> float:
        return float(self.path("/proc/uptime").read_text().split()[0])

    def state(self) -> str:
        """State of the encrypted data, "" if the host has none"""
        if not self.config["encrypted"]:
            return ""
        try:
            return self.path("/run/homelab-data/state").read_text().strip()
        except OSError:
            return "unknown"

    # --- Checks -----------------------------------------------------------

    def data(self) -> Iterator[Problem]:
        state = self.state()
        flag = self.age("/var/lib/homelab-data/locked")
        mapper = self.path("/dev/mapper/homelab-data")
        if flag is not None and flag > LOCKING and state != "starting" and mapper.exists():
            suspended = self.path(f"/sys/block/{mapper.resolve().name}/dm/suspended")
            if not (suspended.exists() and suspended.read_text().strip() == "1"):
                yield "lock-failed", GUARD_PROBLEMS["lock-failed"]
                return
        match state:
            case "lock-failed":
                yield "lock-failed", GUARD_PROBLEMS["lock-failed"]
            case "locked":
                yield "data-locked", "The data is locked, all applications stand still"
            case "start-failed":
                yield "data-start", "The data could not be opened or an application did not start"
            case "starting" if (self.age("/run/homelab-data/state") or 0) > STARTING:
                yield "data-start", "The start of the applications takes too long"
            case "unknown" if self.uptime() > STARTING:
                yield "data-unknown", "It is not known whether the data is open or locked"

    def units(self) -> Iterator[Problem]:
        units = json.loads(run("systemctl", "list-units", "--state=failed", "--output=json"))
        # What stands after "@" can be an address or a name.
        for name in sorted({re.sub(r"@.*(\.\w+)$", r"@\1", unit["unit"]) for unit in units}):
            yield f"unit-{name}", f"{name} has failed"

    def disks(self) -> Iterator[Problem]:
        for id, path, text in (("root", "/", "System disk"), ("data", self.config["data_mount"], "Data disk")):
            if not os.path.ismount(path):
                continue
            usage = shutil.disk_usage(path)
            percent = round(100 * usage.used / (usage.used + usage.free))
            if percent >= self.config["disk_percent"]:
                yield f"disk-{id}", f"{text} {percent} % full"

    def smart(self) -> Iterator[Problem]:
        if not shutil.which("smartctl"):
            return
        for device in json.loads(run("smartctl", "--scan", "--json")).get("devices", []):
            path, name = device["name"], Path(device["name"]).name
            report = json.loads(
                run("smartctl", "--health", "--attributes", "--json", "--device", device["type"], path)
            )
            if report.get("smart_status", {}).get("passed") is False:
                yield f"smart-{name}", f"Disk {name} reports that it is about to fail"
            # 197: sectors that could not be read, 198: the same, found by the disk's own test
            table = report.get("ata_smart_attributes", {}).get("table", [])
            if bad := max((row["raw"]["value"] for row in table if row["id"] in (197, 198)), default=0):
                yield f"sectors-{name}", f"Disk {name} has {bad} unreadable sectors"

    def containers(self) -> Iterator[Problem]:
        if not shutil.which("docker") or self.state() not in ("", "unlocked"):
            return
        if run("systemctl", "is-active", "docker.service").strip() != "active":
            yield "docker", "Docker is not running"
            return
        numbers = run("docker", "ps", "--all", "--quiet").split()
        for container in json.loads(run("docker", "inspect", *numbers)) if numbers else []:
            name, state = container["Name"].lstrip("/"), container["State"]
            # Everything else is meant to end by itself.
            if container["HostConfig"]["RestartPolicy"]["Name"] not in ("always", "unless-stopped"):
                continue
            if state["Status"] != "running":
                yield f"container-{name}", f"Application {name} is not running ({state['Status']})"
            elif (state.get("Health") or {}).get("Status") == "unhealthy":
                yield f"container-{name}", f"Application {name} does not work properly"

    def backup_times(self) -> dict[str, str | None]:
        """Written by the backup, see the role postgres_backup"""
        try:
            status = json.loads(self.path("/var/lib/homelab-backup/status.json").read_text())
        except OSError:
            status = {}
        return {key: status.get(key) if time_of(status.get(key)) else None for key in ("local", "copy", "restore_test")}

    def backup(self) -> Iterator[Problem]:
        if not self.config["backup"]:
            return
        names = {
            "local": "backup on the server",
            "copy": "copy of the backup at the second place",
            "restore_test": "successful restore test",
        }
        for key, text in self.backup_times().items():
            limit = self.config[f"{key}_days"]
            if (at := time_of(text)) is None:
                yield f"backup-{key}", f"There is no {names[key]} yet"
            elif self.now - at > limit * DAY:
                yield f"backup-{key}", f"The last {names[key]} is {(self.now - at) / DAY:.0f} days old"

    def updates(self) -> Iterator[Problem]:
        waiting = self.age("/run/reboot-required")
        if waiting is not None and waiting > self.config["reboot_days"] * DAY:
            yield "reboot", f"Updates have been waiting for a restart for {waiting / DAY:.0f} days"
        # The first one is touched after every successful run, the second one is as old as the installation.
        ages = map(self.age, ("/var/lib/apt/periodic/upgrade-stamp", "/etc/apt/apt.conf.d/20auto-upgrades"))
        last = next((age for age in ages if age is not None), None)
        if last is None or last > self.config["upgrade_days"] * DAY:
            yield "upgrades", "Security updates have not been installed for a long time"

    def clock(self) -> Iterator[Problem]:
        if self.uptime() > STARTING and run("timedatectl", "show", "-p", "NTPSynchronized", "--value").strip() != "yes":
            yield "clock", "The clock is not synchronised"

    def guard(self) -> Iterator[Problem]:
        if not self.config["guard"]:
            return
        if run("systemctl", "is-active", "homelab-guard.service").strip() != "active":
            yield "guard", "homelab-guard is not running, so nobody gets through to the applications"
            return
        # The guard is not root, so its file is only trusted to name known problems.
        try:
            file = os.open(self.path("/run/homelab-guard/health.json"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with open(file) as opened:
                health = json.loads(opened.read(10_000))
            fresh = self.now - (time_of(health["at"]) or 0) < GUARD_SILENT
            found = [str(id) for id in health["problems"]] if fresh else ["silent"]
        except (OSError, ValueError, KeyError, TypeError):
            found = ["silent"]
        for id in found:
            if id in GUARD_PROBLEMS:
                yield (id if id == "lock-failed" else f"guard-{id}"), GUARD_PROBLEMS[id]
            elif self.uptime() > 5 * MINUTE:
                yield "guard-silent", "homelab-guard does not report its state"

    def ssh(self) -> Iterator[Problem]:
        if not self.config["ssh"]:
            return
        settings = dict(line.partition(" ")[::2] for line in run("sshd", "-T").splitlines())
        algorithms = settings["pubkeyacceptedalgorithms"].split(",")
        # "verify-required" has no effect on ordinary keys, so these must be refused as well.
        if "verify-required" not in settings["pubkeyauthoptions"] or not all(a.startswith("sk-") for a in algorithms):
            yield "ssh-keys", "SSH accepts keys without a fingerprint or PIN"

    # --- Result -----------------------------------------------------------

    def report(self) -> dict[str, Any]:
        problems: dict[str, str] = {}
        checks: tuple[Callable[[], Iterator[Problem]], ...] = (
            self.data, self.guard, self.containers, self.units, self.disks, self.smart, self.backup,
            self.updates, self.clock, self.ssh,
        )  # fmt: skip
        for check in checks:
            name = check.__name__
            try:
                for id, text in check():
                    problems.setdefault(id, text)
            except Exception as exc:  # a broken check is a problem, not a reason to report nothing
                print(f"check {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
                problems[f"check-{name}"] = f"The check '{name}' does not work"
        return {
            "at": datetime.fromtimestamp(self.now).astimezone().isoformat(timespec="seconds"),
            "ok": not problems,
            "problems": [{"id": id, "text": text} for id, text in problems.items()],
            "backup": self.backup_times(),
        }


def write(report: dict[str, Any], target: Path) -> None:
    """Readers see the old file or the new one, never half of it."""
    new = target.with_name(f".{target.name}")
    new.write_text(json.dumps(report) + "\n")
    new.chmod(0o644)
    new.replace(target)


def main() -> None:
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    config = tomllib.loads(Path("/etc/homelab/status.toml").read_text())
    report = Host(config).report()
    write(report, Path("/run/homelab-status/status.json"))
    for problem in report["problems"]:
        print(f"{problem['id']}: {problem['text']}")
    print("ok" if report["ok"] else f"{len(report['problems'])} problem(s)")


if __name__ == "__main__":
    main()

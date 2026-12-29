"""Tests for homelab-status with a pretended host below a temporary directory."""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1] / "files"))

import homelab_status as hs  # noqa: E402

CONFIG = {
    "encrypted": True, "guard": True, "backup": True, "ssh": True, "data_mount": "/srv/data", "disk_percent": 85,
    "local_days": 2, "copy_days": 3, "restore_test_days": 40, "reboot_days": 7, "upgrade_days": 14,
}  # fmt: skip
NOW = 1_800_000_000.0
SK_KEY = "sk-ssh-ed25519@openssh.com"  # private-data:allow (name of an algorithm in OpenSSH)
STRICT = f"pubkeyauthoptions verify-required\npubkeyacceptedalgorithms {SK_KEY},sk-ecdsa-x\n"


def container(name="web", status="running", health=None, policy="unless-stopped"):
    state = {"Status": status} | ({"Health": {"Status": health}} if health else {})
    return {"Name": f"/{name}", "State": state, "HostConfig": {"RestartPolicy": {"Name": policy}}}


class Checks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = dict(CONFIG)
        self.answers = {
            "systemctl list-units": "[]",
            "systemctl is-active": "active\n",
            "smartctl --scan": '{"devices": [{"name": "/dev/sda", "type": "sat"}]}',
            "smartctl --health": '{"smart_status": {"passed": true}}',
            "docker ps": "1 2\n",
            "docker inspect": json.dumps([container()]),
            "timedatectl show": "yes\n",
            "sshd -T": STRICT,
        }
        self.usage = {"/": 10, "/srv/data": 10}
        for target, value in (
            ("run", self.run_command),
            ("shutil.which", lambda name: name),
            ("os.path.ismount", lambda path: True),
            ("shutil.disk_usage", lambda p: SimpleNamespace(used=self.usage[p], free=100 - self.usage[p])),
        ):
            patch = mock.patch.object(hs, target) if "." not in target else mock.patch(f"homelab_status.{target}")
            patch.start().side_effect = value
            self.addCleanup(patch.stop)
        self.file("/proc/uptime", "900000.0 1.0")
        self.file("/run/homelab-data/state", "unlocked\n")
        self.file("/var/lib/apt/periodic/upgrade-stamp")
        self.health([])
        self.backup(local=0, copy=1, restore_test=20)

    def run_command(self, *command):
        return self.answers[" ".join(command[:2])]

    def file(self, name, text="", days=0.0):
        path = self.root / name.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        os.utime(path, (NOW - days * hs.DAY,) * 2)
        return path

    def iso(self, days):
        return hs.datetime.fromtimestamp(NOW - days * hs.DAY).astimezone().isoformat()

    def health(self, problems, days=0.0):
        self.file("/run/homelab-guard/health.json", json.dumps({"at": self.iso(days), "problems": problems}))

    def backup(self, **days):
        times = {key: None if age is None else self.iso(age) for key, age in days.items()}
        self.file("/var/lib/homelab-backup/status.json", json.dumps(times | {"last_error": None}))

    def report(self):
        with mock.patch("sys.stderr"):
            return hs.Host(self.config, self.root, NOW).report()

    def ids(self):
        report = self.report()
        self.assertEqual(report["ok"], not report["problems"])
        return [problem["id"] for problem in report["problems"]]

    def test_everything_is_fine(self):
        report = self.report()
        self.assertEqual((report["ok"], report["problems"]), (True, []))
        self.assertEqual(hs.time_of(report["at"]), NOW)
        self.assertRegex(report["at"], r"[+-]\d\d:\d\d$")
        self.assertEqual(report["backup"].keys(), {"local", "copy", "restore_test"})

    def test_data(self):
        for state, expected in {
            "locked": ["data-locked"], "start-failed": ["data-start"], "lock-failed": ["lock-failed"],
            "starting": [], "locking": [],
        }.items():  # fmt: skip
            self.file("/run/homelab-data/state", state)
            self.assertEqual(self.ids(), expected, state)
        self.file("/run/homelab-data/state", "starting", days=1)
        self.assertEqual(self.ids(), ["data-start"])
        (self.root / "run/homelab-data/state").unlink()
        self.assertEqual(self.ids(), ["data-unknown"], "a missing state is never taken for locked")
        self.config["encrypted"] = False
        self.assertEqual(self.ids(), [])

    def test_a_lock_that_did_not_happen(self):
        self.file("/run/homelab-data/state", "locking")
        flag = self.file("/var/lib/homelab-data/locked")
        self.file("/dev/dm-0")
        (self.root / "dev/mapper").mkdir()
        (self.root / "dev/mapper/homelab-data").symlink_to("../dm-0")
        self.assertEqual(self.ids(), [], "it still has time")
        os.utime(flag, (NOW - 200,) * 2)
        self.assertEqual(self.ids(), ["lock-failed"])
        self.file("/run/homelab-data/state", "locked")
        self.assertEqual(self.ids(), ["lock-failed"], "the open device counts, not the word")
        self.file("/sys/block/dm-0/dm/suspended", "1\n")
        self.assertEqual(self.ids(), ["data-locked"], "the key is gone from the memory")

    def test_containers(self):
        self.answers["docker inspect"] = json.dumps([
            container("a"), container("b", "exited"), container("c", health="unhealthy"),
            container("d", health="starting"), container("e", "exited", policy="no"), container("f", "restarting"),
        ])  # fmt: skip
        self.assertEqual(self.ids(), ["container-b", "container-c", "container-f"])
        self.file("/run/homelab-data/state", "locked")
        self.assertEqual(self.ids(), ["data-locked"], "they are meant to stand still")
        self.file("/run/homelab-data/state", "unlocked")
        self.answers["docker ps"] = ""
        self.assertEqual(self.ids(), [])
        self.answers["systemctl is-active"] = "inactive\n"
        self.assertEqual(self.ids(), ["guard", "docker"])

    def test_units_without_addresses(self):
        units = [{"unit": "pg.service"}, {"unit": "ssh@5-192.0.2.1:22-192.0.2.2:99.service"}]
        self.answers["systemctl list-units"] = json.dumps(units)
        self.assertEqual(self.ids(), ["unit-pg.service", "unit-ssh@.service"])

    def test_disks(self):
        self.usage = {"/": 92, "/srv/data": 85}
        self.answers["smartctl --health"] = json.dumps({
            "smart_status": {"passed": False},
            "ata_smart_attributes": {"table": [{"id": 5, "raw": {"value": 9}}, {"id": 197, "raw": {"value": 8}}]},
        })  # fmt: skip
        self.assertEqual(self.ids(), ["disk-root", "disk-data", "smart-sda", "sectors-sda"])
        self.assertEqual(self.report()["problems"][0]["text"], "System disk 92 % full")

    def test_backup(self):
        self.backup(local=2.1, copy=3.1, restore_test=None)
        self.assertEqual(self.ids(), ["backup-local", "backup-copy", "backup-restore_test"])
        self.assertIsNone(self.report()["backup"]["restore_test"])
        self.file("/var/lib/homelab-backup/status.json", '{"local": "nonsense"}')
        self.assertEqual(len(self.ids()), 3)
        (self.root / "var/lib/homelab-backup/status.json").unlink()
        self.assertEqual(len(self.ids()), 3)
        self.config["backup"] = False
        self.assertEqual(self.ids(), [])

    def test_updates_and_clock(self):
        self.file("/run/reboot-required", days=8)
        self.file("/var/lib/apt/periodic/upgrade-stamp", days=15)
        self.answers["timedatectl show"] = "no\n"
        self.assertEqual(self.ids(), ["reboot", "upgrades", "clock"])
        (self.root / "run/reboot-required").unlink()
        (self.root / "var/lib/apt/periodic/upgrade-stamp").unlink()
        self.file("/proc/uptime", "60.0 1.0")
        self.file("/etc/apt/apt.conf.d/20auto-upgrades", days=1)
        self.assertEqual(self.ids(), [], "a new installation")

    def test_guard(self):
        self.health(["whois", "lock-failed", "made up"])
        self.assertEqual(self.ids(), ["guard-whois", "lock-failed", "guard-silent"])
        self.health([], days=1)
        self.assertEqual(self.ids(), ["guard-silent"])
        secret = self.file("/secret", '{"at": "x"}')
        health = self.root / "run/homelab-guard/health.json"
        health.unlink()
        health.symlink_to(secret)
        self.assertEqual(self.ids(), ["guard-silent"], "links are not followed")
        health.unlink()
        os.mkfifo(health)
        self.assertEqual(self.ids(), ["guard-silent"], "and nothing can make it wait")

    def test_ssh(self):
        for settings in (
            f"pubkeyauthoptions none\npubkeyacceptedalgorithms {SK_KEY}\n",
            "pubkeyauthoptions verify-required\npubkeyacceptedalgorithms ssh-ed25519,sk-ecdsa-x\n",
        ):
            self.answers["sshd -T"] = settings
            self.assertEqual(self.ids(), ["ssh-keys"])

    def test_a_broken_check_is_a_problem(self):
        self.answers["systemctl list-units"] = "nonsense"
        self.answers["sshd -T"] = ""
        self.assertEqual(self.ids(), ["check-units", "check-ssh"])

    def test_file(self):
        target = self.root / "status.json"
        hs.write(self.report(), target)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertTrue(json.loads(target.read_text())["ok"])
        self.assertFalse((self.root / ".status.json").exists())


if __name__ == "__main__":
    unittest.main()

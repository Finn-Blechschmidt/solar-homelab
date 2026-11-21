"""Unit tests for check_private_data.py.

Forbidden sample values are assembled at runtime so that this file itself
passes the check it is testing.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_private_data import ALLOW_MARKER, check_line  # noqa: E402


def dotted(*parts: object) -> str:
    return ".".join(str(p) for p in parts)


class BlocksPrivateData(unittest.TestCase):
    def assert_blocked(self, line: str) -> None:
        self.assertTrue(check_line(line), f"expected a finding for: {line!r}")

    def test_rfc1918_addresses(self) -> None:
        self.assert_blocked(f"ansible_host: {dotted(192, 168, 178, 20)}")
        self.assert_blocked(f"subnet {dotted(10, 0, 0, 0)}/8")
        self.assert_blocked(f"gateway={dotted(172, 16, 5, 1)}")

    def test_tailscale_cgnat_and_public_addresses(self) -> None:
        self.assert_blocked(f"tailscale ip {dotted(100, 101, 102, 103)}")
        self.assert_blocked(f"wan ip {dotted(93, 184, 216, 34)}")

    def test_mac_address(self) -> None:
        self.assert_blocked("wol_mac: " + ":".join(["a4", "bb", "6d", "12", "34", "56"]))

    def test_real_tailnet_name(self) -> None:
        self.assert_blocked("url: https://minipc." + "tail1234ab" + ".ts.net")

    def test_telegram_chat_id(self) -> None:
        self.assert_blocked("TELEGRAM_CHAT_ID=" + "123456789")
        self.assert_blocked('chat_id: "-100' + '987654321"')

    def test_private_email(self) -> None:
        self.assert_blocked("contact: someone@" + "gmx" + ".de")


class AllowsPlaceholders(unittest.TestCase):
    def assert_allowed(self, line: str) -> None:
        self.assertEqual(check_line(line), [], f"unexpected finding for: {line!r}")

    def test_documentation_addresses(self) -> None:
        self.assert_allowed("ansible_host: 192.0.2.10")
        self.assert_allowed("gateway: 198.51.100.1/24")
        self.assert_allowed("bind: 127.0.0.1:5432 and 0.0.0.0")
        self.assert_allowed("netmask 255.255.255.0")
        self.assert_allowed("dns: 100.100.100.100")

    def test_version_strings(self) -> None:
        self.assert_allowed("rev: v0.11.0.1")
        self.assert_allowed("ansible-core 2.21.6")

    def test_documentation_mac(self) -> None:
        self.assert_allowed("wol_mac: 00:00:5E:00:53:01")

    def test_example_tailnet(self) -> None:
        self.assert_allowed("url: https://minipc.example.ts.net")

    def test_example_and_noreply_emails(self) -> None:
        self.assert_allowed("admin@example.com")
        self.assert_allowed("Co-Authored-By: Bot <noreply@anthropic.com>")
        self.assert_allowed("1+someone@users.noreply.github.com")

    def test_allow_marker(self) -> None:
        self.assert_allowed(f"docker bridge {dotted(172, 17, 0, 0)}/16  # {ALLOW_MARKER}: Docker default")


if __name__ == "__main__":
    unittest.main()

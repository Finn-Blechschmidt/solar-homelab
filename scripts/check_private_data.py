#!/usr/bin/env python3
"""Block identifying network and personal data from entering this public repo.

gitleaks catches credentials; this hook catches data that is not a secret
but would reveal the real environment: IP addresses, MAC addresses, tailnet
names, Telegram chat IDs and e-mail addresses.

Only documentation values are allowed:
  * IPv4: RFC 5737 (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24),
    loopback, 0.0.0.0/8, netmasks, multicast and a few public resolvers
  * MAC:  RFC 7042 documentation block 00:00:5E:00:53:xx
  * Tailnet: example.ts.net
  * E-mail: example domains and noreply addresses

A single line can be exempted with the marker ``private-data:allow``
(use sparingly and explain why in the same line).

Usage: check_private_data.py FILE [FILE ...]   (exit code 1 on findings)
"""

from __future__ import annotations

import ipaddress
import re
import sys
from pathlib import Path

ALLOW_MARKER = "private-data:allow"

ALLOWED_IPV4_NETWORKS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",  # "this network", also catches 4-part versions like 0.11.0.1
        "127.0.0.0/8",  # loopback
        "192.0.2.0/24",  # RFC 5737 TEST-NET-1
        "198.51.100.0/24",  # RFC 5737 TEST-NET-2
        "203.0.113.0/24",  # RFC 5737 TEST-NET-3
        "224.0.0.0/4",  # multicast
        "255.0.0.0/8",  # netmasks and broadcast
    )
]
ALLOWED_IPV4_ADDRESSES = {
    ipaddress.ip_address(a)
    for a in (
        "1.1.1.1",
        "1.0.0.1",
        "8.8.8.8",
        "8.8.4.4",
        "9.9.9.9",
        "100.100.100.100",  # Tailscale MagicDNS resolver, identical on every tailnet
    )
}

IPV4_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.]*\d)")
MAC_RE = re.compile(r"(?<![0-9A-Fa-f:-])((?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:-])")
TAILNET_RE = re.compile(r"\b((?:[a-z0-9-]+\.)*([a-z0-9-]+))\.ts\.net\b", re.IGNORECASE)
CHAT_ID_RE = re.compile(r"chat[_-]?id[\"']?\s*[:=]\s*[\"']?-?\d{5,}", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")

ALLOWED_EMAIL_DOMAINS = re.compile(
    r"^(?:.*\.)?(?:example\.(?:com|org|net)|example|invalid|localhost|test|users\.noreply\.github\.com)$",
    re.IGNORECASE,
)
ALLOWED_EMAILS = {"noreply@anthropic.com", "git@github.com"}
ALLOWED_MACS = {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"}


def _ipv4_finding(candidate: str) -> str | None:
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return None  # e.g. 999.1.1.1 or a version string
    if ip in ALLOWED_IPV4_ADDRESSES or any(ip in net for net in ALLOWED_IPV4_NETWORKS):
        return None
    return f"IPv4 address {candidate} (use 192.0.2.x / 198.51.100.x placeholders)"


def _mac_finding(candidate: str) -> str | None:
    normalized = candidate.lower().replace("-", ":")
    if normalized in ALLOWED_MACS or normalized.startswith("00:00:5e:00:53:"):
        return None
    return f"MAC address {candidate} (use 00:00:5E:00:53:xx placeholders)"


def check_line(line: str) -> list[str]:
    """Return human-readable findings for a single line of text."""
    if ALLOW_MARKER in line:
        return []

    findings: list[str] = []
    for match in IPV4_RE.finditer(line):
        if (finding := _ipv4_finding(match.group(1))) is not None:
            findings.append(finding)
    for match in MAC_RE.finditer(line):
        if (finding := _mac_finding(match.group(1))) is not None:
            findings.append(finding)
    for match in TAILNET_RE.finditer(line):
        if match.group(2).lower() != "example":
            findings.append(f"tailnet name {match.group(0)} (use example.ts.net)")
    if CHAT_ID_RE.search(line):
        findings.append("Telegram chat ID (keep it in a gitignored .env file)")
    for match in EMAIL_RE.finditer(line):
        address = match.group(0)
        if address.lower() in ALLOWED_EMAILS or ALLOWED_EMAIL_DOMAINS.match(match.group(1)):
            continue
        findings.append(f"e-mail address {address} (use an example.com address)")
    return findings


def check_file(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
        return []  # binary, directory or deleted file
    results = []
    for number, line in enumerate(text.splitlines(), start=1):
        results.extend(f"{path}:{number}: {finding}" for finding in check_line(line))
    return results


def main(argv: list[str]) -> int:
    findings = [f for arg in argv for f in check_file(Path(arg))]
    for finding in findings:
        print(finding, file=sys.stderr)
    if findings:
        print(
            f"\n{len(findings)} potential private value(s) found. Move real values to a "
            f"gitignored file or add '{ALLOW_MARKER}' with a reason.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

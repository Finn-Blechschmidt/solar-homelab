#!/usr/bin/python3
"""homelab-guard: known browsers only, a message for every sign-in, and a lock button.

Runs on the host, outside the encrypted data, and needs only Python's standard library.
Background: docs/adr/0012-login-read-confirmation-and-lock.md

* Caddy asks ``/gate`` before every request. Unknown browsers wait until the owner of the
  device has picked the right number in Telegram.
* Pocket ID sends its audit log to ``/events``. SSH sign-ins come from the journal.
* The lock button writes a request file; homelab-lock.service carries it out as root.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

log = logging.getLogger("homelab-guard")

MINUTE, HOUR, DAY = 60, 3600, 86400
PENDING = 10 * MINUTE  # time to confirm a new browser
MAX_PENDING = 3  # unconfirmed browsers per device within that time
BROWSER_UNUSED = 90 * DAY  # a browser is forgotten after this time
KEEP_EVENTS = 365 * DAY
SSH_QUIET = 10 * MINUTE  # one message for several connections in a row
STRANGER_QUIET = HOUR
MAX_BODY = 5_000_000
COOKIE = "__Host-guard"

# Events of Pocket ID that need no message. Everything that is not listed is reported.
SILENT = {"SIGN_IN", "SIGNED_OUT", "SESSION_REVOKED"}
APP_SIGN_IN = {"CLIENT_AUTHORIZATION", "NEW_CLIENT_AUTHORIZATION"}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "read": "🔓 {app} opened\nDevice: {device} · {agent}\nTime: {time}",
        "foreign": "⚠️ {app} opened with the account {person}, but on a device of {owner}\n"
        "Device: {device} · {agent}\nTime: {time}",
        "ssh": "🖥 Administrator signed in on the server\nDevice: {device}\nTime: {time}",
        "new": "🆕 A new browser wants access\nDevice: {device} · {agent}\nTime: {time}\n\n"
        "Is this you? Then tap the number that the browser shows.",
        "new_info": "🆕 {person} uses a new browser\nDevice: {device} · {agent}\nTime: {time}",
        "stranger": "⚠️ An unknown device tried to open the server\nDevice: {device}\nTime: {time}",
        "change": "⚠️ Sign-in settings changed: {what}\nAccount: {person}\nTime: {time}",
        "deny": "That wasn't me: lock",
        "lock": "🔒 Lock server",
        "confirm": "Yes, lock now",
        "cancel": "Cancel",
        "approved": "✅ Confirmed",
        "wrong": "❌ Wrong number, the browser stays locked out",
        "expired": "This request has expired",
        "locking": "🔒 {person} locks the server …",
        "locked": "🔒 Locked. All sign-ins are closed and the data is encrypted.\n\n"
        "Unlock (administrator):\n{hint}",
        "poweroff": "🔌 The data could not be closed, so the server switches itself off. "
        "Somebody has to switch it on again on site.",
        "unlocked": "🔓 The server is unlocked and running.",
        "boot": "🔌 The server has started, the data is still locked.\n\nUnlock:\n{hint}",
        "still": "⏳ The data is still locked, all applications stand still.\n\nUnlock:\n{hint}",
        "status": "Data: {state}\nConfirmed browsers: {browsers}\nSign-ins today: {today}",
        "page_title": "New browser",
        "page_wait": "Please confirm this browser in Telegram. Tap this number there:",
        "page_hint": "This page continues by itself.",
        "page_stranger": "This device is not known.",
        "page_many": "Too many requests from this device. Please try again in ten minutes.",
        "local": "local network",
        "unknown": "unknown",
    },
    "de": {
        "read": "🔓 {app} geöffnet\nGerät: {device} · {agent}\nZeit: {time}",
        "foreign": "⚠️ {app} geöffnet mit dem Konto {person}, aber auf einem Gerät von {owner}\n"
        "Gerät: {device} · {agent}\nZeit: {time}",
        "ssh": "🖥 Administrator hat sich am Server angemeldet\nGerät: {device}\nZeit: {time}",
        "new": "🆕 Ein neuer Browser möchte zugreifen\nGerät: {device} · {agent}\nZeit: {time}\n\n"
        "Bist du das? Dann tippe auf die Zahl, die der Browser zeigt.",
        "new_info": "🆕 {person} nutzt einen neuen Browser\nGerät: {device} · {agent}\nZeit: {time}",
        "stranger": "⚠️ Ein unbekanntes Gerät wollte auf den Server\nGerät: {device}\nZeit: {time}",
        "change": "⚠️ Anmeldung geändert: {what}\nKonto: {person}\nZeit: {time}",
        "deny": "Das war ich nicht: sperren",
        "lock": "🔒 Server sperren",
        "confirm": "Ja, jetzt sperren",
        "cancel": "Abbrechen",
        "approved": "✅ Bestätigt",
        "wrong": "❌ Falsche Zahl, der Browser bleibt ausgesperrt",
        "expired": "Diese Anfrage ist abgelaufen",
        "locking": "🔒 {person} sperrt den Server …",
        "locked": "🔒 Gesperrt. Alle Anmeldungen sind beendet, die Daten sind verschlüsselt.\n\n"
        "Entsperren (Administrator):\n{hint}",
        "poweroff": "🔌 Die Daten ließen sich nicht verschließen, deshalb schaltet sich der Server "
        "aus. Jemand muss ihn vor Ort wieder einschalten.",
        "unlocked": "🔓 Der Server ist entsperrt und läuft.",
        "boot": "🔌 Der Server ist wieder an, die Daten sind noch gesperrt.\n\nEntsperren:\n{hint}",
        "still": "⏳ Die Daten sind noch gesperrt, alle Anwendungen stehen still.\n\n"
        "Entsperren:\n{hint}",
        "status": "Daten: {state}\nBestätigte Browser: {browsers}\nAnmeldungen heute: {today}",
        "page_title": "Neuer Browser",
        "page_wait": "Bitte bestätige diesen Browser in Telegram. Tippe dort auf diese Zahl:",
        "page_hint": "Diese Seite geht danach von selbst weiter.",
        "page_stranger": "Dieses Gerät ist nicht bekannt.",
        "page_many": "Zu viele Anfragen von diesem Gerät. Bitte in zehn Minuten erneut versuchen.",
        "local": "lokales Netz",
        "unknown": "unbekannt",
    },
}
CHANGES = {
    "de": {
        "PASSKEY_ADDED": "neuer Passkey",
        "PASSKEY_REMOVED": "Passkey entfernt",
        "LOGIN_CODE_CREATED": "Einmal-Code zur Wiederherstellung erstellt",
        "TOKEN_SIGN_IN": "Anmeldung mit einem Einmal-Code statt Passkey",
        "REMOTE_SIGN_IN": "Anmeldung über ein anderes Gerät freigegeben",
        "ACCOUNT_CREATED": "neues Konto",
        "ADMIN_GRANTED": "Konto hat jetzt Admin-Rechte",
        "ADMIN_REVOKED": "Admin-Rechte entzogen",
        "ACCOUNT_DISABLED": "Konto gesperrt",
        "ACCOUNT_ENABLED": "Konto wieder aktiv",
        "ACCOUNT_DELETED": "Konto gelöscht",
        "EMAIL_CHANGED": "E-Mail-Adresse geändert",
        "API_KEY_CREATED": "neuer API-Schlüssel",
        "CLIENT_CREATED": "neue Anwendung",
        "CLIENT_UPDATED": "Anwendung geändert",
        "CLIENT_DELETED": "Anwendung entfernt",
        "CLIENT_SECRET_CREATED": "neuer Schlüssel für eine Anwendung",
        "CLIENT_SECRET_DELETED": "Schlüssel einer Anwendung entfernt",
    }
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Person:
    name: str
    chat_id: int
    tailscale_login: str
    login_user_id: str = ""
    admin: bool = False


@dataclass(frozen=True)
class Config:
    people: tuple[Person, ...]
    bot_token: str
    key: str
    language: str = "en"
    unlock_hint: str = "sudo homelab-data unlock"
    quiet_apps: frozenset[str] = frozenset()
    telegram_api: str = "https://api.telegram.org"
    listen: str = "0.0.0.0"  # the host firewall admits only the proxy's bridge
    port: int = 9099

    @classmethod
    def load(cls, path: Path) -> Config:
        raw = tomllib.loads(path.read_text())
        try:
            people = tuple(Person(**entry) for entry in raw.pop("person"))
            config = cls(people=people, quiet_apps=frozenset(raw.pop("quiet_apps", ())), **raw)
        except (KeyError, TypeError) as exc:
            raise ConfigError(f"{path}: {exc}") from exc
        if len(config.key) < 24:
            raise ConfigError("key needs at least 24 characters")
        if config.language not in TEXTS:
            raise ConfigError(f"unknown language {config.language}")
        if not any(person.admin for person in people):
            raise ConfigError("at least one person needs admin = true")
        for field in ("name", "chat_id", "tailscale_login"):
            values = [getattr(person, field) for person in people]
            if not all(values) or len(set(values)) != len(values):
                raise ConfigError(f"{field} must be set and different for every person")
        return config


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    login: str  # empty for tagged devices such as servers


def tailscale_whois(address: str) -> Device | None:
    """Ask the local Tailscale daemon which device has this address."""
    if not re.fullmatch(r"[0-9a-fA-F.:]{3,45}", address):
        return None
    result = subprocess.run(
        ["tailscale", "whois", "--json", address], capture_output=True, text=True, timeout=5
    )
    if result.returncode != 0:
        return None
    data = json.loads(result.stdout)
    node = data["Node"]
    login = "" if node.get("Tags") else data.get("UserProfile", {}).get("LoginName", "")
    return Device(node["StableID"], node["Name"].split(".")[0], login)


def describe_agent(agent: str) -> str:
    """'Firefox · macOS'. Only for display: a browser can claim to be anything."""
    browsers = (
        ("Edg", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("FxiOS/", "Firefox"),
        ("CriOS/", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
    )  # fmt: skip
    systems = (
        ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Mac OS X", "macOS"),
        ("Windows", "Windows"), ("Linux", "Linux"),
    )  # fmt: skip
    found = [next((name for mark, name in marks if mark in agent), "") for marks in (browsers, systems)]
    return " · ".join(filter(None, found)) or "?"


class Store:
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL,
        person TEXT NOT NULL, device TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS browsers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE,
        device_id TEXT NOT NULL, device TEXT NOT NULL, person TEXT NOT NULL, agent TEXT NOT NULL,
        code TEXT NOT NULL, created REAL NOT NULL, seen REAL NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending');
    CREATE TABLE IF NOT EXISTS outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, text TEXT NOT NULL,
        buttons TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """

    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript("PRAGMA journal_mode = WAL;" + self.SCHEMA)
        self.lock = threading.RLock()

    @contextmanager
    def together(self) -> Iterator[None]:
        """All changes or none, so that a crash cannot record a sign-in without its message."""
        with self.lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def run(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        with self.lock:
            return self._db.execute(sql, values).fetchall()

    def get(self, key: str, default: str = "") -> str:
        rows = self.run("SELECT value FROM meta WHERE key = ?", key)
        return rows[0]["value"] if rows else default

    def set(self, key: str, value: str) -> None:
        self.run("INSERT OR REPLACE INTO meta VALUES (?, ?)", key, value)

    def add_event(
        self, id: str, at: float, kind: str, person: str = "", device: str = "", detail: str = ""
    ) -> bool:
        """False if this event is known already."""
        with self.lock:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?)",
                (id, at, kind, person, device, detail),
            )
            return cursor.rowcount == 1


class TelegramError(Exception):
    def __init__(self, method: str, status: int | None) -> None:
        super().__init__(f"Telegram {method} failed: {status or 'no answer'}")
        self.permanent = status in (400, 403)


class Telegram:
    def __init__(self, token: str, api: str) -> None:
        self._base = f"{api}/bot{token}/"

    def call(self, method: str, **values: Any) -> Any:
        timeout = 20 + values.get("timeout", 0)  # "timeout" is Telegram's name for a long poll
        request = urllib.request.Request(
            self._base + method,
            json.dumps(values).encode(),
            {"Content-Type": "application/json"},
        )
        # Errors are raised without their cause: its text would contain the token.
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)["result"]
        except urllib.error.HTTPError as exc:
            status = exc.code
        except (OSError, ValueError, KeyError):
            status = None
        raise TelegramError(method, status) from None


class Guard:
    def __init__(
        self,
        config: Config,
        store: Store,
        telegram: Telegram,
        runtime: Path = Path("/run/homelab-guard"),
        state_file: Path = Path("/run/homelab-data/state"),
        boot_file: Path = Path("/proc/sys/kernel/random/boot_id"),
        whois: Callable[[str], Device | None] = tailscale_whois,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config, self.store, self.telegram = config, store, telegram
        self.runtime, self.state_file, self.boot_file = runtime, state_file, boot_file
        self.now = clock
        self._whois, self._devices = whois, {}
        self.texts = TEXTS[config.language]
        self.outbox_ready = threading.Event()

    # --- Helpers ----------------------------------------------------------

    def device(self, address: str) -> Device | None:
        known = self._devices.get(address)
        if known and self.now() < known[1]:
            return known[0]
        try:
            device = self._whois(address)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            log.error("whois failed: %s", type(exc).__name__)
            return None
        if len(self._devices) > 1000:
            self._devices.clear()
        self._devices[address] = (device, self.now() + (MINUTE if device else 5))
        return device

    def owner(self, device: Device | None) -> Person | None:
        login = device.login.lower() if device else ""
        return next((p for p in self.config.people if login == p.tailscale_login.lower()), None)

    def person(self, name: str) -> Person | None:
        return next((p for p in self.config.people if p.name == name), None)

    def clock_text(self, at: float) -> str:
        late = self.now() - at > 10 * MINUTE
        return time.strftime("%d.%m.%Y %H:%M" if late else "%H:%M", time.localtime(at))

    def send(
        self, people: Iterable[Person], text: str, buttons: list[list[tuple[str, str]]], **values: Any
    ) -> None:
        """Queue a message. It is sent as soon as Telegram answers, so an outage loses nothing."""
        if "at" in values:
            values["time"] = self.clock_text(values.pop("at"))
        body = self.texts[text].format(**values)
        keyboard = [[{"text": label, "callback_data": data} for label, data in row] for row in buttons]
        for person in people:
            self.store.run(
                "INSERT INTO outbox (chat_id, text, buttons, created) VALUES (?, ?, ?, ?)",
                person.chat_id, body, json.dumps(keyboard), self.now(),
            )  # fmt: skip
        self.outbox_ready.set()

    @property
    def deny_button(self) -> list[tuple[str, str]]:
        return [(self.texts["deny"], "lock")]

    @property
    def lock_button(self) -> list[tuple[str, str]]:
        return [(self.texts["lock"], "lock")]

    @property
    def admins(self) -> list[Person]:
        return [person for person in self.config.people if person.admin]

    def once(self, key: str, quiet: float) -> bool:
        """True at most once within ``quiet`` seconds."""
        with self.store.lock:
            if self.now() - float(self.store.get(key, "0")) < quiet:
                return False
            self.store.set(key, str(self.now()))
            return True

    # --- Known browsers ---------------------------------------------------

    def gate(self, address: str, token: str, agent: str, page: bool) -> tuple[int, str, str]:
        """Return status, page and new cookie for one request to an application."""
        device = self.device(address)
        person = self.owner(device)
        if device is None or person is None:
            name = device.name if device else self.texts["unknown"]
            if self.once(f"stranger:{device.id if device else ''}", STRANGER_QUIET):
                now = self.now()
                self.store.add_event(secrets.token_hex(8), now, "STRANGER", device=name, detail=address)
                self.send(self.config.people, "stranger", [self.lock_button], device=name, at=now)
            return 403, self.page("page_stranger"), ""

        with self.store.lock:
            now = self.now()
            rows = self.store.run(
                "SELECT * FROM browsers WHERE token_hash = ? AND device_id = ? AND person = ?",
                hashlib.sha256(token.encode()).hexdigest(), device.id, person.name,
            )  # fmt: skip
            browser = rows[0] if rows else None
            if browser and browser["state"] == "known" and now - browser["seen"] < BROWSER_UNUSED:
                if now - browser["seen"] > HOUR:
                    self.store.run("UPDATE browsers SET seen = ? WHERE id = ?", now, browser["id"])
                return 200, "", ""
            if not page:
                return 403, "", ""
            if browser and browser["state"] == "pending" and now - browser["created"] < PENDING:
                return 403, self.page("page_wait", browser["code"]), ""
            recent = self.store.run(
                "SELECT count(*) AS n FROM browsers WHERE device_id = ? AND state <> 'known'"
                " AND created > ?", device.id, now - PENDING,
            )  # fmt: skip
            if recent[0]["n"] >= MAX_PENDING:
                return 429, self.page("page_many"), ""
            return self.new_browser(device, person, describe_agent(agent), now)

    def new_browser(self, device: Device, person: Person, agent: str, now: float) -> tuple[int, str, str]:
        token = secrets.token_urlsafe(32)
        codes = secrets.SystemRandom().sample(range(10, 100), 3)
        code = str(codes[0])
        number = self.store.run(
            "INSERT INTO browsers (token_hash, device_id, device, person, agent, code, created, seen)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            hashlib.sha256(token.encode()).hexdigest(), device.id, device.name, person.name, agent,
            code, now, now,
        )[0]["id"]  # fmt: skip
        self.store.add_event(secrets.token_hex(8), now, "NEW_BROWSER", person.name, device.name, agent)
        values = {"device": device.name, "agent": agent, "at": now}
        # Several numbers, so that nobody confirms a request without looking at the browser.
        choice = [(str(c), f"ok:{number}:{c}") for c in sorted(codes)]
        self.send([person], "new", [choice, self.deny_button], **values)
        others = [p for p in self.config.people if p != person]
        self.send(others, "new_info", [self.lock_button], person=person.name, **values)
        return 403, self.page("page_wait", code), token

    def confirm_browser(self, person: Person, number: str, code: str) -> str:
        with self.store.lock:
            rows = self.store.run(
                "SELECT * FROM browsers WHERE id = ? AND person = ? AND state = 'pending'"
                " AND created > ?", int(number), person.name, self.now() - PENDING,
            )  # fmt: skip
            if not rows:
                return "expired"
            right = hmac.compare_digest(rows[0]["code"], code)
            self.store.run(
                "UPDATE browsers SET state = ?, seen = ? WHERE id = ?",
                "known" if right else "refused", self.now(), int(number),
            )  # fmt: skip
        self.store.add_event(
            secrets.token_hex(8), self.now(), "BROWSER_CONFIRMED" if right else "BROWSER_REFUSED",
            person.name, rows[0]["device"], rows[0]["agent"],
        )  # fmt: skip
        return "approved" if right else "wrong"

    def page(self, text: str, code: str = "") -> str:
        waiting = f"<p class=code>{html.escape(code)}</p><p>{self.texts['page_hint']}</p>" if code else ""
        refresh = '<meta http-equiv="refresh" content="3">' if code else ""
        return (
            f'<!doctype html><html lang="{self.config.language}"><head><meta charset="utf-8">{refresh}'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{self.texts['page_title']}</title><style>"
            "body{font:18px system-ui;max-width:26em;margin:15vh auto;padding:0 1em;text-align:center}"
            ".code{font-size:4em;font-weight:700;margin:.2em}"
            f"</style></head><body><p>{self.texts[text]}</p>{waiting}</body></html>"
        )

    # --- Sign-ins ---------------------------------------------------------

    def event(self, event: dict[str, Any]) -> None:
        """One entry of Pocket ID's audit log."""
        kind = str(event["eventType"])
        at = min(time_of(event.get("time", "")) or self.now(), self.now())
        user_id = event.get("targetUserId") or event.get("actorUserId") or ""
        account = next((p for p in self.config.people if user_id and p.login_user_id == user_id), None)
        address = event.get("clientIp", "")
        device = self.device(address) if address else None
        owner = self.owner(device)
        metadata = event.get("metadata") or {}
        app = str(metadata.get("clientName", ""))
        actor = str((event.get("attributes") or {}).get("actorName", ""))[:50]
        person = account.name if account else f"{actor} ({self.texts['unknown']})".strip()
        name = device.name if device else self.texts["unknown"]
        agent = describe_agent(event.get("userAgent", ""))
        with self.store.together():
            if not self.store.add_event(event["id"], at, kind, person, name, f"{app} {agent}".strip()):
                return
            if kind in SILENT or (kind in APP_SIGN_IN and app in self.config.quiet_apps):
                return
            # The first sign-in to an application is recorded twice in the same second.
            if kind in APP_SIGN_IN and not self.once(f"app:{user_id}:{address}:{agent}:{app}", 5):
                return
            values = {"device": name, "agent": agent, "at": at, "person": person}
            if kind in APP_SIGN_IN and account and account == owner:
                self.send([account], "read", [self.deny_button], app=app, **values)
            elif kind in APP_SIGN_IN:
                whose = owner.name if owner else self.texts["unknown"]
                self.send(
                    self.config.people, "foreign", [self.lock_button], app=app, owner=whose, **values
                )
            else:
                what = CHANGES.get(self.config.language, {}).get(kind, kind.replace("_", " ").lower())
                if app:
                    what += f" ({app})"
                self.send(self.config.people, "change", [self.lock_button], what=what, **values)

    def unreadable(self, line: bytes) -> None:
        """Report what cannot be understood, for example after an update of Pocket ID."""
        if self.store.add_event(hashlib.sha256(line).hexdigest(), self.now(), "UNREADABLE"):
            values = {"what": "?", "person": self.texts["unknown"], "at": self.now()}
            self.send(self.config.people, "change", [self.lock_button], **values)

    def ssh(self, cursor: str, at: float, message: str) -> None:
        match = re.match(r"Accepted \S+ for (\S+) from (\S+) port ", message)
        if not match:
            return
        device = self.device(match[2])
        name = device.name if device else f"{self.texts['local']} ({match[2]})"
        with self.store.together():
            if self.store.add_event(cursor, at, "SSH", match[1], name) and self.once(
                f"ssh:{match[1]}:{match[2]}", SSH_QUIET
            ):
                self.send(self.admins, "ssh", [self.deny_button], device=name, at=at)

    # --- Telegram ---------------------------------------------------------

    def update(self, update: dict[str, Any]) -> None:
        query = update.get("callback_query")
        message = query.get("message", {}) if query else update.get("message", {})
        sender = (query or message).get("from", {}).get("id")
        chat = message.get("chat", {})
        person = next((p for p in self.config.people if p.chat_id == sender), None)
        if person is None or chat.get("type") != "private" or chat.get("id") != sender:
            log.warning("ignored a message from the unknown chat %s", chat.get("id"))
            return
        if query:
            self.button(person, query, message)
        elif message.get("text", "").split("@")[0].strip().lower() in ("/lock", "/sperren"):
            self.send([person], "lock", [[self.confirm, self.cancel]])
        elif message.get("text", "").startswith("/"):
            self.status(person)

    @property
    def confirm(self) -> tuple[str, str]:
        return self.texts["confirm"], "lock!"

    @property
    def cancel(self) -> tuple[str, str]:
        return self.texts["cancel"], "cancel"

    def button(self, person: Person, query: dict[str, Any], message: dict[str, Any]) -> None:
        data, answer, keyboard = str(query.get("data", "")), "", None
        if data == "lock!":
            self.request_lock(person)  # first of all: Telegram may be slow
            keyboard = []
        elif data == "lock":
            keyboard = [[self.confirm, self.cancel]]
        elif data == "cancel":
            keyboard = [self.lock_button]
        elif match := re.fullmatch(r"ok:(\d{1,9}):(\d{2})", data):
            answer = self.texts[self.confirm_browser(person, match[1], match[2])]
            keyboard = [self.lock_button]
        try:
            self.telegram.call(
                "answerCallbackQuery", callback_query_id=query["id"], text=answer, show_alert=bool(answer)
            )
            if keyboard is not None and "message_id" in message:
                self.telegram.call(
                    "editMessageReplyMarkup",
                    chat_id=person.chat_id,
                    message_id=message["message_id"],
                    reply_markup={
                        "inline_keyboard": [
                            [{"text": label, "callback_data": value} for label, value in row]
                            for row in keyboard
                        ]
                    },
                )
        except TelegramError as exc:
            log.error("%s", exc)

    def request_lock(self, person: Person) -> None:
        (self.runtime / "lock").touch()
        log.warning("lock requested by %s", person.name)
        self.store.add_event(secrets.token_hex(8), self.now(), "LOCK_REQUESTED", person.name)
        self.send(self.config.people, "locking", [], person=person.name)
        self.store.set("state", "locking")  # so that the result is always reported

    def status(self, person: Person) -> None:
        browsers = self.store.run("SELECT count(*) AS n FROM browsers WHERE state = 'known'")[0]["n"]
        kinds = ", ".join("?" * len(APP_SIGN_IN))
        midnight = time.mktime((*time.localtime(self.now())[:3], 0, 0, 0, 0, 0, -1))
        today = self.store.run(
            f"SELECT count(*) AS n FROM events WHERE kind IN ({kinds}) AND at > ?",
            *APP_SIGN_IN, midnight,
        )[0]["n"]  # fmt: skip
        self.send(
            [person], "status", [self.lock_button],
            state=self.data_state(), browsers=browsers, today=today,
        )  # fmt: skip

    def flush_outbox(self) -> bool:
        """Send queued messages in order. False if Telegram did not answer."""
        for row in self.store.run("SELECT * FROM outbox ORDER BY id"):
            buttons = json.loads(row["buttons"])
            markup = {"reply_markup": {"inline_keyboard": buttons}} if buttons else {}
            try:
                self.telegram.call("sendMessage", chat_id=row["chat_id"], text=row["text"], **markup)
            except TelegramError as exc:
                log.error("%s", exc)
                if not exc.permanent:
                    return False
            self.store.run("DELETE FROM outbox WHERE id = ?", row["id"])
        return True

    # --- State of the encrypted data --------------------------------------

    def data_state(self) -> str:
        try:
            return self.state_file.read_text().strip()
        except OSError:
            return "locked"

    def watch_state(self) -> None:
        """Report changes, and remind once a day while the data is locked."""
        state, previous = self.data_state(), self.store.get("state")
        boot_id = self.boot_file.read_text().strip()
        restarted = boot_id != self.store.get("boot_id")
        hint = self.config.unlock_hint
        if state == "locked" and restarted:
            self.send(self.admins, "boot", [], hint=hint)
        elif state != previous and state in ("locked", "unlocked", "poweroff"):
            buttons = [self.lock_button] if state == "unlocked" else []
            self.send(self.config.people, state, buttons, hint=hint)
        elif state == "locked" and self.now() - float(self.store.get("reported", "0")) > DAY:
            self.send(self.admins, "still", [], hint=hint)
        else:
            return
        self.store.add_event(secrets.token_hex(8), self.now(), f"DATA_{state.upper()}")
        self.store.set("state", state)
        self.store.set("boot_id", boot_id)
        self.store.set("reported", str(self.now()))

    def clean_up(self) -> None:
        now = self.now()
        self.store.run("DELETE FROM events WHERE at < ?", now - KEEP_EVENTS)
        self.store.run("DELETE FROM browsers WHERE state <> 'known' AND created < ?", now - DAY)
        self.store.run("DELETE FROM browsers WHERE seen < ?", now - BROWSER_UNUSED)


def time_of(text: str) -> float | None:
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def make_server(guard: Guard) -> ThreadingHTTPServer:
    expected = f"Bearer {guard.config.key}".encode()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 15

        def reply(self, status: int, body: str = "", headers: dict[str, str] | None = None) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def allowed(self) -> bool:
            given = self.headers.get("Authorization", "").encode()
            if hmac.compare_digest(given, expected):
                return True
            self.close_connection = True
            self.reply(401)
            return False

        def do_GET(self) -> None:
            if not self.allowed():
                return
            if self.path.split("?")[0] != "/gate":
                self.reply(404)
                return
            cookies = self.headers.get("Cookie", "")
            token = re.search(rf"(?:^|;\s*){COOKIE}=([\w-]{{43}})(?:;|$)", cookies)
            page = self.headers.get("X-Forwarded-Method", "GET") == "GET" and "text/html" in (
                self.headers.get("Accept", "")
            )
            status, body, new = guard.gate(
                self.headers.get("X-Real-IP", ""),
                token[1] if token else "",
                self.headers.get("User-Agent", ""),
                page,
            )
            headers = {}
            if body:
                headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
            if new:
                headers["Set-Cookie"] = (
                    f"{COOKIE}={new}; Path=/; Max-Age={400 * DAY}; Secure; HttpOnly; SameSite=Lax"
                )
            self.reply(status, body, headers)

        def do_POST(self) -> None:
            if not self.allowed():
                return
            length = self.headers.get("Content-Length", "")
            if self.path != "/events" or not length.isdigit() or int(length) > MAX_BODY:
                self.close_connection = True
                self.reply(404)
                return
            for line in filter(None, self.rfile.read(int(length)).splitlines()):
                try:
                    guard.event(json.loads(line))
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    # An unreadable entry must not hide the following ones forever.
                    log.error("unreadable event: %s", type(exc).__name__)
                    guard.unreadable(line)
            self.reply(200)

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer((guard.config.listen, guard.config.port), Handler)
    server.daemon_threads = True
    return server


def poll_telegram(guard: Guard) -> None:
    while True:
        try:
            updates = guard.telegram.call(
                "getUpdates", timeout=50, offset=int(guard.store.get("offset", "0")),
                allowed_updates=["message", "callback_query"],
            )  # fmt: skip
        except TelegramError as exc:
            log.error("%s", exc)
            time.sleep(10)
            continue
        for update in updates:
            guard.store.set("offset", str(update["update_id"] + 1))
            guard.update(update)


def follow_ssh(guard: Guard) -> None:
    command = ["journalctl", "--follow", "--output=json", "-t", "sshd", "-t", "sshd-session"]
    cursor = guard.store.get("journal")
    command += [f"--after-cursor={cursor}"] if cursor else ["--lines=0"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        for line in process.stdout:
            entry = json.loads(line)
            message = entry.get("MESSAGE")
            if isinstance(message, str):
                at = int(entry["__REALTIME_TIMESTAMP"]) / 1e6
                guard.ssh(entry["__CURSOR"], at, message)
            guard.store.set("journal", entry["__CURSOR"])
    raise RuntimeError("journalctl ended")


def send_messages(guard: Guard) -> None:
    while True:
        guard.outbox_ready.wait(30)
        guard.outbox_ready.clear()
        while not guard.flush_outbox():
            time.sleep(5)


def watch(guard: Guard) -> None:
    ticks = 0
    while True:
        guard.watch_state()
        if ticks % HOUR == 0:
            guard.clean_up()
        ticks += 1
        time.sleep(1)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = Config.load(Path(os.environ.get("GUARD_CONFIG", "/etc/homelab/guard.toml")))
    except (OSError, ValueError) as exc:
        sys.exit(f"configuration error: {exc}")
    state = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/homelab-guard"))
    guard = Guard(config, Store(str(state / "guard.db")), Telegram(config.bot_token, config.telegram_api))
    server = make_server(guard)
    failed = threading.Event()

    def supervise(work: Callable[[Guard], None]) -> None:
        try:
            work(guard)
        except Exception:
            log.exception("%s stopped", work.__name__)
        failed.set()

    jobs = (poll_telegram, follow_ssh, send_messages, watch, lambda _: server.serve_forever())
    for job in jobs:
        threading.Thread(target=supervise, args=(job,), daemon=True).start()
    log.info("ready, port %s", config.port)
    failed.wait()
    sys.exit("a part of the guard stopped, restarting")  # systemd starts it again


if __name__ == "__main__":
    main()

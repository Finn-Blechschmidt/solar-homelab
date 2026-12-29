#!/usr/bin/python3
"""homelab-guard: known browsers only, a record of every sign-in, and the server page with the lock.

Runs on the host, outside the encrypted data, and needs only Python's standard library.
Background: docs/adr/0012-login-read-confirmation-and-lock.md, 0014-telegram-only-sends.md

* Caddy asks ``/gate`` before every request to an application. A new browser waits until somebody types
  its number on the server page, in a browser that is known already.
* ``tailscale serve`` passes the server page to the second port, without Docker. So the page also works
  while the data is locked.
* Pocket ID sends its audit log to ``/events``. SSH sign-ins come from the journal.
* Telegram only gets messages about sign-ins. Nothing is ever read from it.
* A lock request is a file; homelab-lock.service carries it out as root. Nothing here can unlock.

    homelab-guard                    run the service
    homelab-guard approve <number>   confirm a waiting browser, needed for the very first one
    homelab-guard browsers           list the browsers
    homelab-guard events [count]     list what happened
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import ipaddress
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
from urllib.parse import parse_qs

log = logging.getLogger("homelab-guard")

MINUTE, HOUR, DAY = 60, 3600, 86400
PENDING = 10 * MINUTE  # time to confirm a new browser
MAX_PENDING = 3  # unconfirmed browsers per device within that time
MAX_TRIES = 3  # wrong numbers before a browser is refused
BROWSER_UNUSED = 90 * DAY  # a browser is forgotten after this time
KEEP_EVENTS = 365 * DAY
KEEP_MESSAGES = DAY  # older ones are of no use any more
SSH_QUIET = 10 * MINUTE  # one message for several connections in a row
STRANGER_QUIET = HOUR
VISIT_QUIET = 30 * MINUTE  # a visit is recorded after a pause of this length
STREAM_DELAY = 10 * MINUTE  # time for a sign-in to arrive from the login after a visit
WHOIS_PATIENCE = 3 * MINUTE
LOCK_PATIENCE = 3 * MINUTE
STATUS_AGE = 15 * MINUTE
MAX_BODY = 5_000_000
COOKIE = "__Host-guard"

# Events of Pocket ID that need no message. Everything that is not listed is reported, so an update cannot
# add a way in that nobody hears about.
SILENT = {
    "SIGN_IN", "SIGNED_OUT", "SESSION_REVOKED", "CLIENT_AUTHORIZATION_REVOKED", "CLIENT_TOKENS_REVOKED",
    "API_KEY_REVOKED", "CLIENT_SECRET_DELETED", "EMAIL_VERIFIED",
}  # fmt: skip
APP_SIGN_IN = {"CLIENT_AUTHORIZATION", "NEW_CLIENT_AUTHORIZATION"}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        # Messages
        "read": "🔓 {app} opened\nPerson: {person}\nDevice: {device} · {agent}\nTime: {time}",
        "foreign": "⚠️ {app} opened with the account {person}, but on a device of {owner}\n"
        "Device: {device} · {agent}\nTime: {time}",
        "ssh": "🖥 Administrator signed in on the server\nDevice: {device}\nTime: {time}",
        "new": "🆕 A new browser is waiting for a confirmation\nPerson: {person}\n"
        "Device: {device} · {agent}\nTime: {time}",
        "confirmed": "✅ New browser confirmed by {by}\nPerson: {person}\n"
        "Device: {device} · {agent}\nTime: {time}",
        "stranger": "⚠️ An unknown device tried to open the server\nDevice: {device}\nTime: {time}",
        "change": "⚠️ Sign-in settings changed: {what}\nAccount: {person}\n"
        "Device: {device} · {agent}\nTime: {time}",
        # Waiting page
        "title": "Server",
        "wait": "This browser is new here. It needs a confirmation once.",
        "wait_how": "Open {address} in a browser that is confirmed already, your own or an "
        "administrator's, and type this number there:",
        "wait_first": "The very first browser is confirmed on the server: sudo homelab-guard approve {code}",
        "wait_hint": "This page continues by itself.",
        "stranger_page": "This device is not known.",
        "many": "Too many requests from this device. Please try again in ten minutes.",
        "unavailable": "The server cannot check your device at the moment. Please try again in a minute.",
        "closed": "The applications are not available at the moment. What is going on: {address}",
        # Server page
        "state_unlocked": "The server is running.",
        "state_starting": "The server is starting. This can take some minutes.",
        "state_start-failed": "The start failed. The applications are not available.",
        "state_locking": "The server is being locked …",
        "state_locked": "The server is locked. The data is closed, and nobody is signed in any more.",
        "state_lock-failed": "THE LOCK FAILED. The data may still be readable.",
        "state_poweroff": "The data could not be closed, so the server switches itself off.",
        "state_unknown": "The state of the data is not known.",
        "failed_help": "Call the administrator now. If nobody can be reached: unplug the server.",
        "unlock_help": "Unlock (administrator, with the data password):",
        "problems": "Problems",
        "no_problems": "No problems found.",
        "no_status": "The check of the server has not run for a while.",
        "backup": "Backup",
        "backup_local": "On the server",
        "backup_copy": "Copy at the second place",
        "backup_restore_test": "Last successful restore test",
        "never": "never",
        "apps": "Applications",
        "waiting": "New browsers",
        "waiting_help": "Only confirm a browser that you see in front of you, or whose owner you are talking "
        "to. Type the number that it shows.",
        "number": "Number",
        "approve": "Confirm",
        "refuse": "Refuse",
        "browsers": "Confirmed browsers",
        "this_browser": "this browser",
        "last_seen": "last used {time}",
        "remove": "Remove",
        "recent": "What happened",
        "recent_all": "everybody",
        "recent_own": "your own sign-ins",
        "lock": "Lock the server",
        "lock_help": "For an emergency, for example if somebody uses your account. All applications stop, "
        "everybody is signed out and the data is closed. Only the administrator can unlock.",
        "lock_ask": "Lock the server now?",
        "lock_yes": "Yes, lock now",
        "cancel": "Cancel",
        "m_approved": "The browser is confirmed.",
        "m_wrong": "Wrong number.",
        "m_refused": "The browser stays locked out.",
        "m_expired": "This request has expired.",
        "m_removed": "The browser is removed.",
        "m_locking": "The lock was requested.",
        "local": "local network",
        "unknown": "unknown",
        "server": "the server",
    },
    "de": {
        "read": "🔓 {app} geöffnet\nPerson: {person}\nGerät: {device} · {agent}\nZeit: {time}",
        "foreign": "⚠️ {app} geöffnet mit dem Konto {person}, aber auf einem Gerät von {owner}\n"
        "Gerät: {device} · {agent}\nZeit: {time}",
        "ssh": "🖥 Administrator hat sich am Server angemeldet\nGerät: {device}\nZeit: {time}",
        "new": "🆕 Ein neuer Browser wartet auf die Bestätigung\nPerson: {person}\n"
        "Gerät: {device} · {agent}\nZeit: {time}",
        "confirmed": "✅ Neuer Browser bestätigt von {by}\nPerson: {person}\n"
        "Gerät: {device} · {agent}\nZeit: {time}",
        "stranger": "⚠️ Ein unbekanntes Gerät wollte auf den Server\nGerät: {device}\nZeit: {time}",
        "change": "⚠️ Anmeldung geändert: {what}\nKonto: {person}\n"
        "Gerät: {device} · {agent}\nZeit: {time}",
        "title": "Server",
        "wait": "Dieser Browser ist hier neu. Er muss einmal bestätigt werden.",
        "wait_how": "Öffne {address} in einem Browser, der schon bestätigt ist, deinem eigenen oder dem eines "
        "Administrators, und gib dort diese Zahl ein:",
        "wait_first": "Der allererste Browser wird am Server bestätigt: sudo homelab-guard approve {code}",
        "wait_hint": "Diese Seite geht danach von selbst weiter.",
        "stranger_page": "Dieses Gerät ist nicht bekannt.",
        "many": "Zu viele Anfragen von diesem Gerät. Bitte in zehn Minuten erneut versuchen.",
        "unavailable": "Der Server kann dein Gerät gerade nicht prüfen. Bitte in einer Minute noch einmal "
        "versuchen.",
        "closed": "Die Anwendungen sind gerade nicht erreichbar. Was los ist, steht hier: {address}",
        "state_unlocked": "Der Server läuft.",
        "state_starting": "Der Server startet. Das kann einige Minuten dauern.",
        "state_start-failed": "Der Start ist fehlgeschlagen. Die Anwendungen sind nicht erreichbar.",
        "state_locking": "Der Server wird gesperrt …",
        "state_locked": "Der Server ist gesperrt. Die Daten sind verschlossen, niemand ist mehr angemeldet.",
        "state_lock-failed": "DIE SPERRE IST FEHLGESCHLAGEN. Die Daten sind vielleicht noch lesbar.",
        "state_poweroff": "Die Daten ließen sich nicht verschließen, deshalb schaltet sich der Server aus.",
        "state_unknown": "Der Zustand der Daten ist nicht bekannt.",
        "failed_help": "Ruf jetzt den Administrator an. Ist niemand erreichbar: Stecker des Servers ziehen.",
        "unlock_help": "Entsperren (Administrator, mit dem Passwort der Daten):",
        "problems": "Probleme",
        "no_problems": "Keine Probleme gefunden.",
        "no_status": "Die Prüfung des Servers ist seit einer Weile nicht gelaufen.",
        "backup": "Datensicherung",
        "backup_local": "Auf dem Server",
        "backup_copy": "Kopie am zweiten Ort",
        "backup_restore_test": "Letzte erfolgreiche Probe der Wiederherstellung",
        "never": "noch nie",
        "apps": "Anwendungen",
        "waiting": "Neue Browser",
        "waiting_help": "Bestätige nur einen Browser, den du vor dir siehst oder mit dessen Besitzer du gerade "
        "sprichst. Gib die Zahl ein, die er zeigt.",
        "number": "Zahl",
        "approve": "Bestätigen",
        "refuse": "Ablehnen",
        "browsers": "Bestätigte Browser",
        "this_browser": "dieser Browser",
        "last_seen": "zuletzt benutzt {time}",
        "remove": "Entfernen",
        "recent": "Was passiert ist",
        "recent_all": "alle",
        "recent_own": "deine eigenen Anmeldungen",
        "lock": "Server sperren",
        "lock_help": "Für den Notfall, zum Beispiel wenn jemand dein Konto benutzt. Alle Anwendungen halten an, "
        "alle werden abgemeldet und die Daten verschlossen. Nur der Administrator kann entsperren.",
        "lock_ask": "Den Server jetzt sperren?",
        "lock_yes": "Ja, jetzt sperren",
        "cancel": "Abbrechen",
        "m_approved": "Der Browser ist bestätigt.",
        "m_wrong": "Falsche Zahl.",
        "m_refused": "Der Browser bleibt ausgesperrt.",
        "m_expired": "Diese Anfrage ist abgelaufen.",
        "m_removed": "Der Browser ist entfernt.",
        "m_locking": "Die Sperre ist angefordert.",
        "local": "lokales Netz",
        "unknown": "unbekannt",
        "server": "dem Server",
    },
}
# Names of events. Pocket ID can send others, they are shown as they are.
EVENTS: dict[str, dict[str, str]] = {
    "en": {
        "CLIENT_AUTHORIZATION": "opened",
        "NEW_CLIENT_AUTHORIZATION": "opened for the first time",
        "SIGN_IN": "signed in",
        "SIGNED_OUT": "signed out",
        "VISIT": "visited",
        "SSH": "administrator signed in",
        "STRANGER": "unknown device",
        "NEW_BROWSER": "new browser waiting",
        "BROWSER_CONFIRMED": "browser confirmed",
        "BROWSER_REFUSED": "browser refused",
        "BROWSER_REMOVED": "browser removed",
        "LOCK_REQUESTED": "lock requested",
        "UNREADABLE": "unreadable message from the login",
        "PASSKEY_ADDED": "new passkey",
        "PASSKEY_REMOVED": "passkey removed",
        "LOGIN_CODE_CREATED": "one-time code created",
        "TOKEN_SIGN_IN": "signed in with a one-time code instead of a passkey",
        "REMOTE_SIGN_IN": "sign-in on another device approved",
        "ACCOUNT_CREATED": "new account",
        "ADMIN_GRANTED": "account is an administrator now",
        "ADMIN_REVOKED": "account is no administrator any more",
    },
    "de": {
        "CLIENT_AUTHORIZATION": "geöffnet",
        "NEW_CLIENT_AUTHORIZATION": "zum ersten Mal geöffnet",
        "SIGN_IN": "angemeldet",
        "SIGNED_OUT": "abgemeldet",
        "VISIT": "besucht",
        "SSH": "Administrator angemeldet",
        "STRANGER": "unbekanntes Gerät",
        "NEW_BROWSER": "neuer Browser wartet",
        "BROWSER_CONFIRMED": "Browser bestätigt",
        "BROWSER_REFUSED": "Browser abgelehnt",
        "BROWSER_REMOVED": "Browser entfernt",
        "LOCK_REQUESTED": "Sperre angefordert",
        "UNREADABLE": "unlesbare Meldung der Anmeldung",
        "DATA_UNLOCKED": "Server läuft",
        "DATA_STARTING": "Server startet",
        "DATA_START-FAILED": "Start fehlgeschlagen",
        "DATA_LOCKING": "Server wird gesperrt",
        "DATA_LOCKED": "Server gesperrt",
        "DATA_LOCK-FAILED": "Sperre fehlgeschlagen",
        "DATA_POWEROFF": "Server schaltet sich aus",
        "DATA_UNKNOWN": "Zustand unbekannt",
        "PASSKEY_ADDED": "neuer Passkey",
        "PASSKEY_REMOVED": "Passkey entfernt",
        "LOGIN_CODE_CREATED": "Einmal-Code erstellt",
        "TOKEN_SIGN_IN": "Anmeldung mit einem Einmal-Code statt Passkey",
        "REMOTE_SIGN_IN": "Anmeldung über ein anderes Gerät freigegeben",
        "DEVICE_CODE_AUTHORIZATION": "Anwendung auf einem anderen Gerät freigegeben",
        "NEW_DEVICE_CODE_AUTHORIZATION": "Anwendung auf einem anderen Gerät freigegeben",
        "ACCOUNT_CREATED": "neues Konto",
        "ADMIN_GRANTED": "Konto hat jetzt Admin-Rechte",
        "ADMIN_REVOKED": "Admin-Rechte entzogen",
        "ACCOUNT_DISABLED": "Konto gesperrt",
        "ACCOUNT_ENABLED": "Konto wieder aktiv",
        "ACCOUNT_DELETED": "Konto gelöscht",
        "EMAIL_CHANGED": "E-Mail-Adresse geändert",
        "API_KEY_CREATED": "neuer API-Schlüssel",
        "API_KEY_RENEWED": "API-Schlüssel verlängert",
        "CLIENT_CREATED": "neue Anwendung",
        "CLIENT_UPDATED": "Anwendung geändert",
        "CLIENT_DELETED": "Anwendung entfernt",
        "CLIENT_SECRET_CREATED": "neuer Schlüssel für eine Anwendung",
        "GROUP_MEMBER_ADDED": "Konto in eine Gruppe aufgenommen",
        "GROUP_MEMBER_REMOVED": "Konto aus einer Gruppe entfernt",
    },
}

STYLE = """
:root{color-scheme:light dark;--line:#8884;--box:#8881;--bad:#b3261e;--good:#1b7f3b;--main:#2459c4}
@media(prefers-color-scheme:dark){:root{--bad:#ff8a80;--good:#7ad99a;--main:#8fb2ff}}
body{font:17px/1.5 system-ui,sans-serif;max-width:42rem;margin:0 auto;padding:1.5rem 1rem 4rem}
h1{font-size:1.4rem;line-height:1.3;margin:0 0 1rem}h2{font-size:1.1rem;margin:2.2rem 0 .6rem}
p{margin:.5rem 0}ul{list-style:none;margin:0;padding:0}
li{border-top:1px solid var(--line);padding:.7rem 0;overflow-wrap:anywhere}
small{opacity:.75;display:block}code{background:var(--box);padding:.1em .3em;overflow-wrap:anywhere}
a{color:var(--main)}.apps a{font-weight:600}
.note{background:var(--box);border-radius:.5rem;padding:.7rem 1rem}
.good{color:var(--good)}.bad{color:var(--bad);font-weight:600}
form{display:inline-flex;flex-wrap:wrap;gap:.5rem;margin:.4rem .5rem 0 0;align-items:center}
button,input,.button{font:inherit;padding:.5rem .9rem;border-radius:.5rem;border:1px solid var(--line)}
input{width:7.5rem}button{background:var(--box);color:inherit;cursor:pointer}
.main{background:var(--main);color:Canvas;border-color:var(--main)}
.danger{background:var(--bad);color:Canvas;border-color:var(--bad)}
.center{text-align:center;padding-top:15vh}.code{font-size:3rem;font-weight:700;letter-spacing:.1em;margin:.5rem 0}
"""
# No scripts, nothing from other addresses, not inside a frame of another page.
CONTENT_POLICY = (
    "default-src 'none'; style-src 'sha256-"
    + base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
    + "'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
PAGE_HEADERS = {
    "Content-Security-Policy": CONTENT_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # Not "no-referrer": browsers would then send "Origin: null" with our own forms.
    "Referrer-Policy": "same-origin",
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Person:
    name: str
    tailscale_login: str
    login_user_id: str = ""
    chat_id: int = 0  # 0: no messages
    admin: bool = False


@dataclass(frozen=True)
class App:
    """An application on another port of the same address."""

    name: str
    port: int
    link: bool = True  # show it on the server page
    # Stays signed in for longer than the login does. A visit without a sign-in is normal there.
    long_session: bool = False


@dataclass(frozen=True)
class Config:
    people: tuple[Person, ...]
    gate_key: str  # Caddy
    events_key: str  # Pocket ID
    apps: tuple[App, ...] = ()
    bot_token: str = ""  # empty: no messages
    language: str = "en"
    unlock_hint: str = "sudo homelab-data unlock"
    quiet_apps: frozenset[str] = frozenset()
    encrypted: bool = True  # the role encrypted_data is in use: applications only while it says "unlocked"
    telegram_api: str = "https://api.telegram.org"
    listen: str = "0.0.0.0"  # the host firewall admits only the bridge of the proxy
    port: int = 9099
    page_port: int = 9098  # always on 127.0.0.1, for tailscale serve

    @classmethod
    def load(cls, path: Path) -> Config:
        raw = tomllib.loads(path.read_text())
        try:
            people = tuple(Person(**entry) for entry in raw.pop("person"))
            apps = tuple(App(**entry) for entry in raw.pop("app", ()))
            quiet = frozenset(raw.pop("quiet_apps", ()))
            config = cls(people=people, apps=apps, quiet_apps=quiet, **raw)
        except (KeyError, TypeError) as exc:
            raise ConfigError(f"{path}: {exc}") from exc
        if min(len(config.gate_key), len(config.events_key)) < 24:
            raise ConfigError("gate_key and events_key need at least 24 characters")
        if config.gate_key == config.events_key:
            raise ConfigError("gate_key and events_key must be different")
        if config.language not in TEXTS:
            raise ConfigError(f"unknown language {config.language}")
        if not any(person.admin for person in people):
            raise ConfigError("at least one person needs admin = true")
        for field in ("name", "tailscale_login"):
            values = [getattr(person, field) for person in people]
            if not all(values) or len(set(values)) != len(values):
                raise ConfigError(f"{field} must be set and different for every person")
        return config


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    login: str  # empty for tagged devices such as servers


class WhoisError(Exception):
    """Tailscale gave no answer. That is not the same as a device it does not know."""


def tailscale_whois(address: str) -> Device | None:
    """Ask the local Tailscale daemon which device has this address. None: it is not in the tailnet."""
    try:
        ipaddress.ip_address(address)
    except ValueError:
        return None
    try:
        result = subprocess.run(
            ["tailscale", "whois", "--json", address], capture_output=True, text=True, timeout=5
        )
        if result.returncode != 0:
            if "peer not found" in result.stderr:
                return None
            raise WhoisError(result.stderr.strip()[:200] or f"exit code {result.returncode}")
        data = json.loads(result.stdout)
        node = data["Node"]
        login = "" if node.get("Tags") else (data.get("UserProfile") or {}).get("LoginName", "")
        return Device(node["StableID"], node["Name"].split(".")[0], login)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise WhoisError(type(exc).__name__) from exc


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


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL,
        person TEXT NOT NULL, device TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS events_at ON events (at);
    CREATE TABLE IF NOT EXISTS browsers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE,
        device_id TEXT NOT NULL, device TEXT NOT NULL, person TEXT NOT NULL, agent TEXT NOT NULL,
        code TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, seen REAL NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending');
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, text TEXT NOT NULL,
        created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS quiet (key TEXT PRIMARY KEY, at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """

    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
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
    def __init__(self, status: int | None) -> None:
        super().__init__(f"Telegram: {status or 'no answer'}")
        self.permanent = status in (400, 403)


class Telegram:
    """Can send a text and nothing else."""

    def __init__(self, token: str, api: str) -> None:
        self._url = f"{api}/bot{token}/sendMessage"

    def send(self, chat_id: int, text: str) -> None:
        request = urllib.request.Request(
            self._url,
            json.dumps({"chat_id": chat_id, "text": text}).encode(),
            {"Content-Type": "application/json"},
        )
        # Errors are raised without their cause: its text would contain the token.
        try:
            with urllib.request.urlopen(request, timeout=20):
                return
        except urllib.error.HTTPError as exc:
            status = exc.code
        except OSError:
            status = None
        raise TelegramError(status) from None


class Guard:
    def __init__(
        self,
        config: Config,
        store: Store,
        telegram: Telegram | None,
        runtime: Path = Path("/run/homelab-guard"),
        state_file: Path = Path("/run/homelab-data/state"),
        status_file: Path = Path("/run/homelab-status/status.json"),
        whois: Callable[[str], Device | None] = tailscale_whois,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config, self.store, self.telegram = config, store, telegram
        self.runtime, self.state_file, self.status_file = runtime, state_file, status_file
        self.now = clock
        self._whois, self._devices = whois, {}
        self._whois_failed: tuple[float, str] | None = None  # since when, last address
        self._visits: dict[tuple[int, int], float] = {}
        self.texts = TEXTS[config.language]
        self.outbox_ready = threading.Event()

    # --- Helpers ----------------------------------------------------------

    def device(self, address: str) -> Device | None:
        """None: not a device of the tailnet. Raises WhoisError if that cannot be found out."""
        known = self._devices.get(address)
        if known and self.now() < known[1]:
            return known[0]
        try:
            device = self._whois(address)
        except WhoisError as exc:
            log.error("whois failed: %s", exc)
            self._whois_failed = (self._whois_failed or (self.now(),))[0], address
            raise
        self._whois_failed = None
        if len(self._devices) > 1000:
            self._devices.clear()
        self._devices[address] = (device, self.now() + (MINUTE if device else 5))
        return device

    def owner(self, device: Device | None) -> Person | None:
        login = device.login.lower() if device else ""
        return next((p for p in self.config.people if login == p.tailscale_login.lower()), None)

    def clock_text(self, at: float) -> str:
        late = abs(self.now() - at) > 10 * MINUTE
        return time.strftime("%d.%m.%Y %H:%M" if late else "%H:%M", time.localtime(at))

    def send(self, people: Iterable[Person | None], text: str, **values: Any) -> None:
        """Queue a message for these people and all administrators.

        It is sent as soon as Telegram answers, so an outage only delays it.
        """
        if self.telegram is None:
            return
        values["time"] = self.clock_text(values.pop("at"))
        body = self.texts[text].format(**values)
        named = [person for person in people if person]
        for person in self.config.people:
            if person.chat_id and (person.admin or person in named):
                self.store.run(
                    "INSERT INTO messages (chat_id, text, created) VALUES (?, ?, ?)",
                    person.chat_id, body, self.now(),
                )  # fmt: skip
        self.outbox_ready.set()

    def flush_outbox(self) -> bool:
        """Send queued messages in order. False if Telegram did not answer."""
        for row in self.store.run("SELECT * FROM messages ORDER BY id"):
            if self.now() - row["created"] < KEEP_MESSAGES:
                try:
                    self.telegram.send(row["chat_id"], row["text"])
                except TelegramError as exc:
                    log.error("%s", exc)
                    if not exc.permanent:
                        return False
            else:
                log.warning("dropped a message that could not be sent for a day")
            self.store.run("DELETE FROM messages WHERE id = ?", row["id"])
        return True

    def once(self, key: str, quiet: float) -> bool:
        """True at most once within ``quiet`` seconds."""
        with self.store.lock:
            rows = self.store.run("SELECT at FROM quiet WHERE key = ?", key)
            if rows and self.now() - rows[0]["at"] < quiet:
                return False
            self.store.run("INSERT OR REPLACE INTO quiet VALUES (?, ?)", key, self.now())
            return True

    def record(self, kind: str, person: str = "", device: str = "", detail: str = "") -> None:
        self.store.add_event(secrets.token_hex(8), self.now(), kind, person, device, detail)

    # --- Known browsers ---------------------------------------------------

    def identify(
        self, address: str, token: str, agent: str, page: bool, home: str
    ) -> tuple[Person, sqlite3.Row] | tuple[int, str, str]:
        """The person and the known browser, or the answer (status, page, new cookie) for everybody else."""
        try:
            device = self.device(address)
        except WhoisError:
            return 503, self.notice("unavailable") if page else "", ""
        person = self.owner(device)
        if device is None or person is None:
            name = device.name if device else self.texts["unknown"]
            if self.once(f"stranger:{device.id if device else ''}", STRANGER_QUIET):
                self.record("STRANGER", device=name, detail=address)
                self.send((), "stranger", device=name, at=self.now())
            return 403, self.notice("stranger_page") if page else "", ""

        with self.store.lock:
            now = self.now()
            rows = self.store.run(
                "SELECT * FROM browsers WHERE token_hash = ? AND device_id = ? AND person = ?",
                digest(token), device.id, person.name,
            )  # fmt: skip
            browser = rows[0] if rows else None
            if browser and browser["state"] == "known" and now - browser["seen"] < BROWSER_UNUSED:
                if now - browser["seen"] > HOUR:
                    self.store.run("UPDATE browsers SET seen = ? WHERE id = ?", now, browser["id"])
                return person, browser
            if not page:
                return 403, "", ""
            if browser and browser["state"] == "pending" and now - browser["created"] < PENDING:
                return 403, self.waiting_page(browser["code"], home), ""
            recent = self.store.run(
                "SELECT count(*) AS n FROM browsers WHERE device_id = ? AND state <> 'known'"
                " AND created > ?", device.id, now - PENDING,
            )  # fmt: skip
            if recent[0]["n"] >= MAX_PENDING:
                return 429, self.notice("many"), ""
            code, cookie = self.new_browser(device, person, describe_agent(agent))
            return 403, self.waiting_page(code, home), cookie

    def new_browser(self, device: Device, person: Person, agent: str) -> tuple[str, str]:
        token, now = secrets.token_urlsafe(32), self.now()
        used = {row["code"] for row in self.store.run("SELECT code FROM browsers WHERE state = 'pending'")}
        while (code := f"{secrets.randbelow(1_000_000):06}") in used:
            pass
        self.store.run(
            "INSERT INTO browsers (token_hash, device_id, device, person, agent, code, created, seen)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            digest(token), device.id, device.name, person.name, agent, code, now, now,
        )  # fmt: skip
        self.record("NEW_BROWSER", person.name, device.name, agent)
        # Without the number: it is only on the screen of the new browser.
        self.send([person], "new", person=person.name, device=device.name, agent=agent, at=now)
        return code, token

    def pending(self, person: Person | None) -> list[sqlite3.Row]:
        """Waiting browsers that this person may confirm. None: everything, for root on the host."""
        rows = self.store.run(
            "SELECT * FROM browsers WHERE state = 'pending' AND created > ? ORDER BY id",
            self.now() - PENDING,
        )
        return [row for row in rows if person is None or person.admin or row["person"] == person.name]

    def decide(self, person: Person | None, number: int, code: str | None) -> str:
        """Confirm a waiting browser with its number, or refuse it (code None)."""
        with self.store.lock:
            row = next((row for row in self.pending(person) if row["id"] == number), None)
            if row is None:
                return "expired"
            right = code is not None and hmac.compare_digest(row["code"].encode(), code.encode())
            if code is not None and not right and row["tries"] + 1 < MAX_TRIES:
                self.store.run("UPDATE browsers SET tries = tries + 1 WHERE id = ?", number)
                return "wrong"
            self.store.run(
                "UPDATE browsers SET state = ?, seen = ? WHERE id = ?",
                "known" if right else "refused", self.now(), number,
            )  # fmt: skip
        by = person.name if person else self.texts["server"]
        values = {"person": row["person"], "device": row["device"]}
        kind = "BROWSER_CONFIRMED" if right else "BROWSER_REFUSED"
        self.record(kind, **values, detail=f"{row['agent']} ({by})")
        if not right:
            return "refused"
        owner = next((p for p in self.config.people if p.name == row["person"]), None)
        self.send([owner], "confirmed", **values, agent=row["agent"], by=by, at=self.now())
        return "approved"

    def known(self, person: Person | None) -> list[sqlite3.Row]:
        rows = self.store.run("SELECT * FROM browsers WHERE state = 'known' ORDER BY person, seen DESC")
        return [row for row in rows if person is None or person.admin or row["person"] == person.name]

    def remove(self, person: Person, number: int) -> str:
        row = next((row for row in self.known(person) if row["id"] == number), None)
        if row is None:
            return "expired"
        self.store.run("DELETE FROM browsers WHERE id = ?", number)
        self.record("BROWSER_REMOVED", row["person"], row["device"], f"{row['agent']} ({person.name})")
        return "removed"

    # --- Requests to applications -----------------------------------------

    def gate(
        self, address: str, token: str, agent: str, page: bool, host: str = ""
    ) -> tuple[int, str, str]:
        """Return status, page and new cookie for one request to an application."""
        name, _, port = host.partition(":")
        home = f"https://{name}/" if name else "/"
        who = self.identify(address, token, agent, page, home)
        if not isinstance(who[0], Person):
            return who
        person, browser = who
        # Old sessions are valid until homelab-data has ended them. Until then nobody gets through, whatever
        # tailscale serve does.
        if self.config.encrypted and self.data_state() != "unlocked":
            return 503, self.notice("closed", home) if page else "", ""
        if page:
            self.visit(person, browser, int(port) if port.isdecimal() else 443)
        return 200, "", ""

    def visit(self, person: Person, browser: sqlite3.Row, port: int) -> None:
        """Record it here as well, in case the audit log of the login does not arrive."""
        now, key = self.now(), (browser["id"], port)
        last, self._visits[key] = self._visits.get(key, 0), now
        if now - last > VISIT_QUIET:
            app = next((app for app in self.config.apps if app.port == port), App(f"Port {port}", port))
            self.record("VISIT", person.name, browser["device"], app.name)
            if not app.long_session:
                self.store.run("INSERT OR REPLACE INTO quiet VALUES (?, ?)", f"visit:{now}", now)

    def stream_silent(self) -> bool:
        """Visits at two different times, and the login has not reported anything since the first one."""
        heard = float(self.store.get("stream", "0"))
        rows = self.store.run(
            "SELECT min(at) AS first, max(at) AS last FROM quiet WHERE key LIKE 'visit:%' AND at > ? AND at < ?",
            heard, self.now() - STREAM_DELAY,
        )  # fmt: skip
        return rows[0]["first"] is not None and rows[0]["last"] - rows[0]["first"] > STREAM_DELAY

    # --- Sign-ins ---------------------------------------------------------

    def event(self, event: dict[str, Any]) -> None:
        """One entry of Pocket ID's audit log."""
        kind = str(event["eventType"])
        at = min(time_of(event.get("time", "")) or self.now(), self.now())
        user_id = event.get("targetUserId") or event.get("actorUserId") or ""
        account = next((p for p in self.config.people if user_id and p.login_user_id == user_id), None)
        address = event.get("clientIp", "")
        checked = True
        try:
            device = self.device(address) if address else None
        except WhoisError:
            device, checked = None, False
        owner = self.owner(device)
        app = str((event.get("metadata") or {}).get("clientName", ""))[:100]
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
            # Without an answer from Tailscale nobody knows whose device it was. That is no alarm by itself.
            if kind in APP_SIGN_IN and account and (account == owner or not checked):
                self.send([account], "read", app=app, **values)
            elif kind in APP_SIGN_IN:
                whose = owner.name if owner else self.texts["unknown"]
                self.send([account], "foreign", app=app, owner=whose, **values)
            else:
                what = self.event_name(kind) + (f" ({app})" if app else "")
                self.send([account], "change", what=what, **values)

    def event_name(self, kind: str) -> str:
        names = EVENTS[self.config.language]
        return names.get(kind) or kind.removeprefix("DATA_").replace("_", " ").lower()

    def unreadable(self, line: bytes) -> None:
        """Report what cannot be understood, for example after an update of Pocket ID."""
        if self.store.add_event(hashlib.sha256(line).hexdigest(), self.now(), "UNREADABLE"):
            unknown = self.texts["unknown"]
            self.send((), "change", what="?", person=unknown, device=unknown, agent="?", at=self.now())

    def ssh(self, cursor: str, at: float, message: str) -> None:
        match = re.match(r"Accepted \S+ for (\S+) from (\S+) port ", message)
        if not match:
            return
        try:
            device = self.device(match[2])
            name = device.name if device else f"{self.texts['local']} ({match[2]})"
        except WhoisError:
            name = self.texts["unknown"]
        with self.store.together():
            if self.store.add_event(cursor, at, "SSH", match[1], name) and self.once(
                f"ssh:{match[1]}:{match[2]}", SSH_QUIET
            ):
                self.send((), "ssh", device=name, at=at)

    # --- State and lock ---------------------------------------------------

    def data_state(self) -> str:
        """What homelab-data says. A missing answer is never taken for "locked"."""
        try:
            state = self.state_file.read_text().strip()
        except OSError:
            return "unknown"
        return state if f"state_{state}" in self.texts else "unknown"

    def state_since(self) -> float:
        try:
            return self.state_file.stat().st_mtime
        except OSError:
            return 0

    def request_lock(self, person: Person) -> None:
        (self.runtime / "lock").touch()
        log.warning("lock requested by %s", person.name)
        self.record("LOCK_REQUESTED", person.name)
        self.store.set("lock", str(self.now()))

    def shown_state(self) -> str:
        """The state for people: a lock that does not happen must never look like one."""
        state, requested = self.data_state(), float(self.store.get("lock", "0"))
        if requested and state not in ("locked", "poweroff"):
            failed = state == "lock-failed" and self.state_since() >= requested
            return "lock-failed" if failed or self.now() - requested > LOCK_PATIENCE else "locking"
        return state

    def watch(self) -> None:
        """Once a second"""
        state = self.data_state()
        requested = float(self.store.get("lock", "0"))
        # "unlocked" that is newer than the request: an administrator has started the server since then.
        if requested and (state == "locked" or (state == "unlocked" and self.state_since() > requested)):
            self.store.set("lock", "0")
        if state != self.store.get("state"):
            self.store.set("state", state)
            self.record(f"DATA_{state.upper()}")

    def problems(self) -> list[str]:
        """For homelab-status, which has the texts"""
        found = []
        if self._whois_failed:
            since, address = self._whois_failed
            try:
                self.device(address)
            except WhoisError:
                if self.now() - since > WHOIS_PATIENCE:
                    found.append("whois")
        if self.stream_silent():
            found.append("login-silent")
        if self.shown_state() == "lock-failed":
            found.append("lock-failed")
        oldest = self.store.run("SELECT min(created) AS at FROM messages")[0]["at"]
        if oldest and self.now() - oldest > HOUR:
            found.append("messages")
        return found

    def write_health(self) -> None:
        text = json.dumps({"at": iso_time(self.now()), "problems": self.problems()})
        new = self.runtime / "health.new"
        new.write_text(text)
        new.replace(self.runtime / "health.json")

    def clean_up(self) -> None:
        now = self.now()
        self.store.run("DELETE FROM events WHERE at < ?", now - KEEP_EVENTS)
        self.store.run("DELETE FROM quiet WHERE at < ?", now - 14 * DAY)
        self.store.run("DELETE FROM browsers WHERE state <> 'known' AND created < ?", now - DAY)
        self.store.run("DELETE FROM browsers WHERE seen < ?", now - BROWSER_UNUSED)

    # --- Pages ------------------------------------------------------------

    def frame(self, body: str, refresh: int = 0, center: bool = False) -> str:
        again = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
        return (
            f'<!doctype html><html lang="{self.config.language}"><head><meta charset="utf-8">{again}'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{self.texts['title']}</title><style>{STYLE}</style></head>"
            f"<body{' class=center' if center else ''}>{body}</body></html>"
        )

    def notice(self, text: str, home: str = "") -> str:
        address = f'<a href="{esc(home)}">{esc(home)}</a>'
        return self.frame(f"<p>{self.texts[text].format(address=address)}</p>", center=True)

    def waiting_page(self, code: str, home: str) -> str:
        t = self.texts
        body = (
            f"<h1>{t['wait']}</h1><p>{t['wait_how'].format(address=f'<b>{esc(home)}</b>')}</p>"
            f"<p class=code>{esc(code)}</p><p>{t['wait_hint']}</p>"
            f"<p><small>{t['wait_first'].format(code=esc(code))}</small></p>"
        )
        return self.frame(body, refresh=3, center=True)

    def lock_page(self) -> str:
        t = self.texts
        body = (
            f"<h1>{t['lock_ask']}</h1><p>{t['lock_help']}</p>"
            f"<form method=post action=/lock><button class=danger>{t['lock_yes']}</button></form>"
            f'<a class=button href="/">{t["cancel"]}</a>'
        )
        return self.frame(body)

    def status(self) -> dict[str, Any] | None:
        """What homelab-status wrote, or None if that is missing, old or damaged."""
        try:
            status = json.loads(self.status_file.read_text())
            if self.now() - time_of(status["at"]) > STATUS_AGE:
                return None
            [problem["text"] for problem in status["problems"]]
            return status
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def server_page(self, person: Person, browser: sqlite3.Row, host: str, message: str = "") -> str:
        t, state, host = self.texts, self.shown_state(), host.partition(":")[0]
        parts = []
        if f"m_{message}" in t:
            parts.append(f"<p class=note>{t[f'm_{message}']}</p>")
        mood = {"unlocked": "good", "starting": "", "locking": "", "locked": ""}.get(state, "bad")
        if state != "unknown" or self.config.encrypted:
            parts.append(f'<h1 class="{mood}">{t[f"state_{state}"]}</h1>')
        if state == "lock-failed":
            parts.append(f"<p class=bad>{t['failed_help']}</p>")
        if state in ("locked", "start-failed"):
            parts.append(f"<p>{t['unlock_help']}<br><code>{esc(self.config.unlock_hint)}</code></p>")
        if self.config.encrypted and state not in ("locked", "locking", "poweroff"):
            # At the top: in an emergency nobody should have to search for it. The next page explains it and asks.
            parts.append(f'<p><a class=button href="/lock">{t["lock"]}</a></p>')

        if waiting := self.pending(person):
            rows = "".join(
                f"<li><b>{esc(row['person'])}</b> · {esc(row['device'])} · {esc(row['agent'])}"
                f"<small>{self.clock_text(row['created'])}</small>"
                f"<form method=post action=/approve><input type=hidden name=id value={row['id']}>"
                f'<input name=code inputmode=numeric pattern="[0-9]{{6}}" maxlength=6 required '
                f'autocomplete=off placeholder="{t["number"]}" aria-label="{t["number"]}">'
                f"<button class=main>{t['approve']}</button></form>"
                f"<form method=post action=/refuse><input type=hidden name=id value={row['id']}>"
                f"<button>{t['refuse']}</button></form></li>"
                for row in waiting
            )
            parts.append(f"<h2>{t['waiting']}</h2><p>{t['waiting_help']}</p><ul>{rows}</ul>")

        apps = [app for app in self.config.apps if app.link]
        if apps and (state == "unlocked" or not self.config.encrypted):
            links = "".join(f'<li><a href="https://{esc(host)}:{a.port}/">{esc(a.name)}</a></li>' for a in apps)
            parts.append(f"<h2>{t['apps']}</h2><ul class=apps>{links}</ul>")

        status = self.status()
        parts.append(f"<h2>{t['problems']}</h2>")
        if status is None:
            parts.append(f"<p class=bad>{t['no_status']}</p>")
        elif status["problems"]:
            rows = "".join(f"<li>{esc(str(problem['text']))}</li>" for problem in status["problems"])
            parts.append(f"<ul>{rows}</ul>")
        else:
            parts.append(f"<p class=good>{t['no_problems']}</p>")
        if status:
            times = status.get("backup") or {}
            rows = "".join(
                f"<li>{t[f'backup_{key}']}: {self.clock_text(at) if (at := time_of(times.get(key))) else t['never']}"
                "</li>"
                for key in ("local", "copy", "restore_test")
            )
            parts.append(f"<h2>{t['backup']}</h2><ul>{rows}</ul>")

        rows = "".join(
            f"<li>{esc(row['person'])} · {esc(row['device'])} · {esc(row['agent'])}"
            f"<small>{t['this_browser'] if row['id'] == browser['id'] else ''} "
            f"{t['last_seen'].format(time=self.clock_text(row['seen']))}</small>"
            f"<form method=post action=/remove><input type=hidden name=id value={row['id']}>"
            f"<button>{t['remove']}</button></form></li>"
            for row in self.known(person)
        )
        parts.append(f"<h2>{t['browsers']}</h2><ul>{rows}</ul>")

        rows = "".join(
            f"<li>{self.event_text(row)}<small>{self.clock_text(row['at'])}</small></li>"
            for row in self.events(person, 40)
        )
        whose = t["recent_all"] if person.admin else t["recent_own"]
        parts.append(f"<h2>{t['recent']} ({whose})</h2><ul>{rows}</ul>")

        return self.frame("".join(parts), refresh=5 if state in ("starting", "locking") else 0)

    def events(self, person: Person | None, count: int) -> list[sqlite3.Row]:
        everything = person is None or person.admin
        return self.store.run(
            "SELECT * FROM events WHERE ? OR person = ? ORDER BY at DESC, rowid DESC LIMIT ?",
            everything, "" if everything else person.name, count,
        )  # fmt: skip

    def event_text(self, row: sqlite3.Row) -> str:
        details = " · ".join(esc(row[field]) for field in ("person", "device", "detail") if row[field])
        return f"<b>{esc(self.event_name(row['kind']))}</b> {details}"


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def time_of(text: Any) -> float | None:
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


def iso_time(at: float) -> str:
    return datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")


# --- Web servers ----------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15
    guard: Guard

    def reply(self, status: int, body: str = "", headers: dict[str, str] | None = None) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def refuse(self, status: int) -> None:
        """Without reading the rest of the request"""
        self.close_connection = True
        self.reply(status)

    def answer(self, status: int, page: str, cookie: str) -> None:
        headers = dict(PAGE_HEADERS)
        if cookie:
            headers["Set-Cookie"] = (
                f"{COOKIE}={cookie}; Path=/; Max-Age={400 * DAY}; Secure; HttpOnly; SameSite=Lax"
            )
        self.reply(status, page, headers)

    def token(self) -> str:
        cookies = self.headers.get("Cookie", "")
        token = re.search(rf"(?:^|;\s*){COOKIE}=([\w-]{{43}})(?:;|$)", cookies)
        return token[1] if token else ""

    def body(self, limit: int) -> bytes | None:
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > limit or "Transfer-Encoding" in self.headers:
            return None
        return self.rfile.read(int(length))

    def log_message(self, *_: Any) -> None:
        pass


class ProxyHandler(Handler):
    """For Caddy and Pocket ID, reachable from their bridge only. Each has its own key."""

    def allowed(self, key: str) -> bool:
        given = self.headers.get("Authorization", "").encode()
        return hmac.compare_digest(given, f"Bearer {key}".encode())

    def do_GET(self) -> None:
        if not self.allowed(self.guard.config.gate_key):
            self.refuse(401)
            return
        if self.path.split("?")[0] != "/gate":
            self.reply(404)
            return
        page = self.headers.get("X-Forwarded-Method", "GET") == "GET" and "text/html" in (
            self.headers.get("Accept", "")
        )
        host = self.headers.get("X-Forwarded-Host", "")
        status, body, cookie = self.guard.gate(
            self.headers.get("X-Real-IP", ""), self.token(), self.headers.get("User-Agent", ""), page,
            host if re.fullmatch(r"[\w.-]+(:\d{1,5})?", host) else "",
        )  # fmt: skip
        self.answer(status, body, cookie)

    def do_POST(self) -> None:
        if not self.allowed(self.guard.config.events_key):
            self.refuse(401)
            return
        if self.path != "/events" or (body := self.body(MAX_BODY)) is None:
            self.refuse(404)
            return
        self.guard.store.set("stream", str(self.guard.now()))
        for line in filter(None, body.splitlines()):
            try:
                self.guard.event(json.loads(line))
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                # An unreadable entry must not hide the following ones forever.
                log.error("unreadable event: %s", type(exc).__name__)
                self.guard.unreadable(line)
        self.reply(200)


class PageHandler(Handler):
    """The server page, behind ``tailscale serve`` on 127.0.0.1.

    tailscaled replaces X-Forwarded-For with the address of the device, whatever the browser sent
    (addProxyForwardedHeaders in ipn/ipnlocal/serve.go). Nothing else may reach this port.
    """

    def who(self, page: bool) -> tuple[Person, sqlite3.Row] | None:
        """The person with a known browser. Everybody else has got an answer already."""
        addresses = self.headers.get_all("X-Forwarded-For") or []
        self.host = self.headers.get("Host", "")
        if len(addresses) != 1 or not re.fullmatch(r"[a-zA-Z0-9.-]+(:\d{1,5})?", self.host):
            self.refuse(400)
            return None
        home = f"https://{self.host}/"
        who = self.guard.identify(
            addresses[0].strip(), self.token(), self.headers.get("User-Agent", ""), page, home
        )
        if isinstance(who[0], Person):
            return who
        self.close_connection = self.command != "GET"
        self.answer(*who)
        return None

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path not in ("/", "/lock"):
            self.answer(404, "", "")
        elif who := self.who("text/html" in self.headers.get("Accept", "")):
            message = parse_qs(query).get("m", [""])[0]
            page = self.guard.lock_page() if path == "/lock" else self.guard.server_page(*who, self.host, message)
            self.answer(200, page, "")

    def do_POST(self) -> None:
        # The applications are on other ports of the same host. For cookies that is the same site, only
        # the origin tells them apart.
        origin, site = self.headers.get("Origin", ""), self.headers.get("Sec-Fetch-Site", "same-origin")
        if origin != f"https://{self.headers.get('Host', '')}" or site != "same-origin":
            self.refuse(403)
            return
        if not (who := self.who(page=False)):
            return
        person, _ = who
        if (body := self.body(1000)) is None:
            self.refuse(400)
            return
        form = parse_qs(body.decode("ascii", "replace"))
        number = form.get("id", [""])[0]
        number = int(number) if re.fullmatch(r"[0-9]{1,9}", number) else 0
        code = re.sub(r"\s", "", form.get("code", [""])[0])
        match self.path:
            case "/approve":
                message = self.guard.decide(person, number, code)
            case "/refuse":
                message = self.guard.decide(person, number, None)
            case "/remove":
                message = self.guard.remove(person, number)
            case "/lock" if self.guard.config.encrypted:
                self.guard.request_lock(person)
                message = "locking"
            case _:
                self.answer(404, "", "")
                return
        self.reply(303, headers=PAGE_HEADERS | {"Location": f"/?m={message}"})


def make_server(guard: Guard, handler: type[Handler], address: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((address, port), type(handler.__name__, (handler,), {"guard": guard}))
    server.daemon_threads = True
    return server


# --- Service --------------------------------------------------------------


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
        while guard.telegram and not guard.flush_outbox():
            time.sleep(5)


def watch(guard: Guard) -> None:
    ticks = 0
    while True:
        guard.watch()
        if ticks % 30 == 0:
            guard.write_health()
        if ticks % HOUR == 0:
            guard.clean_up()
        ticks += 1
        time.sleep(1)


def serve(guard: Guard) -> None:
    config = guard.config
    servers = [
        make_server(guard, ProxyHandler, config.listen, config.port),
        make_server(guard, PageHandler, "127.0.0.1", config.page_port),
    ]
    failed = threading.Event()

    def supervise(work: Callable[[], None], name: str) -> None:
        try:
            work()
        except Exception:
            log.exception("%s stopped", name)
        failed.set()

    jobs = [(server.serve_forever, f"port {server.server_port}") for server in servers]
    jobs += [(lambda job=job: job(guard), job.__name__) for job in (follow_ssh, send_messages, watch)]
    for job in jobs:
        threading.Thread(target=supervise, args=job, daemon=True).start()
    log.info("ready, ports %s and %s", config.port, config.page_port)
    failed.wait()
    sys.exit("a part of the guard stopped, restarting")  # systemd starts it again


def command_line(guard: Guard, command: str, *arguments: str) -> int:
    """For root on the host"""

    def when(at: float) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(at))

    match command, *arguments:
        case ["approve", code]:
            row = next((row for row in guard.pending(None) if row["code"] == code), None)
            if row is None:
                print("No browser is waiting with this number. It is valid for ten minutes.")
                return 1
            guard.decide(None, row["id"], code)
            print(f"confirmed: {row['person']}, {row['device']}, {row['agent']}")
        case ["browsers"]:
            for row in guard.pending(None) + guard.known(None):
                print(row["state"], when(row["seen"]), row["person"], row["device"], row["agent"], sep=" | ")
        case ["events", *count] if len(count) < 2 and all(c.isdecimal() for c in count):
            for row in guard.events(None, int(count[0]) if count else 50):
                print(when(row["at"]), row["kind"], row["person"], row["device"], row["detail"], sep=" | ")
        case _:
            print("usage: homelab-guard [approve <number> | browsers | events [count]]", file=sys.stderr)
            return 2
    return 0


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    state = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/homelab-guard"))
    try:
        config = Config.load(Path(os.environ.get("GUARD_CONFIG", "/etc/homelab/guard.toml")))
        if len(sys.argv) > 1 and os.geteuid() == 0:
            # Continue as the user of the service, so that no file ends up belonging to root.
            owner = state.stat()
            os.setgroups([])
            os.setgid(owner.st_gid)
            os.setuid(owner.st_uid)
        store = Store(str(state / "guard.db"))
    except PermissionError:
        sys.exit("run it as root")
    except (OSError, ValueError, sqlite3.Error) as exc:
        sys.exit(f"configuration error: {exc}")
    telegram = Telegram(config.bot_token, config.telegram_api) if config.bot_token else None
    guard = Guard(config, store, telegram)
    if len(sys.argv) > 1:
        sys.exit(command_line(guard, *sys.argv[1:]))
    serve(guard)


if __name__ == "__main__":
    main()

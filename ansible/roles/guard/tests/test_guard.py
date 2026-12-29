"""Tests for homelab-guard with a pretended Telegram, tailnet and clock."""

import contextlib
import http.client
import io
import json
import logging
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1] / "files"))

import homelab_guard as hg  # noqa: E402

logging.disable(logging.CRITICAL)
GATE, EVENTS = "g" * 32, "e" * 32
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/19.0 Safari/605.1.15"
HOST = "minipc.example.ts.net"
ALEX = hg.Person("alex", "alex@example.com", "id-alex", 11, admin=True)
SAM = hg.Person("sam", "sam@example.com", "id-sam", 22)
KIM = hg.Person("kim", "kim@example.com", "id-kim")  # no messages
DEVICES = {
    "a": hg.Device("n1", "laptop-1", "alex@example.com"),
    "a2": hg.Device("n2", "phone-1", "alex@example.com"),
    "s": hg.Device("n3", "phone-2", "Sam@example.com"),
    "k": hg.Device("n6", "phone-3", "kim@example.com"),
    "server": hg.Device("n4", "gpu-server", ""),
    "guest": hg.Device("n5", "tablet", "guest@example.com"),
}
APPS = (hg.App("Documents", 8444), hg.App("Login", 8445, link=False), hg.App("Own", 8447, long_session=True))


class FakeTelegram:
    def __init__(self):
        self.sent, self.fail = [], None

    def send(self, chat_id, text):
        if self.fail:
            raise hg.TelegramError(self.fail if self.fail > 0 else None)
        self.sent.append((chat_id, text))


class Case(unittest.TestCase):
    language = "de"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.time = 1_800_000_000.0
        self.telegram = FakeTelegram()
        self.store = hg.Store(str(self.dir / "guard.db"))
        self.addCleanup(self.store._db.close)
        self.set_state("unlocked")
        self.guard = self.new_guard()

    def new_guard(self, telegram=True, **changes):
        settings = dict(
            people=(ALEX, SAM, KIM), gate_key=GATE, events_key=EVENTS, apps=APPS, language=self.language,
            unlock_hint="UNLOCK", quiet_apps=frozenset({"Upload"}), listen="127.0.0.1", port=0, page_port=0,
        )  # fmt: skip
        return hg.Guard(
            hg.Config(**settings | changes), self.store, self.telegram if telegram else None,
            self.dir, self.dir / "state", self.dir / "status.json",
            whois=DEVICES.get, clock=lambda: self.time,
        )  # fmt: skip

    def set_state(self, state):
        (self.dir / "state").write_text(state + "\n")
        os.utime(self.dir / "state", (self.time, self.time))

    def set_status(self, **values):
        status = {"at": hg.iso_time(self.time), "ok": True, "problems": [], "backup": {}} | values
        (self.dir / "status.json").write_text(json.dumps(status))

    def sent(self):
        """New messages as (chat, text)"""
        self.telegram.sent.clear()
        self.assertTrue(self.guard.flush_outbox())
        return list(self.telegram.sent)

    def chats(self):
        return [chat for chat, _ in self.sent()]

    def kinds(self):
        return [row["kind"] for row in self.store.run("SELECT kind FROM events ORDER BY rowid")]

    def visit(self, address="a", token="", page=True, port=8444):
        return self.guard.gate(address, token, SAFARI, page, f"{HOST}:{port}")

    def request(self, address="a"):
        """Open a page with a new browser; return its cookie, the number on the page and the ID."""
        status, page, token = self.visit(address)
        self.assertEqual(status, 403)
        code = re.search(r"class=code>(\d{6})<", page)[1]
        return token, code, self.guard.pending(None)[-1]["id"]

    def known_browser(self, address="a"):
        token, code, number = self.request(address)
        self.assertEqual(self.guard.decide(None, number, code), "approved")
        self.sent()
        return token

    def locked(self):
        return (self.dir / "lock").exists()


class Browsers(Case):
    def test_new_browser_waits_for_its_number(self):
        token, code, number = self.request()
        [(chat, text)] = self.sent()
        self.assertEqual(chat, 11)
        self.assertIn("alex\nGerät: laptop-1 · Safari · macOS", text)
        self.assertNotIn(code, text, "the number is only on the screen of the new browser")
        status, page, cookie = self.visit(token=token)
        self.assertEqual((status, cookie), (403, ""), "the same number until it is confirmed")
        self.assertIn(code, page)
        self.assertIn(f"homelab-guard approve {code}", page)
        self.assertEqual(self.guard.decide(ALEX, number, code), "approved")
        self.assertIn("bestätigt von alex", self.sent()[0][1])
        self.assertEqual(self.visit(token=token), (200, "", ""))
        self.assertEqual(self.visit(token=token, page=False)[0], 200)

    def test_three_wrong_numbers_refuse_the_browser(self):
        token, code, number = self.request()
        wrong = f"{(int(code) + 1) % 1_000_000:06}"
        self.assertEqual(self.guard.decide(ALEX, number, wrong), "wrong")
        self.assertEqual(self.guard.decide(ALEX, number, ""), "wrong")
        self.assertEqual(self.guard.decide(ALEX, number, "１２３"), "refused")
        self.assertEqual(self.guard.decide(ALEX, number, code), "expired")
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_who_may_confirm(self):
        _, code, number = self.request("a")
        self.assertEqual(self.guard.decide(SAM, number, code), "expired", "only the own browsers")
        self.assertEqual(self.guard.pending(SAM), [])
        _, code, number = self.request("s")
        self.assertEqual([row["person"] for row in self.guard.pending(SAM)], ["sam"])
        self.assertEqual(self.guard.decide(ALEX, number, code), "approved", "an administrator may")
        self.assertEqual([row["person"] for row in self.guard.known(SAM)], ["sam"])
        _, code, number = self.request("s")
        self.assertEqual(self.guard.decide(SAM, number, code), "approved")

    def test_refuse_and_remove(self):
        token, code, number = self.request()
        self.assertEqual(self.guard.decide(ALEX, number, None), "refused")
        self.assertEqual(self.visit(token=token, page=False)[0], 403)
        token = self.known_browser()
        number = self.guard.known(ALEX)[0]["id"]
        self.assertEqual(self.guard.remove(SAM, number), "expired", "not the browser of somebody else")
        self.assertEqual(self.visit(token=token)[0], 200)
        self.assertEqual(self.guard.remove(ALEX, number), "removed")
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_the_request_expires(self):
        token, code, number = self.request()
        self.time += hg.PENDING + 1
        self.assertEqual(self.guard.decide(ALEX, number, code), "expired")
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_a_copied_cookie_is_useless_on_another_device(self):
        token = self.known_browser()
        self.assertEqual(self.visit("a", token, page=False)[0], 200)
        for address in ("a2", "s", "guest", "server", "nobody"):
            self.assertEqual(self.visit(address, token, page=False)[0], 403, address)

    def test_unused_browser_is_forgotten(self):
        token = self.known_browser()
        self.time += hg.BROWSER_UNUSED - 10
        self.assertEqual(self.visit(token=token)[0], 200)
        self.time += hg.BROWSER_UNUSED - 10
        self.assertEqual(self.visit(token=token)[0], 200, "use extends the time")
        self.time += hg.BROWSER_UNUSED + 1
        self.assertEqual(self.visit(token=token, page=False)[0], 403)
        self.guard.clean_up()
        self.assertEqual(self.guard.known(None), [])

    def test_requests_are_limited(self):
        for _ in range(hg.MAX_PENDING):
            self.assertEqual(self.visit()[0], 403)
        self.sent()
        self.assertEqual(self.visit()[0], 429)
        self.assertEqual(self.sent(), [])
        self.time += hg.PENDING + 1
        self.assertEqual(self.visit()[0], 403)

    def test_images_and_scripts_do_not_ask(self):
        self.assertEqual(self.visit(page=False), (403, "", ""))
        self.assertEqual(self.sent(), [])

    def test_strangers_are_refused_and_reported_once(self):
        for address in ("guest", "server", "nobody"):
            status, page, token = self.visit(address)
            self.assertEqual((status, token), (403, ""))
            self.assertNotIn("class=code", page)
            self.assertEqual(self.chats(), [11], "administrators only")
            self.visit(address)
            self.assertEqual(self.sent(), [])

    def test_a_failing_whois_is_no_stranger(self):
        token = self.known_browser()
        self.time += 2 * hg.MINUTE  # the answer is kept for a minute
        self.guard._whois = mock.Mock(side_effect=hg.WhoisError("down"))
        status, page, cookie = self.visit(token=token)
        self.assertEqual((status, cookie), (503, ""), "nobody gets through")
        self.assertEqual((self.sent(), self.guard.problems()), ([], []))
        self.assertNotIn("STRANGER", self.kinds())
        self.time += hg.WHOIS_PATIENCE + 1
        self.assertEqual(self.guard.problems(), ["whois"], "without a new request")
        self.guard._whois = DEVICES.get
        self.assertEqual(self.guard.problems(), [])
        self.assertEqual(self.visit(token=token)[0], 200)

    def test_whois_tells_unknown_from_broken(self):
        def answer(code, out="", err=""):
            return mock.Mock(returncode=code, stdout=out, stderr=err)

        node = {"Node": {"StableID": "n1", "Name": f"{HOST}."}, "UserProfile": {"LoginName": "a@example.com"}}
        with mock.patch.object(hg.subprocess, "run") as run:
            run.return_value = answer(0, json.dumps(node))
            self.assertEqual(hg.tailscale_whois("192.0.2.1"), hg.Device("n1", "minipc", "a@example.com"))
            run.return_value = answer(0, json.dumps({"Node": node["Node"] | {"Tags": ["tag:x"]}}))
            self.assertEqual(hg.tailscale_whois("192.0.2.1").login, "")
            run.return_value = answer(1, err="peer not found\n")
            self.assertIsNone(hg.tailscale_whois("192.0.2.1"))
            for broken in (answer(1, err="Failed to connect to local Tailscale daemon"), answer(0, "{}")):
                run.return_value = broken
                with self.assertRaises(hg.WhoisError):
                    hg.tailscale_whois("192.0.2.1")
            run.side_effect = hg.subprocess.TimeoutExpired("tailscale", 5)
            with self.assertRaises(hg.WhoisError):
                hg.tailscale_whois("192.0.2.1")
            run.reset_mock()
            self.assertIsNone(hg.tailscale_whois("--help"))
            run.assert_not_called()


class Applications(Case):
    def test_only_while_the_data_is_unlocked(self):
        token = self.known_browser()
        for state in ("starting", "start-failed", "locking", "locked", "lock-failed", "poweroff", "nonsense"):
            self.set_state(state)
            self.assertEqual(self.visit(token=token)[0], 503, state)
            self.assertEqual(self.visit(token=token, page=False), (503, "", ""), state)
        (self.dir / "state").unlink()
        self.assertEqual(self.visit(token=token)[0], 503, "unknown")
        self.guard = self.new_guard(encrypted=False)
        self.assertEqual(self.visit(token=token)[0], 200)

    def test_visits_are_recorded_after_a_pause(self):
        token = self.known_browser()
        for _ in range(3):
            self.visit(token=token)
            self.time += 20 * hg.MINUTE
        self.visit(token=token, page=False)
        self.assertEqual(self.kinds().count("VISIT"), 1)
        self.time += hg.VISIT_QUIET
        self.visit(token=token)
        self.visit(token=token, port=8445)
        self.assertEqual(self.kinds().count("VISIT"), 3)
        self.assertEqual(self.sent(), [])

    def test_a_silent_login_becomes_a_problem(self):
        token = self.known_browser()
        self.visit(token=token)
        self.visit(token=token, port=8445)
        self.time += hg.HOUR
        self.assertEqual(self.guard.problems(), [], "somebody can also have changed their mind")
        self.visit(token=token)
        self.assertEqual(self.guard.problems(), [], "the sign-in may still arrive")
        self.time += hg.STREAM_DELAY + 1
        self.assertEqual(self.guard.problems(), ["login-silent"])
        self.store.set("stream", str(self.time))
        self.assertEqual(self.guard.problems(), [])
        for _ in range(4):
            self.time += hg.HOUR
            self.visit(token=token, port=8447)
        self.assertEqual(self.guard.problems(), [], "stays signed in for longer")


class SignIns(Case):
    number = 0

    def event(self, kind="CLIENT_AUTHORIZATION", app="Documents", user="id-alex", address="a", **more):
        SignIns.number += 1
        event = {
            "id": str(self.number), "eventType": kind, "time": "2027-01-15T08:00:00Z",
            "targetUserId": user, "clientIp": address, "userAgent": SAFARI,
            "metadata": {"clientName": app} if app else {},
        } | more  # fmt: skip
        self.guard.event(event)
        return event

    def test_who_is_informed(self):
        event = self.event()
        [(chat, text)] = self.sent()
        self.assertEqual(chat, 11)
        self.assertIn("Documents geöffnet\nPerson: alex\nGerät: laptop-1 · Safari · macOS", text)
        self.event(user="id-sam", address="s")
        self.assertEqual(self.chats(), [11, 22], "administrators get everything, others their own")
        self.event(user="id-kim", address="k")
        self.assertEqual(self.chats(), [11], "no chat_id")
        self.time += 6
        self.event("NEW_CLIENT_AUTHORIZATION")
        self.event()
        self.assertEqual(self.chats(), [11], "the first use is recorded twice")
        self.guard.event(event)
        self.assertEqual(self.sent(), [], "a repeated entry is not reported again")

    def test_without_a_bot_everything_is_still_recorded(self):
        self.guard = self.new_guard(telegram=False)
        self.event()
        self.assertEqual(self.store.run("SELECT * FROM messages"), [])
        self.assertEqual(self.kinds(), ["CLIENT_AUTHORIZATION"])

    def test_writing_is_silent_but_recorded(self):
        self.event(app="Upload")
        self.event("SIGN_IN", app="")
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.kinds(), ["CLIENT_AUTHORIZATION", "SIGN_IN"])

    def test_account_on_a_foreign_device(self):
        for address in ("a", "guest", "nobody"):
            self.event(user="id-sam", address=address)
            messages = self.sent()
            self.assertEqual([m[0] for m in messages], [11, 22])
            self.assertIn("⚠️", messages[0][1])

    def test_a_failing_whois_is_no_foreign_device(self):
        self.guard._whois = mock.Mock(side_effect=hg.WhoisError("down"))
        self.event()
        self.assertIn("🔓 Documents geöffnet\nPerson: alex\nGerät: unbekannt", self.sent()[0][1])

    def test_changes_and_unknown_events(self):
        self.event(user="id-else")
        self.assertEqual(self.chats(), [11])
        self.event("SOMETHING_NEW", app="", user="id-sam")
        messages = self.sent()
        self.assertEqual([m[0] for m in messages], [11, 22])
        self.assertIn("something new", messages[0][1])
        self.event("PASSKEY_ADDED", app="")
        text = self.sent()[0][1]
        self.assertIn("neuer Passkey", text)
        self.assertRegex(text, r"Gerät: \S+", "whose device it was")

    def test_a_late_message_shows_the_date(self):
        self.time = 1_800_000_000.0 + hg.DAY
        self.event(time="2027-01-15T08:00:00Z")
        self.assertIn("15.01.2027", self.sent()[0][1])

    def test_ssh_informs_administrators_once(self):
        line = "Accepted publickey for ops from {} port 5 ssh2: ED25519 SHA256:x"
        self.guard.ssh("c1", self.time, line.format("a"))
        self.guard.ssh("c2", self.time, line.format("a"))
        self.guard.ssh("c3", self.time, "Failed password for ops from a port 5 ssh2")
        [(chat, text)] = self.sent()
        self.assertEqual(chat, 11)
        self.assertIn("laptop-1", text)
        self.time += hg.SSH_QUIET + 1
        self.guard.ssh("c4", self.time, line.format("192.0.2.7"))
        self.assertIn("lokales Netz (192.0.2.7)", self.sent()[0][1])


class Messages(Case):
    def test_an_outage_only_delays(self):
        self.guard.send([SAM], "ssh", device="x", at=self.time)
        self.telegram.fail = -1
        self.assertFalse(self.guard.flush_outbox())
        self.time += hg.HOUR + 1
        self.assertEqual(self.guard.problems(), ["messages"])
        self.telegram.fail = None
        self.assertEqual(self.chats(), [11, 22])
        self.assertEqual(self.guard.problems(), [])

    def test_old_messages_are_dropped(self):
        self.guard.send((), "ssh", device="old", at=self.time)
        self.time += hg.DAY - 5
        self.guard.send((), "ssh", device="new", at=self.time)
        self.time += 10
        [(_, text)] = self.sent()
        self.assertIn("new", text)
        self.assertEqual(self.sent(), [])

    def test_a_blocked_chat_does_not_stop_the_others(self):
        self.guard.send([SAM], "ssh", device="x", at=self.time)
        self.telegram.fail = 403
        self.assertTrue(self.guard.flush_outbox())
        self.telegram.fail = None
        self.assertEqual(self.sent(), [])

    def test_the_only_method_is_send_message(self):
        source = Path(hg.__file__).read_text()
        self.assertNotRegex(source, r"getUpdates|setWebhook|reply_markup|callback|answerCallback")
        telegram = hg.Telegram("token", "http://127.0.0.1:1")
        self.assertEqual([name for name in dir(telegram) if not name.startswith("_")], ["send"])
        with self.assertRaises(hg.TelegramError) as caught:
            telegram.send(1, "x")
        self.assertNotIn("token", str(caught.exception))


class Locking(Case):
    def test_a_request_is_a_file(self):
        self.guard.request_lock(SAM)
        self.assertTrue(self.locked())
        self.assertEqual(self.kinds()[-1], "LOCK_REQUESTED")
        self.assertEqual(self.sent(), [], "no message about locks")

    def test_a_lock_that_does_not_happen_is_reported(self):
        self.guard.request_lock(ALEX)
        for state in ("unlocked", "locking"):
            self.set_state(state)
            self.guard.watch()
            self.assertEqual(self.guard.shown_state(), "locking")
            self.assertEqual(self.guard.problems(), [])
        self.time += hg.LOCK_PATIENCE + 1
        self.guard.watch()
        self.assertEqual(self.guard.shown_state(), "lock-failed")
        self.assertEqual(self.guard.problems(), ["lock-failed"])
        self.set_state("locked")
        self.guard.watch()
        self.assertEqual((self.guard.shown_state(), self.guard.problems()), ("locked", []))
        self.set_state("unlocked")
        self.assertEqual(self.guard.shown_state(), "unlocked")

    def test_a_recorded_failure_shows_at_once(self):
        self.guard.request_lock(ALEX)
        self.time += 5
        self.set_state("lock-failed")
        self.guard.watch()
        self.assertEqual((self.guard.shown_state(), self.guard.problems()), ("lock-failed", ["lock-failed"]))
        self.time += 30
        self.guard.request_lock(ALEX)  # a second try is a new request, the old failure says nothing about it
        self.assertEqual(self.guard.shown_state(), "locking")

    def test_a_lock_that_was_missed_is_not_a_failure(self):
        self.guard.request_lock(ALEX)
        self.time += hg.HOUR  # the guard was not running while the server was locked and unlocked
        self.set_state("unlocked")
        self.guard.watch()
        self.assertEqual(self.guard.shown_state(), "unlocked")

    def test_a_missing_state_is_unknown_and_not_locked(self):
        (self.dir / "state").unlink()
        self.assertEqual(self.guard.shown_state(), "unknown")
        self.guard.watch()
        self.assertEqual(self.kinds(), ["DATA_UNKNOWN"])

    def test_state_changes_are_recorded_without_a_message(self):
        for state in ("starting", "starting", "unlocked", "locking", "locked"):
            self.set_state(state)
            self.guard.watch()
        self.assertEqual(self.kinds(), ["DATA_STARTING", "DATA_UNLOCKED", "DATA_LOCKING", "DATA_LOCKED"])
        self.assertEqual(self.sent(), [])

    def test_health_file(self):
        self.guard.write_health()
        health = json.loads((self.dir / "health.json").read_text())
        self.assertEqual((hg.time_of(health["at"]), health["problems"]), (self.time, []))


class Page(Case):
    def page(self, address="a", person=ALEX, message=""):
        token = self.known_browser(address)
        [browser] = self.store.run("SELECT * FROM browsers WHERE token_hash = ?", hg.digest(token))
        return self.guard.server_page(person, browser, HOST, message)

    def test_contents(self):
        self.set_status(
            problems=[{"id": "disk-root", "text": "System disk 92 % <full>"}],
            backup={"local": hg.iso_time(self.time), "copy": None},
        )
        page = self.page()
        for text in ("Der Server läuft", "92 % &lt;full&gt;", f'href="https://{HOST}:8444/">Documents',
                     "Kopie am zweiten Ort: noch nie", 'href="/lock"', "dieser Browser"):  # fmt: skip
            self.assertIn(text, page)
        self.assertNotIn(":8445", page, "link = false")
        self.assertLess(page.index('href="/lock"'), page.index("<h2>"), "found without scrolling")
        self.assertNotIn("<script", page)
        self.assertIn("Zahl", self.page_with_waiting())

    def page_with_waiting(self):
        self.request("s")
        return self.guard.server_page(ALEX, self.guard.known(ALEX)[0], HOST)

    def test_others_see_only_their_own(self):
        self.guard.ssh("c", self.time, "Accepted publickey for ops from a port 5 ssh2")
        self.request("a")
        page = self.page("s", SAM)
        self.assertIn("phone-2", page)
        self.assertNotIn("laptop-1", page)
        self.assertIn("laptop-1", self.page("a"))

    def test_locked(self):
        page = self.page()
        self.set_state("locked")
        page = self.guard.server_page(ALEX, self.guard.known(ALEX)[0], HOST)
        self.assertIn("UNLOCK", page)
        self.assertNotIn(":8444", page)
        self.assertNotIn('href="/lock"', page)

    def test_a_missing_or_old_check_is_visible(self):
        self.assertIn("seit einer Weile nicht", self.page())
        self.set_status()
        self.assertIn("Keine Probleme", self.page())
        self.time += hg.STATUS_AGE + 1
        self.assertIn("seit einer Weile nicht", self.page())
        for text in ("", "[]", '{"at": 5}', '{"at": "x", "problems": [1]}'):
            (self.dir / "status.json").write_text(text)
            self.assertIn("seit einer Weile nicht", self.page())

    def test_everything_is_escaped(self):
        evil = '"><script>x</script>'
        agent = mock.patch.object(hg, "describe_agent", return_value=evil)
        with agent, mock.patch.dict(DEVICES, a=hg.Device("n1", evil, "alex@example.com")):
            self.request()
            page = self.page(message=evil) + self.visit()[1] + self.guard.notice("closed", evil)
        self.assertNotIn("<script", page)


class English(Case):
    language = "en"

    def test_all_texts_exist_in_both_languages(self):
        self.assertEqual(hg.TEXTS["en"].keys(), hg.TEXTS["de"].keys())
        for key, text in hg.TEXTS["en"].items():
            fields = [set(re.findall(r"{(\w+)}", t)) for t in (text, hg.TEXTS["de"][key])]
            self.assertEqual(*fields, key)
        self.assertLessEqual(hg.EVENTS["en"].keys(), hg.EVENTS["de"].keys())
        self.assertEqual(self.guard.event_name("DATA_LOCK-FAILED"), "lock-failed")


class Http(Case):
    """Both ports, with the headers that Caddy and tailscaled send"""

    def setUp(self):
        super().setUp()
        self.ports = []
        for handler in (hg.ProxyHandler, hg.PageHandler):
            server = hg.make_server(self.guard, handler, "127.0.0.1", 0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.ports.append(server.server_port)

    def call(self, port, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(connection.close)
        headers = {name.replace("_", "-"): value for name, value in headers.items() if value is not None}
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode()

    def proxy(self, path, body=None, key=GATE, **headers):
        return self.call(
            self.ports[0], "GET" if body is None else "POST", path, body,
            Authorization=f"Bearer {key}", **headers,
        )  # fmt: skip

    def browser(self, path="/", form=None, address="a", **headers):
        defaults = {"Host": HOST, "X_Forwarded_For": address, "Accept": "text/html,*/*", "User_Agent": SAFARI}
        if form is not None:
            defaults |= {"Origin": f"https://{HOST}", "Content_Type": "application/x-www-form-urlencoded"}
        return self.call(self.ports[1], "GET" if form is None else "POST", path, form, **defaults | headers)

    def test_each_side_has_its_own_key(self):
        for key in ("x", "", EVENTS):
            self.assertEqual(self.proxy("/gate", key=key)[0], 401)
        for key in ("x", "", GATE):
            self.assertEqual(self.proxy("/events", b"{}", key=key)[0], 401)
        self.assertEqual(self.proxy("/events", b"", key=EVENTS)[0], 200)

    def test_gate(self):
        page = {"X_Real_IP": "a", "Accept": "text/html,*/*", "User_Agent": SAFARI,
                "X_Forwarded_Host": f"{HOST}:8444"}  # fmt: skip
        status, headers, body = self.proxy("/gate", **page)
        self.assertEqual(status, 403)
        self.assertIn(f"https://{HOST}/", body)
        cookie = headers["Set-Cookie"].split(";")[0]
        for flag in ("Secure", "HttpOnly", "Path=/"):
            self.assertIn(flag, headers["Set-Cookie"])
        self.assertNotIn("Domain", headers["Set-Cookie"])
        [row] = self.guard.pending(None)
        self.guard.decide(None, row["id"], row["code"])
        self.assertEqual(self.proxy("/gate", Cookie=f"x=1; {cookie}; y=2", **page)[0], 200)
        self.assertEqual(self.store.run("SELECT detail FROM events WHERE kind = 'VISIT'")[0][0], "Documents")
        self.assertEqual(self.proxy("/gate?code=1", Cookie=cookie, **page)[0], 200)
        self.assertEqual(self.proxy("/gate", Cookie=f"x{cookie}", **page)[0], 403)
        post = page | {"X_Forwarded_Method": "POST"}
        self.assertEqual(self.proxy("/gate", **post)[2], "")

    def test_events(self):
        good = {"id": "g", "eventType": "PASSKEY_ADDED", "targetUserId": "id-alex"}
        body = b"broken\n" + json.dumps(good).encode() + b"\n"
        self.assertEqual(self.proxy("/events", body, key=EVENTS)[0], 200)
        self.assertEqual(len(self.sent()), 2, "the unreadable entry is reported, too")
        self.assertEqual(self.store.get("stream"), str(self.time))
        self.assertEqual(self.proxy("/else", b"{}", key=EVENTS)[0], 404)

    def test_server_page(self):
        status, headers, body = self.browser()
        self.assertEqual(status, 403)
        self.assertIn("class=code", body)
        first = headers["Set-Cookie"].split(";")[0]
        [row] = self.guard.pending(None)
        self.guard.decide(None, row["id"], row["code"])
        status, headers, body = self.browser(Cookie=first)
        self.assertEqual(status, 200)
        policy = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("unsafe", policy)

        self.browser(address="a2")
        [row] = self.guard.pending(None)
        form = f"id={row['id']}&code={row['code'][:3]}+{row['code'][3:]}"
        status, headers, _ = self.browser("/approve", form, Cookie=first)
        self.assertEqual((status, headers["Location"]), (303, "/?m=approved"))
        self.assertIn("ist bestätigt", self.browser("/?m=approved", Cookie=first)[2])
        number = self.guard.known(ALEX)[0]["id"]
        self.assertEqual(self.browser("/remove", f"id={number}", Cookie=first)[1]["Location"], "/?m=removed")

    def test_lock_needs_a_second_step_and_our_own_page(self):
        cookie = f"{hg.COOKIE}={self.known_browser()}"
        self.assertIn("method=post action=/lock", self.browser("/lock", Cookie=cookie)[2])
        self.assertFalse(self.locked(), "only looking does nothing")
        for wrong in (
            {"Origin": None}, {"Origin": "null"}, {"Origin": f"https://{HOST}:8444"}, {"Origin": f"http://{HOST}"},
            {"Origin": "https://evil.example"}, {"Sec_Fetch_Site": "same-site"}, {"Cookie": None},
            {"X_Forwarded_For": None}, {"X_Forwarded_For": "nobody"}, {"X_Forwarded_For": "a2"},
            {"X_Forwarded_For": "a, a"},
        ):  # fmt: skip
            status = self.browser("/lock", "", **{"Cookie": cookie} | wrong)[0]
            self.assertIn(status, (400, 403), wrong)
            self.assertFalse(self.locked(), wrong)
        self.assertEqual(self.browser("/lock", "", address="a", Cookie=cookie)[0], 303)
        self.assertTrue(self.locked())

    def test_the_page_works_while_locked(self):
        cookie = f"{hg.COOKIE}={self.known_browser()}"
        self.set_state("locked")
        self.assertIn("UNLOCK", self.browser(Cookie=cookie)[2])
        self.assertEqual(self.proxy("/gate", X_Real_IP="a", Cookie=cookie)[0], 503)

    def test_limits(self):
        cookie = f"{hg.COOKIE}={self.known_browser()}"
        self.assertEqual(self.browser("/approve", "x" * 2000, Cookie=cookie)[0], 400)
        self.assertEqual(self.browser("/approve", "id=99999999999&code=", Cookie=cookie)[1]["Location"], "/?m=expired")
        self.assertEqual(self.browser("/else", "", Cookie=cookie)[0], 404)
        self.assertEqual(self.browser("/else", Cookie=cookie)[0], 404)


class CommandLine(Case):
    def run_command(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = hg.command_line(self.guard, *arguments)
        return code, out.getvalue()

    def test_the_first_browser(self):
        token, code, _ = self.request()
        self.assertEqual(self.run_command("approve", "abc")[0], 1)
        self.assertEqual(self.run_command("approve", code)[0], 0)
        self.assertEqual(self.visit(token=token)[0], 200)
        self.assertEqual(self.run_command("approve", code)[0], 1, "only once")
        self.assertIn("known | ", self.run_command("browsers")[1])
        self.assertIn("BROWSER_CONFIRMED", self.run_command("events", "5")[1])
        self.assertEqual(self.run_command("unlock")[0], 2)


class Settings(unittest.TestCase):
    def load(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml") as file:
            file.write(text)
            file.flush()
            return hg.Config.load(Path(file.name))

    def test_validation(self):
        keys = f'gate_key = "{GATE}"\nevents_key = "{EVENTS}"\n'
        person = '[[person]]\nname = "a"\ntailscale_login = "a@example.com"\n'
        admin = person + "admin = true\n"
        config = self.load(keys + '[[app]]\nname = "x"\nport = 8444\n' + admin)
        self.assertEqual((config.people[0].chat_id, config.apps[0].port), (0, 8444))
        for text in (keys + person, keys, admin, keys + admin + admin, keys + "typo = 1\n" + admin,
                     f'gate_key = "{GATE}"\nevents_key = "{GATE}"\n' + admin,
                     f'gate_key = "short"\nevents_key = "{GATE}"\n' + admin):  # fmt: skip
            with self.assertRaises(hg.ConfigError, msg=text):
                self.load(text)


if __name__ == "__main__":
    unittest.main()

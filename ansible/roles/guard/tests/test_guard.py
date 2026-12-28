"""Tests for homelab-guard with a pretended Telegram, tailnet and clock."""

import json
import logging
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1] / "files"))

import homelab_guard as hg  # noqa: E402

logging.disable(logging.CRITICAL)
KEY = "k" * 32
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/19.0 Safari/605.1.15"
ALEX = hg.Person("alex", 11, "alex@example.com", "id-alex", admin=True)
SAM = hg.Person("sam", 22, "sam@example.com", "id-sam")
DEVICES = {
    "a": hg.Device("n1", "laptop-1", "alex@example.com"),
    "a2": hg.Device("n2", "phone-1", "alex@example.com"),
    "s": hg.Device("n3", "phone-2", "Sam@example.com"),
    "server": hg.Device("n4", "gpu-server", ""),
    "guest": hg.Device("n5", "tablet", "guest@example.com"),
}


class FakeTelegram:
    def __init__(self):
        self.calls, self.fail = [], None

    def call(self, method, **values):
        if self.fail:
            raise hg.TelegramError(method, self.fail if self.fail > 0 else None)
        self.calls.append((method, values))
        return True


class Case(unittest.TestCase):
    language = "de"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.time = 1_800_000_000.0
        self.telegram = FakeTelegram()
        (self.dir / "boot").write_text("boot-1\n")
        self.store = hg.Store(str(self.dir / "guard.db"))
        self.addCleanup(self.store._db.close)
        config = hg.Config(
            (ALEX, SAM), "token", KEY, language=self.language, unlock_hint="UNLOCK",
            quiet_apps=frozenset({"Upload"}), listen="127.0.0.1", port=0,
        )  # fmt: skip
        self.guard = hg.Guard(
            config, self.store, self.telegram, self.dir, self.dir / "state", self.dir / "boot",
            whois=DEVICES.get, clock=lambda: self.time,
        )  # fmt: skip

    def sent(self):
        """New messages as (chat, text, button data)."""
        self.telegram.calls.clear()
        self.assertTrue(self.guard.flush_outbox())
        result = []
        for method, values in self.telegram.calls:
            self.assertEqual(method, "sendMessage")
            rows = values.get("reply_markup", {}).get("inline_keyboard", [])
            result.append(
                (values["chat_id"], values["text"], [b["callback_data"] for row in rows for b in row])
            )
        return result

    def press(self, chat, data, sender=None, kind="private"):
        self.telegram.calls.clear()
        self.guard.update(
            {
                "callback_query": {
                    "id": "1", "data": data, "from": {"id": sender or chat},
                    "message": {"message_id": 5, "chat": {"id": chat, "type": kind}},
                }
            }
        )  # fmt: skip
        return self.telegram.calls

    def locked(self):
        return (self.dir / "lock").exists()


class Browsers(Case):
    def visit(self, address="a", token="", page=True):
        return self.guard.gate(address, token, SAFARI, page)

    def request(self, address="a"):
        """Open a page with a new browser; return token, code on the page and buttons."""
        status, page, token = self.visit(address)
        self.assertEqual(status, 403)
        code = page.split("class=code>")[1][:2]
        (owner, other) = self.sent()
        return token, code, owner, other

    def test_new_browser_waits_for_the_right_number(self):
        token, code, owner, other = self.request()
        self.assertEqual(owner[0], 11)
        self.assertIn("laptop-1", owner[1])
        self.assertIn("Safari · macOS", owner[1])
        self.assertNotIn(code, owner[1], "the number must not be marked as the right one")
        self.assertEqual(len(owner[2]), 4)
        self.assertEqual((other[0], other[2]), (22, ["lock"]))
        self.assertEqual(self.visit(token=token)[0], 403)
        right = next(b for b in owner[2] if b.endswith(f":{code}"))
        self.press(11, right)
        self.assertEqual(self.visit(token=token), (200, "", ""))
        self.assertEqual(self.visit(token=token, page=False)[0], 200)

    def test_wrong_number_refuses_the_browser(self):
        token, code, owner, _ = self.request()
        wrong = next(b for b in owner[2] if b.startswith("ok:") and not b.endswith(f":{code}"))
        right = next(b for b in owner[2] if b.endswith(f":{code}"))
        self.press(11, wrong)
        self.press(11, right)
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_nobody_else_can_confirm(self):
        token, code, owner, _ = self.request()
        right = next(b for b in owner[2] if b.endswith(f":{code}"))
        self.press(22, right)
        self.press(11, right, sender=99)
        self.press(11, right, kind="group")
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_the_request_expires(self):
        token, code, owner, _ = self.request()
        self.time += hg.PENDING + 1
        self.press(11, next(b for b in owner[2] if b.endswith(f":{code}")))
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

    def test_a_copied_cookie_is_useless_on_another_device(self):
        token, code, owner, _ = self.request()
        self.press(11, next(b for b in owner[2] if b.endswith(f":{code}")))
        self.assertEqual(self.visit("a", token, page=False)[0], 200)
        self.assertEqual(self.visit("a2", token, page=False)[0], 403)
        self.assertEqual(self.visit("s", token, page=False)[0], 403)

    def test_unused_browser_is_forgotten(self):
        token, code, owner, _ = self.request()
        self.press(11, next(b for b in owner[2] if b.endswith(f":{code}")))
        self.time += hg.BROWSER_UNUSED - 10
        self.assertEqual(self.visit(token=token)[0], 200)
        self.time += hg.BROWSER_UNUSED - 10
        self.assertEqual(self.visit(token=token)[0], 200, "use extends the time")
        self.time += hg.BROWSER_UNUSED + 1
        self.guard.clean_up()
        self.assertEqual(self.visit(token=token, page=False)[0], 403)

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
            self.assertEqual([m[0] for m in self.sent()], [11, 22])
            self.visit(address)
            self.assertEqual(self.sent(), [])

    def test_failing_whois_refuses(self):
        def broken(_):
            raise OSError

        self.guard._whois = broken
        self.assertEqual(self.visit()[0], 403)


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

    def test_only_the_reader_is_informed(self):
        event = self.event()
        [(chat, text, buttons)] = self.sent()
        self.assertEqual((chat, buttons), (11, ["lock"]))
        self.assertIn("Documents geöffnet\nGerät: laptop-1 · Safari · macOS", text)
        self.event(user="id-sam", address="s")
        self.assertEqual([m[0] for m in self.sent()], [22])
        self.event("NEW_CLIENT_AUTHORIZATION")
        self.assertEqual(self.sent(), [], "the first use is recorded twice")
        self.time += 6
        self.event()
        self.assertEqual(len(self.sent()), 1)
        self.guard.event(event)
        self.assertEqual(self.sent(), [], "a repeated entry is not reported again")

    def test_writing_is_silent_but_recorded(self):
        self.event(app="Upload")
        self.event("SIGN_IN", app="")
        self.assertEqual(self.sent(), [])
        self.assertEqual(len(self.store.run("SELECT * FROM events")), 2)

    def test_account_on_a_foreign_device_informs_everybody(self):
        for address in ("s", "guest", "nobody"):
            self.event(address=address)
            messages = self.sent()
            self.assertEqual([m[0] for m in messages], [11, 22])
            self.assertIn("⚠️", messages[0][1])

    def test_unknown_account_and_unknown_event_inform_everybody(self):
        self.event(user="id-else")
        self.assertEqual(len(self.sent()), 2)
        self.event("SOMETHING_NEW", app="")
        messages = self.sent()
        self.assertEqual([m[0] for m in messages], [11, 22])
        self.assertIn("something new", messages[0][1])
        self.event("PASSKEY_ADDED", app="")
        self.assertIn("neuer Passkey", self.sent()[0][1])

    def test_a_late_message_shows_the_date(self):
        self.time = 1_800_000_000.0 + hg.DAY
        self.event(time="2027-01-15T08:00:00Z")
        self.assertIn("15.01.2027", self.sent()[0][1])

    def test_ssh_informs_administrators_once(self):
        line = "Accepted publickey for ops from {} port 5 ssh2: ED25519 SHA256:x"
        self.guard.ssh("c1", self.time, line.format("a"))
        self.guard.ssh("c2", self.time, line.format("a"))
        self.guard.ssh("c3", self.time, "Failed password for ops from a port 5 ssh2")
        [(chat, text, buttons)] = self.sent()
        self.assertEqual((chat, buttons), (11, ["lock"]))
        self.assertIn("laptop-1", text)
        self.time += hg.SSH_QUIET + 1
        self.guard.ssh("c4", self.time, line.format("192.0.2.7"))
        self.assertIn("lokales Netz (192.0.2.7)", self.sent()[0][1])


class Locking(Case):
    def test_lock_needs_two_steps(self):
        calls = self.press(22, "lock")
        self.assertFalse(self.locked())
        self.assertIn("lock!", json.dumps(calls))
        self.press(22, "cancel")
        self.assertFalse(self.locked())
        self.press(22, "lock!")
        self.assertTrue(self.locked())
        self.assertEqual([m[0] for m in self.sent()], [11, 22])

    def test_the_result_is_reported_even_if_it_was_locked_already(self):
        self.guard.watch_state()
        self.press(11, "lock!")
        self.sent()
        (self.dir / "state").write_text("locked\n")
        self.guard.watch_state()
        self.assertEqual([m[0] for m in self.sent()], [11, 22])

    def test_lock_works_while_telegram_is_slow_or_down(self):
        self.telegram.fail = -1
        self.press(11, "lock!")
        self.assertTrue(self.locked())
        self.assertFalse(self.guard.flush_outbox())
        self.telegram.fail = None
        self.assertEqual(len(self.sent()), 2, "messages are sent later")

    def test_strangers_cannot_lock(self):
        self.press(99, "lock!")
        self.press(11, "lock!", sender=99)
        self.press(11, "lock!", kind="supergroup")
        self.assertFalse(self.locked())

    def test_command(self):
        message = {"from": {"id": 22}, "chat": {"id": 22, "type": "private"}, "text": "/sperren"}
        self.guard.update({"message": message})
        self.assertEqual(self.sent()[0][2], ["lock!", "cancel"])
        self.guard.update({"message": message | {"text": "/status"}})
        self.assertIn("Daten: locked", self.sent()[0][1])

    def test_a_blocked_chat_does_not_stop_the_others(self):
        self.guard.send((ALEX, SAM), "unlocked", [])
        self.telegram.fail = 403
        self.assertTrue(self.guard.flush_outbox())
        self.telegram.fail = None
        self.assertEqual(self.sent(), [])

    def test_state_changes_are_reported(self):
        self.guard.watch_state()
        [(chat, text, _)] = self.sent()
        self.assertEqual(chat, 11)
        self.assertIn("UNLOCK", text)
        self.guard.watch_state()
        self.assertEqual(self.sent(), [])
        self.time += hg.DAY + 1
        self.guard.watch_state()
        self.assertIn("⏳", self.sent()[0][1])
        for state, chats in (("unlocked", 2), ("locking", 0), ("locked", 2), ("poweroff", 2)):
            (self.dir / "state").write_text(state + "\n")
            self.guard.watch_state()
            self.assertEqual(len(self.sent()), chats, state)
        (self.dir / "boot").write_text("boot-2\n")
        (self.dir / "state").unlink()
        self.guard.watch_state()
        self.assertEqual([m[0] for m in self.sent()], [11], "after a restart")


class English(Case):
    language = "en"

    def test_all_texts_exist_in_both_languages(self):
        self.assertEqual(hg.TEXTS["en"].keys(), hg.TEXTS["de"].keys())
        for key, text in hg.TEXTS["en"].items():
            fields = [set(__import__("re").findall(r"{(\w+)}", t)) for t in (text, hg.TEXTS["de"][key])]
            self.assertEqual(*fields, key)


class Http(Case):
    def setUp(self):
        super().setUp()
        self.server = hg.make_server(self.guard)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, data=None, key=KEY, **headers):
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.server_port}{path}", data,
            {"Authorization": f"Bearer {key}"} | headers,
        )  # fmt: skip
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.headers, response.read().decode()
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, exc.headers, exc.read().decode()

    def test_key_is_required(self):
        self.assertEqual(self.call("/gate", key="x")[0], 401)
        self.assertEqual(self.call("/events", b"{}", key="")[0], 401)

    def test_browser_flow(self):
        page = {"X_Real_IP": "a", "Accept": "text/html,*/*", "User_Agent": SAFARI}
        status, headers, body = self.call("/gate", **page)
        self.assertEqual(status, 403)
        cookie = headers["Set-Cookie"].split(";")[0]
        for flag in ("Secure", "HttpOnly", "Path=/"):
            self.assertIn(flag, headers["Set-Cookie"])
        code = body.split("class=code>")[1][:2]
        self.press(11, next(b for b in self.sent()[0][2] if b.endswith(f":{code}")))
        self.assertEqual(self.call("/gate", Cookie=f"x=1; {cookie}; y=2", **page)[0], 200)
        self.assertEqual(self.call("/gate?code=1", Cookie=cookie, **page)[0], 200)
        self.assertEqual(self.call("/gate", Cookie=f"x{cookie}", **page)[0], 403)
        post = page | {"X_Forwarded_Method": "POST"}
        self.assertEqual(self.call("/gate", **post)[2], "")

    def test_events(self):
        good = {"id": "g", "eventType": "PASSKEY_ADDED", "targetUserId": "id-alex"}
        body = b"broken\n" + json.dumps(good).encode() + b"\n"
        self.assertEqual(self.call("/events", body)[0], 200)
        texts = [m[1] for m in self.sent()]
        self.assertEqual(len(texts), 4, "the unreadable entry is reported, too")
        self.assertEqual(self.call("/else", b"{}")[0], 404)


class Settings(unittest.TestCase):
    def load(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml") as file:
            file.write(text)
            file.flush()
            return hg.Config.load(Path(file.name))

    def test_validation(self):
        person = '[[person]]\nname = "a"\nchat_id = 1\ntailscale_login = "a@example.com"\n'
        head = f'bot_token = "t"\nkey = "{KEY}"\n'
        self.assertEqual(self.load(head + person + "admin = true").people[0].chat_id, 1)
        for text in (head + person, head, person, head + person + "admin = true\n" + person,
                     head + 'typo = 1\n' + person + "admin = true"):  # fmt: skip
            with self.assertRaises(hg.ConfigError, msg=text):
                self.load(text)


if __name__ == "__main__":
    unittest.main()

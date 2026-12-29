import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import telegram_chat_id  # noqa: E402


class Telegram(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.paths.append(self.path)
        people = [{"id": 1, "first_name": "Alex"}, {"id": 2, "first_name": "Sam", "username": "sam"}]
        result = [{"update_id": 5, "message": {"text": "hi", "chat": people[0]}}]
        result += [{"update_id": 6, "my_chat_member": {"chat": people[1]}}, {"update_id": 7, "poll": {"id": "x"}}]
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"ok": True, "result": result}).encode())

    def log_message(self, *_):
        pass


class ChatIds(unittest.TestCase):
    def test_everybody_who_wrote_is_listed(self):
        server = HTTPServer(("127.0.0.1", 0), Telegram)
        server.paths = []
        threading.Thread(target=server.handle_request, daemon=True).start()
        found = telegram_chat_id.chats("5:x", f"http://127.0.0.1:{server.server_port}")
        server.server_close()
        self.assertEqual(found, {1: "Alex", 2: "Sam sam"})
        self.assertEqual(server.paths, ["/bot5:x/getUpdates"], "nothing is confirmed, so Telegram keeps it")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Show the chat IDs of everybody who has written to a Telegram bot during the last 24 hours.

    scripts/telegram_chat_id.py

For the setup, on your own computer. The programs on the server only send messages and cannot do this
(docs/adr/0014). The token is asked for, so that it ends up neither in the history of the shell or a browser nor
in the list of processes.
"""

import getpass
import json
import re
import sys
import urllib.error
import urllib.request

API = "https://api.telegram.org"


def chats(token: str, api: str = API) -> dict[int, str]:
    # Without an offset Telegram keeps the messages, so this can be repeated.
    with urllib.request.urlopen(f"{api}/bot{token}/getUpdates", timeout=20) as answer:
        updates = json.load(answer)["result"]
    found = {}
    for update in updates:
        for content in update.values():
            if isinstance(content, dict) and "chat" in content:
                chat = content["chat"]
                names = (chat.get(key) for key in ("title", "first_name", "last_name", "username"))
                found[chat["id"]] = " ".join(filter(None, names))
    return found


def main() -> None:
    token = getpass.getpass("Token of the bot (not shown): ").strip()
    if not re.fullmatch(r"\d+:[\w-]+", token):
        sys.exit("That is not a token. BotFather shows it as <number>:<letters>.")
    try:
        found = chats(token)
    except urllib.error.HTTPError as exc:
        # Never print the exception itself or the address, they could contain the token.
        sys.exit("Telegram does not know this token." if exc.code in (401, 404) else f"Telegram answers {exc.code}.")
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"No answer from Telegram ({type(exc).__name__}).")
    for number, name in found.items():
        # Telegram names can contain anything, also control characters for the terminal.
        print(number, "".join(char for char in name if char.isprintable()))
    if not found:
        print("Nobody has written to this bot during the last 24 hours. Send it any message and try again.")


if __name__ == "__main__":
    main()

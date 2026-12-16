"""Discover private-chat IDs or register the Telegram webhook without echoing secrets."""

import argparse
import json
import re
from getpass import getpass
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("webhook", nargs="?", help="Full HTTPS webhook URL")
    args = parser.parse_args()
    token = getpass("BotFather token: ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        parser.error("Invalid bot token format.")

    if args.webhook:
        address = urlsplit(args.webhook)
        if address.scheme != "https" or not address.hostname or address.path != "/telegram/webhook":
            parser.error("Use an HTTPS URL ending in /telegram/webhook.")
        secret = getpass("TELEGRAM_WEBHOOK_SECRET from Vercel: ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
            parser.error("Invalid webhook secret format.")
        method = "setWebhook"
        data = {"url": args.webhook, "secret_token": secret, "allowed_updates": ["message"],
                "max_connections": 1}
    else:
        method = "getUpdates"
        data = {"allowed_updates": ["message"]}

    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.load(response)
    except (URLError, TimeoutError, ValueError):
        raise SystemExit(f"Telegram {method} failed. Check connectivity, token, and webhook state.") from None
    if not result.get("ok"):
        raise SystemExit(f"Telegram declined {method}.")
    if args.webhook:
        print("Telegram webhook registered.")
    else:
        users = {}
        for update in result["result"]:
            message = update.get("message", {})
            sender = message.get("from")
            if sender and message.get("chat", {}).get("type") == "private":
                users[sender["id"]] = sender.get("username") or sender.get("first_name", "")
        for user_id, label in users.items():
            print(f"{user_id} {label}")
        if not users:
            print("No private messages found. Send /start to the bot and run this again.")


if __name__ == "__main__":
    main()

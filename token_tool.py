#!/usr/bin/env python3
"""Save or renew the Instagram access key that the GitHub timer uses.

Run this on your own computer. The key is typed in hidden, never printed, and
sent straight to GitHub's secret storage.

  py token_tool.py save      paste a new key, check it, store it
  py token_tool.py refresh   renew the stored key for another 60 days
"""
import getpass
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

REPO = "rahulnanda29494-art/aanya-autopost"
USERNAME = "malhotraanya449"
STORE = os.path.join(os.path.expanduser("~"), ".aanya-autopost", "token.json")
RESULT = os.path.join(os.path.dirname(STORE), "last_result.txt")


def note(text):
    """Record how the last run ended, with anything key-shaped blanked out."""
    text = re.sub(r"[A-Za-z0-9_\-]{40,}", "[hidden]", str(text))
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    with open(RESULT, "w", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')}  {text}\n")


def get(url, params):
    try:
        with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit(f"Instagram refused the key ({err.code}): {err.read().decode('utf-8', 'replace')}")


def check(token):
    me = get("https://graph.instagram.com/v27.0/me", {"fields": "username,account_type", "access_token": token})
    if me.get("username") != USERNAME:
        sys.exit(f"This key belongs to @{me.get('username')}, not @{USERNAME}. Nothing was saved.")
    return me


def store(token, expires_in):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    expires = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    with open(STORE, "w", encoding="utf-8") as fh:
        json.dump({"token": token, "expires": expires.isoformat(timespec="seconds")}, fh)
    result = subprocess.run(["gh", "secret", "set", "IG_TOKEN", "-R", REPO],
                            input=token, text=True, capture_output=True)
    if result.returncode != 0:
        sys.exit(f"Saved locally, but GitHub refused the secret: {result.stderr.strip()}")
    return expires


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("save", "refresh"):
        sys.exit(__doc__)
    if sys.argv[1] == "save":
        token = getpass.getpass("Paste the Instagram access key (it stays hidden), then press Enter: ").strip()
        if not token:
            sys.exit("Nothing was pasted, so nothing was saved. Run it again; right-click pastes if Ctrl+V doesn't.")
        print(f"Got a key of {len(token)} characters. Checking it with Instagram...")
        me = check(token)
        expires = store(token, 60 * 24 * 3600)
    else:
        with open(STORE, encoding="utf-8") as fh:
            old = json.load(fh)["token"]
        fresh = get("https://graph.instagram.com/refresh_access_token",
                    {"grant_type": "ig_refresh_token", "access_token": old})
        me = check(fresh["access_token"])
        expires = store(fresh["access_token"], fresh.get("expires_in", 60 * 24 * 3600))
    print(f"Done. Key for @{me['username']} ({me.get('account_type')}) is saved in GitHub.")
    print(f"Renew it before {expires.astimezone().strftime('%d %b %Y')} with: py token_tool.py refresh")


if __name__ == "__main__":
    note("opened, but closed before a key was entered")
    try:
        main()
    except SystemExit as err:
        note(err.code)
        raise
    except Exception as err:
        note(f"{type(err).__name__}: {err}")
        raise
    note("saved in GitHub")

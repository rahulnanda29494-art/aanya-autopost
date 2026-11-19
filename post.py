#!/usr/bin/env python3
"""Publish Aanya's next due Instagram post through the official Instagram API.

GitHub Actions runs this every hour. It reads queue.json, publishes at most one
post whose time has come, and writes the result back into queue.json.

  python post.py              publish the next due post (needs IG_TOKEN)
  python post.py --dry-run    show what would happen, without calling Instagram
  python post.py --check      check the token and show which account it belongs to
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.instagram.com/v27.0"
HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(HERE, "queue.json")


def api(method, path, params, token):
    query = urllib.parse.urlencode(dict(params, access_token=token))
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{query}")
    else:
        req = urllib.request.Request(url, data=query.encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        # Print Instagram's error body only. The request URL holds the token.
        body = err.read().decode("utf-8", "replace")
        raise RuntimeError(f"Instagram API error {err.code} on {method} {path}: {body}") from None


def load_queue():
    with open(QUEUE, encoding="utf-8") as fh:
        return json.load(fh)


def save_queue(queue):
    with open(QUEUE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(queue, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def next_due(queue, now):
    gap = timedelta(hours=queue["settings"].get("min_hours_between_posts", 20))
    done = [datetime.fromisoformat(p["published_at"]) for p in queue["posts"] if p.get("published_at")]
    if done and now - max(done) < gap:
        return None, f"the last post went out less than {gap.total_seconds() / 3600:g} hours ago"
    for post in queue["posts"]:
        if post["status"] == "queued" and datetime.fromisoformat(post["publish_at"]) <= now:
            return post, None
    return None, "nothing is due yet"


def image_url(post):
    repo = os.environ.get("GITHUB_REPOSITORY", "OWNER/REPO")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    return f"https://raw.githubusercontent.com/{repo}/{branch}/{post['image']}"


def read_caption(post):
    with open(os.path.join(HERE, post["caption"]), encoding="utf-8") as fh:
        return fh.read().strip()


def account(token):
    return api("GET", "me", {"fields": "user_id,username,account_type"}, token)


def publish(post, token, expected_username):
    me = account(token)
    if me.get("username") != expected_username:
        raise RuntimeError(f"token belongs to @{me.get('username')}, not @{expected_username}; nothing was posted")
    ig_id = me["user_id"]
    container = api("POST", f"{ig_id}/media", {
        "image_url": image_url(post),
        "caption": read_caption(post),
        "alt_text": post.get("alt_text", ""),
        "is_ai_generated": "true",
    }, token)["id"]
    # Meta asks for status checks about once a minute, for no more than 5 minutes.
    for _ in range(5):
        status = api("GET", container, {"fields": "status_code"}, token).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not prepare the photo (status {status})")
        time.sleep(60)
    else:
        raise RuntimeError("Instagram was still preparing the photo after 5 minutes")
    return api("POST", f"{ig_id}/media_publish", {"creation_id": container}, token)["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show what would happen, without calling Instagram")
    parser.add_argument("--check", action="store_true", help="check the token and show its account")
    parser.add_argument("--now", help="pretend it is this time (ISO 8601 with offset), for testing")
    args = parser.parse_args()

    queue = load_queue()
    username = queue["settings"]["username"]
    token = os.environ.get("IG_TOKEN", "").strip()
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)

    if args.check:
        if not token:
            sys.exit("IG_TOKEN is not set")
        me = account(token)
        print(f"Token works for @{me.get('username')} (account type: {me.get('account_type')})")
        if me.get("username") != username:
            sys.exit(f"That is not @{username}. Posting would be refused.")
        return

    post, reason = next_due(queue, now)
    if not post:
        print(f"Nothing to post: {reason}.")
        return
    if args.dry_run:
        print(f"Would post {post['id']} (due {post['publish_at']})")
        print(f"  image:   {image_url(post)}")
        print("  AI label: on")
        print(f"  caption: {read_caption(post).splitlines()[0]} ...")
        return
    if not token:
        print(f"{post['id']} is due, but IG_TOKEN is not set yet, so nothing was posted.")
        return

    try:
        media_id = publish(post, token, username)
    except RuntimeError as err:
        post["status"] = "failed"
        post["error"] = str(err)
        save_queue(queue)
        sys.exit(f"Failed to post {post['id']}: {err}")
    post["status"] = "published"
    post["media_id"] = media_id
    post["published_at"] = now.isoformat(timespec="seconds")
    save_queue(queue)
    print(f"Posted {post['id']} as media {media_id}")


if __name__ == "__main__":
    main()

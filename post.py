#!/usr/bin/env python3
"""Publish Aanya's next due Instagram post through the official Instagram API.

GitHub Actions runs this every hour. It reads queue.json, publishes at most one
post whose time has come, and writes the result back into queue.json. A post
with "image" goes out as a photo; a post with "video" goes out as a Reel.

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
    due = [p for p in queue["posts"]
           if p["status"] == "queued" and datetime.fromisoformat(p["publish_at"]) <= now]
    if due:
        return min(due, key=lambda p: datetime.fromisoformat(p["publish_at"])), None
    return None, "nothing is due yet"


def is_reel(post):
    return "video" in post


def media_url(post):
    """Public link Instagram fetches the file from.

    Photos come straight from GitHub. GitHub labels .mp4 files as generic
    downloads, which Instagram can reject, so Reels go through jsDelivr, which
    mirrors the same commit and labels them video/mp4.
    """
    repo = os.environ.get("GITHUB_REPOSITORY", "OWNER/REPO")
    if is_reel(post):
        commit = os.environ.get("GITHUB_SHA", "main")
        return f"https://cdn.jsdelivr.net/gh/{repo}@{commit}/{post['video']}"
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    return f"https://raw.githubusercontent.com/{repo}/{branch}/{post['image']}"


def check_url(url, expected_type):
    """Fetch the link first, so a bad link fails here with a clear reason."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "aanya-autopost"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            kind = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"{url} returned {err.code}; is the file pushed to GitHub?") from None
    except urllib.error.URLError as err:
        raise RuntimeError(f"could not reach {url}: {err.reason}") from None
    if not kind.startswith(expected_type):
        raise RuntimeError(f"{url} is served as {kind!r}, not {expected_type}; Instagram would refuse it")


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
    url = media_url(post)
    params = {"caption": read_caption(post), "is_ai_generated": "true"}
    if is_reel(post):
        check_url(url, "video/")
        params.update(media_type="REELS", video_url=url)
        what = "Reel"
    else:
        check_url(url, "image/")
        params.update(image_url=url, alt_text=post.get("alt_text", ""))   # alt text is photos only
        what = "photo"
    container = api("POST", f"{ig_id}/media", params, token)["id"]
    # Meta asks for status checks about once a minute, for no more than 5 minutes.
    for _ in range(5):
        status = api("GET", container, {"fields": "status_code"}, token).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not prepare the {what} (status {status})")
        time.sleep(60)
    else:
        raise RuntimeError(f"Instagram was still preparing the {what} after 5 minutes")
    return api("POST", f"{ig_id}/media_publish", {"creation_id": container}, token)["id"]


def missing_files(queue):
    """Queued posts whose photo, video or caption file is not in the folder."""
    problems = []
    for post in queue["posts"]:
        if post["status"] != "queued":
            continue
        for key in ("image", "video", "caption"):
            if key in post and not os.path.exists(os.path.join(HERE, post[key])):
                problems.append(f"{post['id']}: {post[key]} is missing")
        if "image" not in post and "video" not in post:
            problems.append(f"{post['id']}: needs an image or a video")
    return problems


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
            sys.exit("IG_TOKEN is not set. Save the key with: py token_tool.py save")
        try:
            me = account(token)
        except RuntimeError as err:
            sys.exit(f"Instagram refused the key: {err}")
        print(f"Key works for @{me.get('username')} (account type: {me.get('account_type')})")
        if me.get("username") != username:
            sys.exit(f"That is not @{username}. Posting would be refused.")
        # Only a key with publishing permission can read this, so it proves posting will be allowed.
        try:
            limit = api("GET", f"{me['user_id']}/content_publishing_limit", {"fields": "quota_usage"}, token)
        except RuntimeError as err:
            sys.exit(f"The key can't publish. Regenerate it with publishing allowed. {err}")
        used = (limit.get("data") or [{}])[0].get("quota_usage", 0)
        print(f"Publishing is allowed ({used} posts used in the last 24 hours). Nothing was posted.")
        return

    problems = missing_files(queue)
    if problems:
        sys.exit("Fix the queue first:\n  " + "\n  ".join(problems))

    post, reason = next_due(queue, now)
    if args.dry_run:
        print("Queue:")
        for p in sorted(queue["posts"], key=lambda p: p["publish_at"]):
            print(f"  {p['publish_at']}  {'Reel ' if is_reel(p) else 'photo'}  {p['status']:<9}  {p['id']}")
    if not post:
        print(f"Nothing to post: {reason}.")
        return
    if args.dry_run:
        print(f"Would post {post['id']} as a {'Reel' if is_reel(post) else 'photo'} (due {post['publish_at']})")
        print(f"  file:     {media_url(post)}")
        print("  AI label: on")
        print(f"  caption:  {read_caption(post).splitlines()[0]} ...")
        return
    if not token:
        # Fail the run, so GitHub emails you instead of quietly reporting success.
        sys.exit(f"{post['id']} is due, but IG_TOKEN is not set, so nothing was posted. "
                 "Save the key with: py token_tool.py save")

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

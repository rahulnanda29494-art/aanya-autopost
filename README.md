# Aanya autopost

Posts [@malhotraanya449](https://www.instagram.com/malhotraanya449/)'s queued photos to Instagram on schedule, through Instagram's official API. Aanya is an AI-created character, and every post goes out with Instagram's AI label turned on.

## How it works

- `queue.json` lists each post: photo, caption, alt text and time (IST).
- GitHub Actions runs `post.py` every hour, at 5 minutes past.
- When a post's time has passed, it publishes that one post and marks it `published`.
- It posts at most once every 20 hours, so a backlog goes out one a day instead of all at once.
- It refuses to post if the access key belongs to any account other than @malhotraanya449.
- If Instagram rejects a post, that post is marked `failed` with the reason, and GitHub emails you about the failed run.

## Add a post

1. Add a JPEG to `images/` (4:5, e.g. 1122x1402).
2. Add the caption to `captions/`.
3. Add an entry to `queue.json` with `"status": "queued"`.

## The access key

The Instagram access key lives in the repository secret `IG_TOKEN` and lasts 60 days. On your own computer:

```
py token_tool.py save      # first time: paste the key (hidden)
py token_tool.py refresh   # every ~50 days: renew it
```

## Check without posting

```
py post.py --dry-run
```

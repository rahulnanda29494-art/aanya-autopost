# Aanya autopost

Posts [@malhotraanya449](https://www.instagram.com/malhotraanya449/)'s queued photos and Reels to Instagram on schedule, through Instagram's official API. Aanya is an AI-created character, and every post goes out with Instagram's AI label turned on.

## How it works

- `queue.json` lists each post: photo or video, caption, alt text (photos only) and time (IST).
- GitHub Actions runs `post.py` every hour, at 5 minutes past.
- When a post's time has passed, it publishes that one post and marks it `published`. If several are due, the earliest goes first.
- It posts at most once every 20 hours, so a backlog goes out one a day instead of all at once.
- It refuses to post if the access key belongs to any account other than @malhotraanya449.
- If Instagram rejects a post, that post is marked `failed` with the reason, and GitHub emails you about the failed run.

## Add a photo

1. Add a JPEG to `images/` (4:5, e.g. 1122x1402).
2. Add the caption to `captions/`.
3. Add an entry to `queue.json` with `"image"`, `"alt_text"` and `"status": "queued"`.

## Add a Reel

1. Turn the Kling clip into a Reel file:

   ```
   py make_reel.py ..\aanya-reels\kling\clip.mp4 reels\clip.mp4 --hook "line one|line two"
   ```

   A landscape clip is cropped to 4:5 around Aanya and laid over a blurred copy of itself, at 1080x1920. If the crop misses her, move it with `--center X` (source pixels; 640 is the middle of a 1280-wide clip), or `--center 3.08=700` to move it after a cut at 3.08 seconds. A clip made in 9:16 in Kling is only resized, and looks sharpest, so make future clips vertical.
2. Watch the result. Kling writes her speech itself, so check what she actually says before it goes out.
3. Add the caption to `captions/`.
4. Add an entry to `queue.json` with `"video": "reels/clip.mp4"` and `"status": "queued"`. Reels take no alt text.

Keep Reel files under 20 MB. Instagram fetches them through jsDelivr (GitHub labels .mp4 files in a way Instagram may refuse), and jsDelivr won't serve anything bigger.

## The access key

The poster needs an Instagram access key for @malhotraanya449. Get it once:

1. In the Instagram app, switch @malhotraanya449 to a professional (Creator) account, if it isn't one already.
2. On [developers.facebook.com](https://developers.facebook.com/apps), create an app with the use case for managing content on Instagram.
3. In the app, open **Instagram > API setup with Instagram login**, choose **Generate access tokens**, add @malhotraanya449 and allow publishing. Meta moves these menus around, so look for that name.
4. Copy the key it shows, then on your own computer run `py token_tool.py save` and paste it. It stays hidden, and is checked against @malhotraanya449 before it goes into the repository secret `IG_TOKEN`.

The key lasts 60 days. Renew it every ~50 days:

```
py token_tool.py refresh
```

## Check without posting

```
py post.py --dry-run
```

This lists the queue, says what would go out next, and stops if a queued post's file is missing.

GitHub pauses hourly runs in a public repository after 60 days with no commits. Each post commits `queue.json`, so this only happens if the queue runs dry. Turn it back on from the repository's Actions tab.

# Threads Affiliate Autoposter

Paste an affiliate product link, and the bot:

1. **Reads the product page**: name, price, photos, description.
2. **Writes the post with Claude.** The copy is conversational, aimed at getting replies, and never invents specs or discounts.
3. **Makes the visual**: a 4:5 product image card, or a 9:16 ~13-second video with slow zoom, text slides and a price badge.
4. **Schedules it** into your next free daily slot (Malaysia time by default).
5. **Publishes it to Threads** through the official API. The affiliate link goes in the **first reply**, with an `#ad` disclosure.
6. **Adds posts that only give value** (tips, questions, hot takes, no links) between product posts. Accounts that only sell don't gain followers.

Everything runs free on **GitHub Actions**. You don't need a server or keep a computer on.

```
 You (phone)                    GitHub Actions                              Threads
 ───────────                    ──────────────                              ───────
 New issue: <link>  ──►  scrape → Claude copy → image/video → queue  ──►  preview comment on your issue
 comment "approve"/"cancel"/"post now"
                         every 15 min: publish due posts  ──────────────►  post + link reply
                         weekly: refresh Threads token
```

---

## Setup (about 30 minutes, one time)

### 1. Create the GitHub repo
1. Create a new **public** repository on GitHub and upload this folder.
   It has to be public because Threads downloads your images and videos from `raw.githubusercontent.com`. Your keys stay private in GitHub *Secrets*. If you want a private repo, see "Private repo" below.
2. **Settings → Actions → General → Workflow permissions** → choose **Read and write**.
3. **Issues** must be enabled (they are by default).

### 2. Get a Claude API key
Get a key at <https://console.anthropic.com> → *API Keys*. Writing one post costs about a cent.
Add it as a repo secret: **Settings → Secrets and variables → Actions → New secret**: `ANTHROPIC_API_KEY`.
(Without a key the bot still works, but it uses a plain template caption.)

### 3. Get Threads API access
1. Go to <https://developers.facebook.com/apps> → **Create app** → choose the **"Access the Threads API"** use case.
2. Under *Use cases → Customize*, add the permissions `threads_basic`, `threads_content_publish` and `threads_manage_replies`.
3. Under *App roles → Roles*, add your Threads account as a **Threads Tester**. Then on Threads (web) go to
   *Settings → Account → Website permissions → Invites* and accept the invite.
4. Open the **Graph API Explorer** (or the *User Token Generator* in the use-case settings), pick the Threads app,
   generate a token with those 3 permissions, then **exchange it for a long-lived token** (it lasts 60 days):
   ```bash
   curl "https://graph.threads.net/access_token?grant_type=th_exchange_token&client_secret=APP_SECRET&access_token=SHORT_TOKEN"
   ```
5. Add the secret `THREADS_ACCESS_TOKEN` with the long-lived token.
   (Optional: add `THREADS_USER_ID`. The bot uses `me` if you leave it out.)
6. Optional, for automatic token renewal: create a fine-grained personal access token for this repo with
   *Secrets: read & write* and save it as the secret `GH_PAT`. The weekly workflow then keeps your Threads token alive.
   If you skip this, repeat step 4 every ~55 days.

You don't need App Review to post to your **own** account as a tester.

### 4. Personalize `settings.yaml`
Edit it on GitHub (pencil icon):
- `persona`, `niche`, `language`: who you are and how the posts should sound. For example, `language: "Bahasa Melayu (santai)"`.
- `post_times`, `timezone`, `max_posts_per_day`: your schedule.
- `media_type`: `image` (default), `video` or `text`.
- `value_posts_per_product`: `1` gives a 50/50 mix (recommended for growth).
- `require_approval: true` makes every post wait for your "approve" comment.
- `brand`: your @handle and colours.

---

## Daily use

**From your phone (GitHub app):** open a **New issue** in the repo and paste the affiliate link.
Anything else you type becomes a note for the copywriter, for example:

```
https://s.shopee.com.my/xxxxx
12.12 deal, great for students, video
```

About a minute later the bot comments on the issue with the image preview, the caption, the link reply and the scheduled time.
Then reply on the issue:
- `approve`: schedules it (only needed when `require_approval: true`)
- `post now`: publishes immediately
- `cancel`: drops it

**Other ways to add a product:** *Actions → Add product → Run workflow* gives you a form with title, price and image fields.
Or run it locally:

```bash
pip install -r requirements.txt
```

```bash
export ANTHROPIC_API_KEY=... THREADS_ACCESS_TOKEN=... GITHUB_REPOSITORY=you/your-repo
```

```bash
python -m bot add "https://affiliate.link/..." --type video --notes "12.12 deal"
```

Other commands: `python -m bot list`, `show <id>`, `cancel <id>`, `post-now <id>`, `value-posts 3`, `publish-due --dry-run`, `whoami`.

### When the store blocks the scraper (Shopee often does)
Some stores load their pages with JavaScript and block bots, so the bot can't read the name or photo.
In that case, use the form and fill in **title**, **price** and **image** (right-click the product photo → copy image address),
or put the details in the issue text. Claude writes from whatever it gets.

---

## Growth and income tips that are built in, and some that you should add yourself
- **The link goes in a reply, not the post.** Posts with outbound links tend to get less reach. The post makes people curious, and the reply carries the link.
- **The 50/50 value mix** is what makes people follow you instead of scrolling past an ad account.
- **Reply to comments yourself** within the first hour. Replies are the strongest reach signal on Threads, and the bot can't fake that part.
- **Post 2–3 times a day, not 20.** Threads limits API accounts to 250 posts a day, and spammy volume gets accounts restricted.
- **Disclose affiliate links.** The bot always adds `#ad · affiliate link` to the link reply. Malaysian and most other ad rules, and Meta's policies, require this, so keep it in `disclosure`.
- Look at which posts got clicks in your Shopee, Lazada or Amazon affiliate dashboard, then add more products like those.

## Private repo
Set `media_hosting: s3` and use a public bucket. Cloudflare R2 is free up to 10 GB. Add the secrets `S3_BUCKET`, `S3_ENDPOINT_URL`,
`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, and set `media_base_url` to the bucket's public URL.

## Files
| Path | What it does |
|---|---|
| `bot/scrape.py` | reads product name, price and images (OpenGraph + JSON-LD) |
| `bot/copywriter.py` | Claude prompts for product posts and posts that only give value |
| `bot/media.py` | image card (Pillow) and video (ffmpeg) |
| `bot/threads_api.py` | Threads API: container → publish, replies, token refresh |
| `bot/scheduler.py` | picks the next free time slot |
| `data/queue.json` | the post queue (the workflows commit it back to the repo) |
| `.github/workflows/` | add-product, publish (every 15 min), refresh-token (weekly) |

## Troubleshooting
- **"Media download has failed"**: the repo isn't public, or the image was pushed less than a minute ago. The bot retries 3 times.
- **Token errors**: run *Actions → Refresh Threads token*, or create a new long-lived token.
- Check what's queued: open `data/queue.json` or run `python -m bot list`. Failed posts show the reason in `error`.

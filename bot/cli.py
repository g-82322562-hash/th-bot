"""Command line entry point.

  python -m bot add <affiliate_url> [--type image|video|text] [--title ..] [--price ..]
                    [--currency MYR] [--image URL]... [--notes ".."] [--at "2026-12-20 20:30"]
  python -m bot list
  python -m bot publish-due [--dry-run]
  python -m bot approve <id> | cancel <id> | post-now <id>
  python -m bot value-posts <count>
  python -m bot whoami
  python -m bot refresh-token
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from . import copywriter, media, scheduler
from .config import MEDIA_DIR, Queue, env, load_settings, new_post, now_utc
from .hosting import public_url
from .scrape import fetch_product
from .threads_api import ThreadsClient, ThreadsError


def _client() -> ThreadsClient:
    return ThreadsClient(env("THREADS_ACCESS_TOKEN", required=True), env("THREADS_USER_ID", "me"))


def _status_for_new(settings: dict) -> str:
    return "draft" if settings.get("require_approval") else "queued"


def cmd_add(a, settings, q: Queue) -> None:
    print(f"→ Reading product page {a.url}")
    product = fetch_product(a.url)
    for field in ("title", "price", "currency", "description"):
        if getattr(a, field, None):
            product[field] = getattr(a, field)
    if a.image:
        product["images"] = a.image + product.get("images", [])
    print(f"  title: {product.get('title')!r}  price: {product.get('price')} {product.get('currency') or ''}"
          f"  images: {len(product['images'])}")
    if not product.get("title") and not a.notes:
        print("  ! Couldn't read the product name (store may block bots). "
              "Re-run with --title/--price/--image or --notes for better results.")

    print("→ Writing copy")
    copy = copywriter.write_product_copy(settings, product, a.notes or "")

    media_type = a.type or settings.get("media_type", "image")
    post = new_post("affiliate", affiliate_url=a.url, product=product, text=copy["post_text"],
                    reply_text=copy["reply_text"], topic_tag=copy.get("topic_tag") or None,
                    media_type=media_type, status=_status_for_new(settings), copy=copy,
                    source_issue=a.issue)
    print(f"→ Generating {media_type}")
    try:
        if media_type == "image":
            path = media.make_image(product, copy, settings["brand"], MEDIA_DIR / f"{post['id']}.jpg")
            post["media_files"] = [str(path.relative_to(MEDIA_DIR.parent))]
        elif media_type == "video":
            path = media.make_video(product, copy, settings["brand"], MEDIA_DIR / f"{post['id']}.mp4")
            post["media_files"] = [str(path.relative_to(MEDIA_DIR.parent))]
    except Exception as e:  # noqa: BLE001
        print(f"  ! media generation failed ({e}); falling back to text post")
        post["media_type"] = "text"

    if a.at:
        tz = ZoneInfo(settings.get("timezone", "UTC"))
        post["scheduled_at"] = datetime.fromisoformat(a.at).replace(tzinfo=tz).astimezone(ZoneInfo("UTC")).isoformat()
    else:
        post["scheduled_at"] = scheduler.next_free_slot(settings, q.posts)
    q.add(post)

    n_value = int(settings.get("value_posts_per_product", 0))
    if n_value and not a.no_value:
        recent = [p["text"] for p in q.posts if p["kind"] == "value"]
        for text in copywriter.write_value_posts(settings, n_value, recent):
            vp = new_post("value", text=text, status=_status_for_new(settings), source_issue=a.issue,
                          scheduled_at=scheduler.next_free_slot(settings, q.posts))
            q.add(vp)
            print(f"  + value post {vp['id']} at {scheduler.local(vp['scheduled_at'], settings)}")
    q.save()
    _print_post(post, settings)
    _write_summary(post, settings)


def _print_post(p: dict, settings: dict) -> None:
    print("\n" + "=" * 60)
    print(f"[{p['id']}] {p['kind']} · {p['media_type']} · {p['status']} · "
          f"{scheduler.local(p['scheduled_at'], settings) if p.get('scheduled_at') else '-'}")
    print("-" * 60 + f"\n{p['text']}")
    if p.get("reply_text"):
        print("-" * 25 + " reply " + "-" * 28)
        print(p["reply_text"].replace("{LINK}", p.get("affiliate_url") or ""))
    if p.get("media_files"):
        print(f"media: {', '.join(p['media_files'])}")
    print("=" * 60)


def _write_summary(p: dict, settings: dict) -> None:
    """Markdown preview used by the GitHub workflow to comment on the issue."""
    path = os.environ.get("PREVIEW_FILE")
    if not path:
        return
    lines = [f"### Post `{p['id']}` scheduled for **{scheduler.local(p['scheduled_at'], settings)}** "
             f"({settings.get('timezone')})", ""]
    if p.get("media_files"):
        repo, branch = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_REF_NAME", "main")
        if p["media_type"] == "image" and repo:
            lines += [f"![preview](https://raw.githubusercontent.com/{repo}/{branch}/{p['media_files'][0]})", ""]
        else:
            lines += [f"Media: `{p['media_files'][0]}`", ""]
    lines += ["**Post**", "", *[f"> {l}" for l in p["text"].splitlines()], ""]
    if p.get("reply_text"):
        lines += ["**First reply**", "",
                  *[f"> {l}" for l in p["reply_text"].replace("{LINK}", p["affiliate_url"]).splitlines()], ""]
    if p["status"] == "draft":
        lines += ["⏸ Waiting for approval: comment **approve** to schedule it, or **cancel** to drop it."]
    else:
        lines += ["✅ Queued. Comment **cancel** to drop it, or **post now** to publish immediately."]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _publish(p: dict, settings: dict, client: ThreadsClient, dry: bool) -> None:
    text = p["text"].replace("{LINK}", p.get("affiliate_url") or "")
    mt = p["media_type"].upper()
    url = None
    if mt in ("IMAGE", "VIDEO"):
        url = public_url(MEDIA_DIR.parent / p["media_files"][0], settings)
    if dry:
        print(f"[dry-run] would publish {p['id']} ({mt}) {url or ''}\n{text}")
        return
    p["threads_post_id"] = client.post(text, mt, url, topic_tag=p.get("topic_tag"))
    print(f"  ✓ published {p['id']} → {p['threads_post_id']}")
    if p.get("reply_text") and settings.get("link_in_reply", True):
        reply = p["reply_text"].replace("{LINK}", p.get("affiliate_url") or "")
        try:
            p["threads_reply_id"] = client.post(reply, "TEXT", reply_to_id=p["threads_post_id"])
            print(f"  ✓ link reply → {p['threads_reply_id']}")
        except ThreadsError as e:
            p["error"] = f"reply failed: {e}"
            print(f"  ! link reply failed: {e}")


def cmd_publish_due(a, settings, q: Queue) -> None:
    due = sorted((p for p in q.posts if p["status"] == "queued" and p.get("scheduled_at")
                  and datetime.fromisoformat(p["scheduled_at"]) <= now_utc()),
                 key=lambda p: p["scheduled_at"])
    if not due:
        print("Nothing due.")
        return
    client = None if a.dry_run else _client()
    for p in due[: a.max]:
        try:
            _publish(p, settings, client, a.dry_run)
            if not a.dry_run:
                p["status"] = "published"
                p["published_at"] = now_utc().isoformat()
        except (ThreadsError, Exception) as e:  # noqa: BLE001
            p["attempts"] = p.get("attempts", 0) + 1
            p["error"] = str(e)[:500]
            print(f"  ! {p['id']} failed (attempt {p['attempts']}): {e}")
            if p["attempts"] >= 3:
                p["status"] = "failed"
        q.save()


def cmd_list(a, settings, q: Queue) -> None:
    rows = sorted(q.posts, key=lambda p: p.get("scheduled_at") or "")
    for p in rows:
        if not a.all and p["status"] in ("published", "cancelled"):
            continue
        when = scheduler.local(p["scheduled_at"], settings) if p.get("scheduled_at") else "-"
        first = p["text"].splitlines()[0][:60] if p["text"] else ""
        print(f"{p['id']}  {p['status']:<9} {when:<16} {p['kind']:<9} {p['media_type']:<5} {first}")


def _set_status(q: Queue, settings, post_id: str, status: str) -> dict:
    p = q.get(post_id)
    p["status"] = status
    if status == "queued" and (not p.get("scheduled_at") or
                               datetime.fromisoformat(p["scheduled_at"]) < now_utc()):
        p["scheduled_at"] = scheduler.next_free_slot(settings, q.posts)
    q.save()
    print(f"{p['id']} → {status}" + (f" at {scheduler.local(p['scheduled_at'], settings)}"
                                     if status == "queued" else ""))
    return p


def cmd_by_issue(a, settings, q: Queue) -> None:
    """approve/cancel/post-now every post created from a GitHub issue."""
    hits = [p for p in q.posts if str(p.get("source_issue")) == str(a.issue)]
    for p in hits:
        if p["status"] in ("published",):
            continue
        if a.action == "approve" and p["status"] == "draft":
            _set_status(q, settings, p["id"], "queued")
        elif a.action == "cancel":
            _set_status(q, settings, p["id"], "cancelled")
        elif a.action == "post-now" and p["status"] in ("queued", "draft"):
            p["status"], p["scheduled_at"] = "queued", now_utc().isoformat()
            q.save()
            print(f"{p['id']} → publishing now")


def cmd_value(a, settings, q: Queue) -> None:
    recent = [p["text"] for p in q.posts if p["kind"] == "value"]
    for text in copywriter.write_value_posts(settings, a.count, recent):
        p = q.add(new_post("value", text=text, status=_status_for_new(settings),
                           scheduled_at=scheduler.next_free_slot(settings, q.posts)))
        _print_post(p, settings)
    q.save()


def cmd_refresh(a, settings, q) -> None:
    data = ThreadsClient.refresh_long_lived(env("THREADS_ACCESS_TOKEN", required=True))
    days = int(data.get("expires_in", 0)) // 86400
    out = os.environ.get("NEW_TOKEN_FILE")
    if out:
        with open(out, "w") as f:
            f.write(data["access_token"])
        print(f"Token refreshed, valid ~{days} days (written to NEW_TOKEN_FILE).")
    else:
        print(f"Token refreshed, valid ~{days} days:\n{data['access_token']}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="bot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add")
    s.add_argument("url")
    s.add_argument("--type", choices=["image", "video", "text"])
    s.add_argument("--title"); s.add_argument("--price"); s.add_argument("--currency")
    s.add_argument("--description")
    s.add_argument("--image", action="append", default=[], help="extra product image URL (repeatable)")
    s.add_argument("--notes", help="anything the copy should mention: discount, who it's for, your experience")
    s.add_argument("--at", help='exact local time, e.g. "2026-12-20 20:30"')
    s.add_argument("--no-value", action="store_true", help="don't generate value posts this time")
    s.add_argument("--issue", help=argparse.SUPPRESS)
    s = sub.add_parser("publish-due"); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--max", type=int, default=2)
    s = sub.add_parser("list"); s.add_argument("--all", action="store_true")
    for name in ("approve", "cancel", "post-now"):
        s = sub.add_parser(name); s.add_argument("id")
    s = sub.add_parser("issue-action"); s.add_argument("issue"); s.add_argument("action")
    s = sub.add_parser("value-posts"); s.add_argument("count", type=int)
    sub.add_parser("whoami"); sub.add_parser("refresh-token"); sub.add_parser("show").add_argument("id")
    a = ap.parse_args(argv)

    settings, q = load_settings(), Queue()
    if a.cmd == "add":
        cmd_add(a, settings, q)
    elif a.cmd == "publish-due":
        cmd_publish_due(a, settings, q)
    elif a.cmd == "list":
        cmd_list(a, settings, q)
    elif a.cmd == "approve":
        _set_status(q, settings, a.id, "queued")
    elif a.cmd == "cancel":
        _set_status(q, settings, a.id, "cancelled")
    elif a.cmd == "post-now":
        p = q.get(a.id); p["status"], p["scheduled_at"] = "queued", now_utc().isoformat(); q.save()
        cmd_publish_due(argparse.Namespace(dry_run=False, max=1), settings, q)
    elif a.cmd == "issue-action":
        cmd_by_issue(a, settings, q)
    elif a.cmd == "value-posts":
        cmd_value(a, settings, q)
    elif a.cmd == "show":
        _print_post(q.get(a.id), settings)
    elif a.cmd == "whoami":
        c = _client()
        print(json.dumps({"me": c.me(), "limit": c.publishing_limit()}, indent=2))
    elif a.cmd == "refresh-token":
        cmd_refresh(a, settings, q)


if __name__ == "__main__":
    main(sys.argv[1:])

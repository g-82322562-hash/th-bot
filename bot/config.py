"""Settings, paths and the JSON post queue."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
QUEUE_FILE = ROOT / "data" / "queue.json"
MEDIA_DIR = ROOT / "media"


def load_settings() -> dict:
    with open(ROOT / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.environ.get(name, default)
    if required and not val:
        raise SystemExit(f"Missing environment variable {name}. See README.md -> Setup.")
    return val


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Queue:
    """A tiny JSON-file queue. Each post is a dict; see new_post()."""

    def __init__(self, path: Path = QUEUE_FILE):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"posts": []}

    @property
    def posts(self) -> list[dict]:
        return self.data["posts"]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, post_id: str) -> dict:
        for p in self.posts:
            if p["id"] == post_id or p["id"].startswith(post_id):
                return p
        raise SystemExit(f"No post with id {post_id}")

    def add(self, post: dict) -> dict:
        self.posts.append(post)
        return post


def new_post(kind: str, **fields) -> dict:
    """kind: 'affiliate' (has a link) or 'value' (engagement-only)."""
    post = {
        "id": uuid.uuid4().hex[:10],
        "kind": kind,
        "status": "queued",          # draft -> queued -> published | failed | cancelled
        "created_at": now_utc().isoformat(),
        "scheduled_at": None,
        "media_type": "text",
        "media_files": [],
        "text": "",
        "reply_text": "",
        "affiliate_url": None,
        "product": None,
        "threads_post_id": None,
        "threads_reply_id": None,
        "error": None,
    }
    post.update(fields)
    return post

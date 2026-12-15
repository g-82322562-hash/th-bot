"""Writes Threads copy with Claude (falls back to a template if no API key)."""
from __future__ import annotations

import json
import os

import anthropic

THREADS_LIMIT = 500  # Threads max characters per post

POST_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string", "description": "Max 8 words, scroll-stopping, used as the image/video headline"},
        "subhook": {"type": "string", "description": "Max 10 words, supporting line for the image"},
        "bullets": {"type": "array", "items": {"type": "string"}, "description": "3 short benefit bullets (max 5 words each) for the video slides"},
        "post_text": {"type": "string", "description": "The main Threads post, under 400 characters"},
        "reply_text": {"type": "string", "description": "First reply that carries the link. Use the literal placeholder {LINK}"},
        "topic_tag": {"type": "string", "description": "One Threads topic tag, single word or short phrase, no #"},
    },
    "required": ["hook", "subhook", "bullets", "post_text", "reply_text", "topic_tag"],
    "additionalProperties": False,
}

VALUE_SCHEMA = {
    "type": "object",
    "properties": {
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"post_text": {"type": "string"}},
                "required": ["post_text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["posts"],
    "additionalProperties": False,
}

GUIDE = """You write Threads posts that grow an account AND earn affiliate commissions.
What works on Threads:
- Sound like a real person talking to a friend, never like an ad. No "Introducing", no "Don't miss out", no ALL CAPS.
- First line is the hook: a relatable problem, a surprising result, a hot take or a specific number.
- Be specific (what it does, who it's for, one honest downside or caveat builds trust).
- End with a light question or opinion prompt so people reply (replies drive reach).
- Max 1 emoji per line, at most 3 in total. No hashtag spam (Threads uses one topic tag).
- Never invent facts, specs, reviews, ratings or discounts that are not in the product data. If the price is unknown, don't state one.
- Never claim you personally used the product unless the notes say so; phrase as "found", "spotted", "this looks".
"""


def _client() -> anthropic.Anthropic | None:
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None
    return anthropic.Anthropic()


def _ask_json(settings: dict, system: str, user: str, schema: dict) -> dict:
    client = _client()
    if client is None:
        raise RuntimeError("no Anthropic credentials")
    resp = client.beta.messages.create(
        model=settings.get("claude_model", "claude-opus-5-5"),
        max_tokens=4000,
        system=system,
        messages=[{"role": "user", "content": user}],
        thinking={"type": "adaptive"},
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


def _system(settings: dict) -> str:
    return (f"{GUIDE}\nAccount persona: {settings['persona']}\nNiche: {settings['niche']}\n"
            f"Write everything in: {settings['language']}.")


def write_product_copy(settings: dict, product: dict, notes: str = "") -> dict:
    disclosure = settings.get("disclosure", "#ad")
    user = (
        "Write one Threads post for this affiliate product.\n"
        f"Product data (scraped, may be partial):\n{json.dumps(product, ensure_ascii=False, indent=2)}\n"
        f"My notes: {notes or '(none)'}\n\n"
        f"post_text must NOT contain any URL. "
        + ("The link goes in reply_text as {LINK}; post_text should hint 'link in the replies' naturally. "
           if settings.get("link_in_reply", True) else
           "Put {LINK} at the end of post_text; reply_text can be an empty string. ")
        + f"reply_text must include this disclosure: \"{disclosure}\"."
    )
    try:
        out = _ask_json(settings, _system(settings), user, POST_SCHEMA)
    except Exception as e:  # noqa: BLE001 - any failure falls back to template copy
        print(f"  ! Claude copy failed ({e}); using template copy")
        out = _template_copy(settings, product)
    return _finalize(settings, out)


def _template_copy(settings: dict, product: dict) -> dict:
    title = (product.get("title") or "this find")[:80]
    price = f" for {product.get('currency') or ''} {product['price']}".rstrip() if product.get("price") else ""
    return {
        "hook": "Found something worth sharing",
        "subhook": title[:60],
        "bullets": ["Practical", "Good value", "Worth a look"],
        "post_text": f"Okay this one's actually useful: {title}{price}.\n\nWould you buy it or skip? Link in the replies 👇",
        "reply_text": "Here you go: {LINK}\n\n" + settings.get("disclosure", "#ad"),
        "topic_tag": "",
    }


def _finalize(settings: dict, out: dict) -> dict:
    disclosure = settings.get("disclosure", "#ad")
    if settings.get("link_in_reply", True):
        if "{LINK}" not in out["reply_text"]:
            out["reply_text"] = "{LINK}\n\n" + out["reply_text"]
        if disclosure.split()[0].lower() not in out["reply_text"].lower():
            out["reply_text"] += f"\n\n{disclosure}"
    else:
        if "{LINK}" not in out["post_text"]:
            out["post_text"] += "\n\n{LINK}"
        if disclosure.split()[0].lower() not in out["post_text"].lower():
            out["post_text"] += f"\n{disclosure}"
    out["post_text"] = out["post_text"][:THREADS_LIMIT - 30]
    out["reply_text"] = out["reply_text"][:THREADS_LIMIT - 30]
    return out


def write_value_posts(settings: dict, count: int, recent: list[str]) -> list[str]:
    """Engagement-only posts (no links) that make people follow the account."""
    user = (
        f"Write {count} standalone Threads posts for this account that contain NO links and NO selling. "
        "Mix: a useful tip, a relatable observation, a question that invites opinions, a mini hot take, "
        "a 'things I wish I knew' list. Each under 350 characters. "
        "Avoid repeating these recent posts:\n- " + "\n- ".join(recent[-15:] or ["(none)"])
    )
    try:
        out = _ask_json(settings, _system(settings), user, VALUE_SCHEMA)
        return [p["post_text"][:THREADS_LIMIT] for p in out["posts"]][:count]
    except Exception as e:  # noqa: BLE001
        print(f"  ! Claude value posts failed ({e}); skipping")
        return []

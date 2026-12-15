"""Pull title / price / images / description from a product link.

Works with most stores that publish OpenGraph or schema.org JSON-LD
(Amazon, Lazada, TikTok Shop, Shopify stores, many others). Some stores
(e.g. Shopee) render with JavaScript and block bots, so every field can be
overridden by hand when you add the product.
"""
from __future__ import annotations

import json
import re

import requests
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def _first(*vals):
    for v in vals:
        if v:
            return v.strip() if isinstance(v, str) else v
    return None


def _jsonld_products(soup: BeautifulSoup) -> list[dict]:
    found = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if "@graph" in item:
                    stack.extend(item["@graph"])
                t = item.get("@type")
                if t == "Product" or (isinstance(t, list) and "Product" in t):
                    found.append(item)
    return found


def fetch_product(url: str, timeout: int = 20) -> dict:
    """Return {'url','final_url','title','description','price','currency','images','brand'}.
    Never raises on scrape problems: returns whatever it could find."""
    info = {"url": url, "final_url": url, "title": None, "description": None,
            "price": None, "currency": None, "images": [], "brand": None}
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-MY,en;q=0.9"},
                         timeout=timeout, allow_redirects=True)
        info["final_url"] = r.url
        html = r.text
    except requests.RequestException as e:
        info["scrape_error"] = str(e)
        return info

    soup = BeautifulSoup(html, "html.parser")

    def meta(*names):
        for n in names:
            tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if tag and tag.get("content"):
                return tag["content"]
        return None

    products = _jsonld_products(soup)
    p = products[0] if products else {}
    offers = p.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    brand = p.get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name")

    info["title"] = _first(p.get("name"), meta("og:title", "twitter:title"),
                           soup.title.string if soup.title else None)
    info["description"] = _first(p.get("description"), meta("og:description", "description"))
    info["price"] = _first(str(offers.get("price") or offers.get("lowPrice") or "") or None,
                           meta("product:price:amount", "og:price:amount"))
    info["currency"] = _first(offers.get("priceCurrency"),
                              meta("product:price:currency", "og:price:currency"))
    info["brand"] = brand

    imgs = p.get("image") or []
    if isinstance(imgs, (str, dict)):
        imgs = [imgs]
    imgs = [i.get("url") if isinstance(i, dict) else i for i in imgs]
    og = meta("og:image", "og:image:secure_url", "twitter:image")
    if og:
        imgs.append(og)
    seen, clean = set(), []
    for i in imgs:
        if i and i.startswith("//"):
            i = "https:" + i
        if i and i.startswith("http") and i not in seen:
            seen.add(i)
            clean.append(i)
    info["images"] = clean[:6]

    if info["description"]:
        info["description"] = re.sub(r"\s+", " ", info["description"])[:1500]
    return info


def download_image(url: str, timeout: int = 20) -> bytes | None:
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
        r.raise_for_status()
        if "image" not in r.headers.get("Content-Type", "image"):
            return None
        return r.content
    except requests.RequestException:
        return None

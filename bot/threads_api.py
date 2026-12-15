"""Minimal client for the official Threads API (graph.threads.net).

Publishing is two steps: create a media container, then publish it.
Docs: https://developers.facebook.com/docs/threads/posts
"""
from __future__ import annotations

import time

import requests

BASE = "https://graph.threads.net/v1.0"


class ThreadsError(RuntimeError):
    pass


class ThreadsClient:
    def __init__(self, access_token: str, user_id: str = "me"):
        self.token = access_token
        self.user_id = user_id or "me"

    def _req(self, method: str, path: str, **params) -> dict:
        params["access_token"] = self.token
        r = requests.request(method, f"{BASE}/{path}", params=params, timeout=60)
        try:
            data = r.json()
        except ValueError:
            raise ThreadsError(f"HTTP {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400 or "error" in data:
            raise ThreadsError(str(data.get("error", data)))
        return data

    def me(self) -> dict:
        return self._req("GET", "me", fields="id,username,threads_profile_picture_url")

    def publishing_limit(self) -> dict:
        return self._req("GET", f"{self.user_id}/threads_publishing_limit",
                         fields="quota_usage,config")

    def create_container(self, text: str, media_type: str = "TEXT", image_url: str | None = None,
                         video_url: str | None = None, reply_to_id: str | None = None,
                         topic_tag: str | None = None) -> str:
        params = {"media_type": media_type, "text": text}
        if image_url:
            params["image_url"] = image_url
        if video_url:
            params["video_url"] = video_url
        if reply_to_id:
            params["reply_to_id"] = reply_to_id
        if topic_tag:
            params["topic_tag"] = topic_tag
        return self._req("POST", f"{self.user_id}/threads", **params)["id"]

    def wait_ready(self, container_id: str, timeout: int = 300) -> None:
        start = time.time()
        while time.time() - start < timeout:
            st = self._req("GET", container_id, fields="status,error_message")
            if st.get("status") == "FINISHED":
                return
            if st.get("status") in ("ERROR", "EXPIRED"):
                raise ThreadsError(f"container {st.get('status')}: {st.get('error_message')}")
            time.sleep(5)
        raise ThreadsError("container not ready in time")

    def publish(self, container_id: str) -> str:
        return self._req("POST", f"{self.user_id}/threads_publish", creation_id=container_id)["id"]

    def post(self, text: str, media_type: str = "TEXT", media_url: str | None = None,
             reply_to_id: str | None = None, topic_tag: str | None = None) -> str:
        cid = self.create_container(
            text, media_type,
            image_url=media_url if media_type == "IMAGE" else None,
            video_url=media_url if media_type == "VIDEO" else None,
            reply_to_id=reply_to_id, topic_tag=topic_tag)
        self.wait_ready(cid)
        return self.publish(cid)

    @staticmethod
    def refresh_long_lived(token: str) -> dict:
        """Long-lived tokens last 60 days; refresh at least every ~50 days."""
        r = requests.get("https://graph.threads.net/refresh_access_token",
                         params={"grant_type": "th_refresh_token", "access_token": token}, timeout=30)
        data = r.json()
        if "access_token" not in data:
            raise ThreadsError(str(data))
        return data

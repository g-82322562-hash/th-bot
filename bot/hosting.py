"""Turns a local media file into a public URL that Threads can download."""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path

from .config import ROOT


def public_url(local_path: Path, settings: dict) -> str:
    mode = settings.get("media_hosting", "github_raw")
    rel = local_path.resolve().relative_to(ROOT).as_posix()
    if mode == "github_raw":
        repo = os.environ.get("GITHUB_REPOSITORY")          # owner/name, set by Actions
        branch = os.environ.get("MEDIA_BRANCH") or os.environ.get("GITHUB_REF_NAME") or "main"
        if not repo:
            raise SystemExit("GITHUB_REPOSITORY is not set (run inside GitHub Actions or export it).")
        return f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}"
    if mode == "s3":
        import boto3  # optional dependency

        bucket = os.environ["S3_BUCKET"]
        s3 = boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None)
        ctype = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
        s3.upload_file(str(local_path), bucket, rel, ExtraArgs={"ContentType": ctype})
        base = settings.get("media_base_url") or os.environ.get("MEDIA_BASE_URL")
        if not base:
            raise SystemExit("Set media_base_url in settings.yaml for s3 hosting")
        return f"{base.rstrip('/')}/{rel}"
    raise SystemExit(f"Unknown media_hosting: {mode}")

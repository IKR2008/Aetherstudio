"""Free YouTube Data API v3 Uploader with ffprobe preflight & resumable chunked upload (v8.2)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
ALLOWED_PRIVACY = {"private", "unlisted", "public"}
ALLOWED_FORMATS = {"shorts_9_16", "longform_16_9"}
MAX_DESCRIPTION = 5000
MAX_UPLOAD_BYTES = 256 * 1024**3


def _probe_media(path: Path, video_format: str) -> None:
    if not shutil.which("ffprobe"):
        return
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=format_name,duration:stream=codec_type,width,height",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode:
        raise ValueError("ffprobe could not parse the media file")
    try:
        meta = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("ffprobe returned invalid metadata") from exc
    names = str((meta.get("format") or {}).get("format_name", "")).split(",")
    streams = meta.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float((meta.get("format") or {}).get("duration", 0))
        width, height = int(video.get("width", 0)), int(video.get("height", 0))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Media file is missing valid duration/dimensions") from exc
    if not video or not audio or not ({"mp4", "mov"} & set(names)) or duration <= 0:
        raise ValueError("Upload must be an MP4/MOV with playable video and audio streams")
    ratio = width / max(height, 1)
    if video_format == "shorts_9_16" and (ratio > 1.0 or duration > 180):
        raise ValueError("Shorts preflight expects portrait/square media <= 180 seconds")
    if video_format == "longform_16_9" and not 1.3 <= ratio <= 2.2:
        raise ValueError("Long-form preflight expects landscape media")


def upload_to_youtube(
    video_path: str | Path,
    title: str,
    description: str,
    tags: list[str] | None,
    video_format: str = "shorts_9_16",
    privacy_status: str = "private",
    contains_synthetic_media: bool = False,
    made_for_kids: bool = False,
    category_id: str | None = None,
    notify_subscribers: bool = False,
) -> dict[str, Any]:
    """Uploads an MP4 to YouTube using free OAuth2 refresh token with preflight & bounded retries."""
    path = Path(video_path)
    if video_format not in ALLOWED_FORMATS:
        raise ValueError(f"Unsupported format: {video_format}")
    if privacy_status not in ALLOWED_PRIVACY:
        raise ValueError("privacy_status must be private, unlisted, or public")
    title = str(title or "").strip()
    description = str(description or "").strip()
    if not title or len(title) > 100:
        raise ValueError("YouTube title must be 1–100 characters")
    if len(description) > MAX_DESCRIPTION:
        description = description[:MAX_DESCRIPTION].rstrip()
    if not path.is_file() or path.suffix.lower() != ".mp4" or path.stat().st_size <= 0:
        raise ValueError("A non-empty rendered .mp4 file is required")
    if path.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("Video exceeds YouTube's documented upload size limit")
    if tags is not None and not isinstance(tags, (list, tuple)):
        raise ValueError("tags must be a list of strings")

    _probe_media(path, video_format)

    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        return {
            "uploaded": False,
            "reason": "YouTube OAuth secrets not configured yet (YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN). Video saved as downloadable artifact.",
        }

    # Lazy import keeps render-only workflows usable without Google API packages installed
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    final_title = title
    if video_format == "shorts_9_16" and "#shorts" not in final_title.lower():
        final_title = (final_title[:92].rstrip() + " #Shorts")[:100]

    final_desc = (
        f"{description}\n\n#Shorts"
        if (video_format == "shorts_9_16" and "#shorts" not in description.lower())
        else description
    )[:MAX_DESCRIPTION]

    clean_tags: list[str] = []
    used_tag_chars = 0
    for tag in (tags or []):
        t = str(tag).strip()[:100]
        if not t or t in clean_tags:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if clean_tags else 0)
        if used_tag_chars + cost > 470:
            break
        clean_tags.append(t)
        used_tag_chars += cost
        if len(clean_tags) >= 15:
            break
    required_tag = "Shorts" if video_format == "shorts_9_16" else "YouTube"
    if required_tag not in clean_tags and used_tag_chars + len(required_tag) + 1 <= 485:
        clean_tags.append(required_tag)

    resolved_cat = str(category_id or os.environ.get("YT_CATEGORY_ID", "") or "28").strip()
    if not resolved_cat.isdigit():
        resolved_cat = "28"

    body = {
        "snippet": {
            "title": final_title,
            "description": final_desc,
            "tags": clean_tags,
            "categoryId": resolved_cat,
            "defaultLanguage": "en-US",
            "defaultAudioLanguage": "en-US",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": bool(made_for_kids),
            "containsSyntheticMedia": bool(contains_synthetic_media),
        },
    }

    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
        notifySubscribers=bool(notify_subscribers),
    )

    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=5)

    video_id = str((response or {}).get("id", "")).strip()
    if not video_id:
        raise RuntimeError("YouTube API returned no video ID")
    return {
        "uploaded": True,
        "video_id": video_id,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "privacy": privacy_status,
    }

"""Free YouTube Data API v3 Uploader with US-audience metadata & synthetic content disclosure."""

import os
from pathlib import Path
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def upload_to_youtube(
    video_path: str | Path,
    title: str,
    description: str,
    tags: list[str],
    video_format: str = "shorts_9_16",
    privacy_status: str = "private",
) -> dict:
    """Uploads an MP4 to YouTube using free OAuth2 refresh token credentials."""
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()

    if not (client_id and client_secret and refresh_token):
        return {
            "uploaded": False,
            "reason": "YouTube OAuth secrets not configured yet (YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN). Video saved as downloadable artifact.",
        }

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )

    youtube = build("youtube", "v3", credentials=creds)

    final_title = title[:92]
    if video_format == "shorts_9_16" and "#shorts" not in final_title.lower():
        final_title = f"{final_title} #Shorts"

    final_tags = list(dict.fromkeys([*(tags or []), "Shorts" if video_format == "shorts_9_16" else "YouTube"]))[:15]

    body = {
        "snippet": {
            "title": final_title,
            "description": f"{description}\n\n#Shorts" if video_format == "shorts_9_16" else description,
            "tags": final_tags,
            "categoryId": "28",  # Science & Technology (default; override via YT_CATEGORY_ID)
            "defaultLanguage": "en-US",
            "defaultAudioLanguage": "en-US",
        },
        "status": {
            "privacyStatus": privacy_status,  # "private", "unlisted", or "public"
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,  # Transparent YouTube AI disclosure
        },
    }

    if os.environ.get("YT_CATEGORY_ID"):
        body["snippet"]["categoryId"] = os.environ["YT_CATEGORY_ID"].strip()

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response.get("id", "")
    return {
        "uploaded": True,
        "video_id": video_id,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "privacy": privacy_status,
    }

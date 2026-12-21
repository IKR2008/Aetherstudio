"""100% Free 1080p Smart Multi-API Video Renderer v5.0.

Active per-scene routing (picks the BEST website for each exact shot, NOT just fallbacks!):
- `space_nasa`     -> NASA Image & Video Library (public domain, 140K+ real clips/photos, NO KEY)
- `real_photo`     -> Wikipedia + Wikimedia Commons + Openverse (NO KEY, Ken Burns smooth zoom/pan)
- `stock_video`    -> Strict-match Coverr HD Video + Pixabay HD Video (blocks blurry/ad/off-topic clips)
- `aesthetic_photo`-> Unsplash API (optional free key) + Openverse + Wikimedia Commons
- `ai_art`         -> Cloudflare Workers AI FLUX Schnell (optional free key) -> real photo/video fallback

Plus:
- Automatic 3-4.2s cuts for Shorts (no frozen 20-33s single clips!)
- Edge-TTS US neural voices with WordBoundary sync & 3x retry fallback
- Clean CRF 23 output (~8-11 MB Shorts for fast phone downloads)
"""

import asyncio
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps

US_VOICES = {
    "andrew": "en-US-AndrewMultilingualNeural",
    "christopher": "en-US-ChristopherNeural",
    "ava": "en-US-AvaMultilingualNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "jenny": "en-US-JennyNeural",
}

COVERR_API_BASE = "https://api.coverr.co/videos"
PIXABAY_VIDEO_API = "https://pixabay.com/api/videos/"
UNSPLASH_SEARCH_API = "https://api.unsplash.com/search/photos"
OPENVERSE_API = "https://api.openverse.org/v1/images/"
NASA_SEARCH_API = "https://images-api.nasa.gov/search"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_SUMMARY_API = "https://en.wikipedia.org/api/rest_v1/page/summary"
WIKIPEDIA_SEARCH_API = "https://en.wikipedia.org/w/api.php"

HTTP_HEADERS = {
    "User-Agent": "AetherStudioUS/5.0 (https://github.com/IKR2008/Aetherstudio; educational video renderer)"
}

AD_BLOCK_WORDS = {
    "black friday", "cyber monday", "discount", "promo", "coupon", "sale",
    "25% off", "50% off", "ugc", "bokeh", "defocused", "out of focus",
    "blurred background", "empty office", "billing", "checkout", "crypto",
    "trading app", "bitcoin", "watermark",
}

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over",
    "about", "your", "their", "what", "when", "where", "which", "while",
    "next", "very", "just", "more", "most", "some", "such", "than", "then",
    "will", "would", "could", "should", "have", "has", "had", "been", "were",
    "clip", "video", "photo", "image", "shot", "view", "close", "closeup",
    "modern", "scene", "stock", "footage", "background",
}

SKIP_IMG_WORDS = {
    "logo", "icon", "flag", "map", "coat of arms", "locator", "diagram",
    "chart", "graph", "signature", "seal", "emblem", "symbol", "stamp",
    "wikinews", "placeholder", "stub", ".svg",
}

SPACE_KEYWORDS = {
    "nasa", "space", "rocket", "launch", "planet", "mars", "moon", "lunar",
    "galaxy", "nebula", "star", "asteroid", "comet", "orbit", "satellite",
    "astronaut", "telescope", "james webb", "hubble", "solar", "eclipse",
    "black hole", "iss", "spacex", "earth from space", "hurricane from space",
}

BRAND_NEWS_HINTS = {
    "apple", "iphone", "google", "android", "qualcomm", "snapdragon", "nvidia",
    "microsoft", "meta", "tesla", "amazon", "intel", "amd", "samsung", "sony",
    "blizzard", "storm", "traverse city", "washington", "congress", "president",
    "white house", "sec", "fed", "openai", "gemini", "chip", "processor",
}


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed: {res.stderr.strip()}")


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return max(0.5, float(res.stdout.strip()))


async def synthesize_voice_with_timings(text: str, voice_name: str, out_mp3: Path) -> list[dict]:
    primary_voice = US_VOICES.get(
        voice_name.lower(),
        voice_name if voice_name.startswith("en-") else US_VOICES["andrew"],
    )
    fallback_voices = [primary_voice, US_VOICES["christopher"], US_VOICES["ava"]]
    last_error: Exception | None = None

    for attempt in range(3):
        voice = fallback_voices[min(attempt, len(fallback_voices) - 1)]
        try:
            communicate = edge_tts.Communicate(
                text, voice=voice, rate="+8%", boundary="WordBoundary"
            )
            word_timings = []
            with open(out_mp3, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        word_timings.append(
                            {
                                "word": chunk["text"],
                                "start": start_s,
                                "end": start_s + max(0.08, dur_s),
                            }
                        )
            if out_mp3.exists() and out_mp3.stat().st_size > 1_000:
                return word_timings
        except Exception as exc:
            last_error = exc
            wait_s = (attempt + 1) * 2
            print(f"[renderer] Edge-TTS attempt {attempt + 1}/3 failed on {voice} ({exc}); retrying in {wait_s}s...")
            await asyncio.sleep(wait_s)

    raise RuntimeError(f"Edge-TTS failed after 3 retries: {last_error}")


def estimate_word_timings(text: str, duration: float) -> list[dict]:
    words = [w.strip() for w in re.split(r"\s+", text.strip()) if w.strip()]
    if not words:
        return []
    weights = [max(1, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_w = float(sum(weights))
    cursor = 0.0
    timings = []
    for word, weight in zip(words, weights):
        dur = (weight / total_w) * duration
        timings.append({"word": word, "start": cursor, "end": cursor + max(0.08, dur)})
        cursor += dur
    return timings


def _extract_keywords(text: str, limit: int = 5) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9]+", (text or "").lower())
    out, seen = [], set()
    for t in tokens:
        if len(t) > 2 and t not in STOP_WORDS and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _download_file(url: str, out_path: Path, min_bytes: int = 18_000) -> bool:
    try:
        with requests.get(url, headers=HTTP_HEADERS, stream=True, timeout=30) as dl:
            dl.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)
        return out_path.exists() and out_path.stat().st_size >= min_bytes
    except Exception as exc:
        print(f"[renderer] Download failed ({url[:60]}...): {exc}")
        return False


def _clip_relevance_score(title: str, desc: str, tags_text: str, query_words: list[str]) -> int:
    blob = f"{title} {desc} {tags_text}".lower()
    if any(bad in blob for bad in AD_BLOCK_WORDS):
        return -100
    score = 0
    for w in query_words:
        if re.search(rf"\b{re.escape(w)}\b", title.lower()):
            score += 5
        elif w in title.lower():
            score += 3
        elif re.search(rf"\b{re.escape(w)}\b", tags_text.lower()):
            score += 2
        elif w in desc.lower():
            score += 1
    return score


def _is_good_photo_url(url: str, title: str = "") -> bool:
    low_u = (url or "").lower()
    low_t = (title or "").lower()
    if any(bad in low_u or bad in low_t for bad in SKIP_IMG_WORDS):
        return False
    return True


def _validate_image(path: Path) -> bool:
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        path.unlink(missing_ok=True)
        return False


# -----------------------------
# VIDEO PROVIDERS
# -----------------------------

def fetch_coverr_video(query: str, out_path: Path, used_ids: set[str], cache: dict, label: str) -> dict | None:
    api_key = os.environ.get("COVERR_API_KEY", "").strip()
    if not api_key:
        return None
    keywords = _extract_keywords(query, limit=4)
    if not keywords:
        return None

    for q in dict.fromkeys([query.strip(), " ".join(keywords[:2]), keywords[0]]):
        if not q:
            continue
        key = f"coverr:{q.lower()}"
        if key not in cache:
            hits = []
            try:
                r = requests.get(
                    COVERR_API_BASE,
                    headers={"x-api-key": api_key},
                    params={"query": q, "urls": "true", "page_size": 12, "filter": "-is_ai_generated:true"},
                    timeout=15,
                )
                if r.status_code == 200:
                    hits = [h for h in r.json().get("hits", []) if not h.get("is_premium")]
            except Exception as exc:
                print(f"[renderer] Coverr skipped for '{q}': {exc}")
            cache[key] = hits
            time.sleep(0.15)

        q_words = _extract_keywords(q, limit=4)
        scored = []
        for h in cache[key]:
            vid_id = str(h.get("id") or "")
            if vid_id in used_ids:
                continue
            tags_text = " ".join(str(t) for t in (h.get("tags") or []))
            rel = _clip_relevance_score(str(h.get("title") or ""), str(h.get("description") or ""), tags_text, q_words)
            if rel >= 2:
                scored.append((rel, h))
        scored.sort(key=lambda x: x[0], reverse=True)

        for rel, vid in scored[:3]:
            urls = vid.get("urls") or {}
            dl_url = urls.get("mp4_download") or urls.get("mp4") or urls.get("mp4_preview")
            if dl_url and _download_file(dl_url, out_path, min_bytes=40_000):
                vid_id = str(vid.get("id") or "")
                used_ids.add(vid_id)
                print(f"[renderer] {label}: Coverr VIDEO '{str(vid.get('title', ''))[:40]}' (q='{q}', score={rel})")
                return {
                    "type": "Video Clip",
                    "query": q,
                    "provider": "Coverr",
                    "license": "Coverr License (Free Commercial)",
                    "source_url": f"https://coverr.co/videos/{vid_id}" if vid_id else "https://coverr.co",
                }
    return None


def fetch_pixabay_video(query: str, out_path: Path, used_ids: set[str], cache: dict, label: str) -> dict | None:
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return None
    keywords = _extract_keywords(query, limit=3)
    if not keywords:
        return None

    for q in dict.fromkeys([query.strip(), " ".join(keywords[:2])]):
        if not q:
            continue
        key = f"pxv:{q.lower()}"
        if key not in cache:
            hits = []
            try:
                r = requests.get(
                    PIXABAY_VIDEO_API,
                    params={"key": api_key, "q": q, "per_page": 10, "safesearch": "true"},
                    timeout=15,
                )
                if r.status_code == 200:
                    hits = r.json().get("hits", [])
            except Exception as exc:
                print(f"[renderer] Pixabay skipped for '{q}': {exc}")
            cache[key] = hits
            time.sleep(0.15)

        q_words = _extract_keywords(q, limit=4)
        for vid in cache[key]:
            vid_id = f"px:{vid.get('id')}"
            if vid_id in used_ids:
                continue
            tags_text = str(vid.get("tags") or "")
            rel = _clip_relevance_score(tags_text, "", tags_text, q_words)
            if rel < 2:
                continue
            vids = vid.get("videos") or {}
            chosen = vids.get("medium") or vids.get("large") or vids.get("small")
            if chosen and chosen.get("url") and _download_file(chosen["url"], out_path, min_bytes=40_000):
                used_ids.add(vid_id)
                print(f"[renderer] {label}: Pixabay VIDEO '{tags_text[:40]}' (q='{q}', score={rel})")
                return {
                    "type": "Video Clip",
                    "query": q,
                    "provider": "Pixabay",
                    "license": "Pixabay License (Free Commercial)",
                    "source_url": vid.get("pageURL", "https://pixabay.com"),
                }
    return None


def fetch_nasa_media(query: str, out_img: Path, out_vid: Path, used_urls: set[str], cache: dict, label: str) -> tuple[dict | None, str]:
    """NASA Image & Video Library (NO API KEY NEEDED — 140,000+ public-domain space/Earth assets)."""
    key = f"nasa:{query.lower().strip()}"
    if key not in cache:
        items = []
        try:
            r = requests.get(
                NASA_SEARCH_API,
                params={"q": query, "media_type": "video,image", "page_size": 10},
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                items = (r.json().get("collection") or {}).get("items") or []
        except Exception as exc:
            print(f"[renderer] NASA API skipped for '{query}': {exc}")
        cache[key] = items

    for item in cache[key]:
        data = (item.get("data") or [{}])[0]
        nasa_id = data.get("nasa_id", "")
        media_type = data.get("media_type", "")
        title = data.get("title", "")
        if not nasa_id or nasa_id in used_urls:
            continue

        if media_type == "image":
            links = item.get("links") or []
            img_url = next((lk.get("href") for lk in links if lk.get("rel") == "preview" and lk.get("href")), None)
            if img_url and _download_file(img_url, out_img, min_bytes=15_000) and _validate_image(out_img):
                used_urls.add(nasa_id)
                print(f"[renderer] {label}: NASA PHOTO '{title[:40]}'")
                return (
                    {
                        "type": "Photo (Ken Burns)",
                        "query": query,
                        "provider": "NASA",
                        "license": "Public Domain (NASA Media Guidelines)",
                        "source_url": f"https://images.nasa.gov/details/{nasa_id}",
                    },
                    "photo",
                )
        elif media_type == "video":
            href = item.get("href", "")
            if not href:
                continue
            try:
                manifest = requests.get(href, headers=HTTP_HEADERS, timeout=12).json()
                mp4s = [u for u in manifest if isinstance(u, str) and u.lower().endswith(".mp4") and "mobile" in u.lower()]
                if not mp4s:
                    mp4s = [u for u in manifest if isinstance(u, str) and u.lower().endswith(".mp4") and "medium" in u.lower()]
                if mp4s and _download_file(mp4s[0], out_vid, min_bytes=40_000):
                    used_urls.add(nasa_id)
                    print(f"[renderer] {label}: NASA VIDEO '{title[:40]}'")
                    return (
                        {
                            "type": "Video Clip",
                            "query": query,
                            "provider": "NASA",
                            "license": "Public Domain (NASA Media Guidelines)",
                            "source_url": f"https://images.nasa.gov/details/{nasa_id}",
                        },
                        "video",
                    )
            except Exception:
                continue
    return None, ""


# -----------------------------
# PHOTO & AI IMAGE PROVIDERS
# -----------------------------

def fetch_unsplash_photo(query: str, out_img: Path, used_urls: set[str], cache: dict, label: str) -> dict | None:
    key_token = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not key_token:
        return None
    cache_key = f"unsplash:{query.lower().strip()}"
    if cache_key not in cache:
        results = []
        try:
            r = requests.get(
                UNSPLASH_SEARCH_API,
                headers={"Authorization": f"Client-ID {key_token}"},
                params={"query": query, "per_page": 10},
                timeout=15,
            )
            if r.status_code == 200:
                results = r.json().get("results", [])
        except Exception as exc:
            print(f"[renderer] Unsplash skipped for '{query}': {exc}")
        cache[cache_key] = results
        time.sleep(0.15)

    for item in cache[cache_key]:
        img_id = item.get("id", "")
        if not img_id or f"us:{img_id}" in used_urls:
            continue
        url = ((item.get("urls") or {}).get("regular")) or ((item.get("urls") or {}).get("full"))
        if url and _download_file(url, out_img, min_bytes=15_000) and _validate_image(out_img):
            used_urls.add(f"us:{img_id}")
            # Notify Unsplash download endpoint per API guidelines
            dl_loc = (item.get("links") or {}).get("download_location")
            if dl_loc:
                try:
                    requests.get(dl_loc, headers={"Authorization": f"Client-ID {key_token}"}, timeout=5)
                except Exception:
                    pass
            author = (item.get("user") or {}).get("name", "Unsplash Contributor")
            print(f"[renderer] {label}: Unsplash PHOTO by {author} (q='{query}')")
            return {
                "type": "Photo (Ken Burns)",
                "query": query,
                "provider": f"Unsplash ({author})",
                "license": "Unsplash License (Free Commercial)",
                "source_url": (item.get("links") or {}).get("html", "https://unsplash.com"),
            }
    return None


def fetch_openverse_photo(query: str, out_img: Path, used_urls: set[str], cache: dict, label: str) -> dict | None:
    """Openverse API (NO API KEY NEEDED — searches Flickr CC, museums, Wikimedia openly licensed photos)."""
    cache_key = f"ov:{query.lower().strip()}"
    if cache_key not in cache:
        results = []
        try:
            r = requests.get(
                OPENVERSE_API,
                params={"q": query, "page_size": 10, "license_type": "commercial"},
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                results = r.json().get("results", [])
        except Exception as exc:
            print(f"[renderer] Openverse skipped for '{query}': {exc}")
        cache[cache_key] = results
        time.sleep(0.15)

    for item in cache[cache_key]:
        url = item.get("url", "")
        title = item.get("title", "")
        if not url or url in used_urls or not _is_good_photo_url(url, title):
            continue
        if (item.get("width") or 0) < 500 or (item.get("height") or 0) < 350:
            continue
        if _download_file(url, out_img, min_bytes=15_000) and _validate_image(out_img):
            used_urls.add(url)
            print(f"[renderer] {label}: Openverse PHOTO '{title[:40]}' (q='{query}')")
            return {
                "type": "Photo (Ken Burns)",
                "query": query,
                "provider": f"Openverse ({item.get('source', 'CC')})",
                "license": f"Creative Commons ({item.get('license', 'cc')})",
                "source_url": item.get("foreign_landing_url", "https://openverse.org"),
            }
    return None


def fetch_wikimedia_or_wikipedia_photo(query: str, out_img: Path, used_urls: set[str], cache: dict, label: str) -> dict | None:
    """Wikipedia lead images + Wikimedia Commons (NO API KEY NEEDED)."""
    wp_key = f"wp:{query.lower().strip()}"
    if wp_key not in cache:
        hits_out = []
        try:
            r = requests.get(
                WIKIPEDIA_SEARCH_API,
                params={"action": "query", "format": "json", "list": "search", "srsearch": query, "srlimit": "4"},
                headers=HTTP_HEADERS,
                timeout=12,
            )
            if r.status_code == 200:
                for h in (r.json().get("query") or {}).get("search") or []:
                    t = h.get("title", "")
                    if not t:
                        continue
                    sr = requests.get(f"{WIKIPEDIA_SUMMARY_API}/{quote(t.replace(' ', '_'))}", headers=HTTP_HEADERS, timeout=10)
                    if sr.status_code != 200:
                        continue
                    data = sr.json()
                    orig = data.get("originalimage") or {}
                    thumb = data.get("thumbnail") or {}
                    img_url = orig.get("source") or thumb.get("source")
                    if img_url and (orig.get("width") or thumb.get("width") or 0) >= 450 and _is_good_photo_url(img_url, t):
                        hits_out.append({
                            "url": img_url,
                            "title": t,
                            "provider": "Wikipedia",
                            "page_url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page", "https://en.wikipedia.org"),
                        })
        except Exception as exc:
            print(f"[renderer] Wikipedia lookup skipped for '{query}': {exc}")
        cache[wp_key] = hits_out

    wm_key = f"wm:{query.lower().strip()}"
    if wm_key not in cache:
        wm_out = []
        try:
            r = requests.get(
                WIKIMEDIA_API,
                params={
                    "action": "query", "format": "json", "generator": "search",
                    "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": "6", "gsrlimit": "8",
                    "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": "1280",
                },
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                for page in ((r.json().get("query") or {}).get("pages") or {}).values():
                    title = page.get("title", "")
                    infos = page.get("imageinfo") or []
                    if not infos:
                        continue
                    info = infos[0]
                    if info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
                        continue
                    if (info.get("width") or 0) < 600 or (info.get("height") or 0) < 400:
                        continue
                    dl_url = info.get("thumburl") or info.get("url")
                    if dl_url and _is_good_photo_url(dl_url, title):
                        wm_out.append({
                            "url": dl_url,
                            "title": title,
                            "provider": "Wikimedia Commons",
                            "page_url": info.get("descriptionurl", "https://commons.wikimedia.org"),
                        })
        except Exception as exc:
            print(f"[renderer] Wikimedia skipped for '{query}': {exc}")
        cache[wm_key] = wm_out

    for item in cache[wp_key] + cache[wm_key]:
        url = item["url"]
        if url in used_urls:
            continue
        if _download_file(url, out_img, min_bytes=15_000) and _validate_image(out_img):
            used_urls.add(url)
            print(f"[renderer] {label}: {item['provider']} PHOTO '{item['title'][:40]}' (q='{query}')")
            return {
                "type": "Photo (Ken Burns)",
                "query": query,
                "provider": item["provider"],
                "license": "Free / Creative Commons (Wikimedia)",
                "source_url": item["page_url"],
            }
    return None


def fetch_cloudflare_ai_image(prompt: str, out_img: Path, label: str) -> dict | None:
    """Optional Cloudflare Workers AI FLUX Schnell (10,000 free Neurons/day, NO credit card)."""
    account_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not account_id or not token:
        return None
    try:
        r = requests.post(
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"prompt": f"{prompt}, bright crisp editorial photography, high detail, no text, no watermark", "num_steps": 4},
            timeout=40,
        )
        if r.status_code != 200:
            return None
        b64 = (r.json().get("result") or {}).get("image")
        if not b64:
            return None
        import base64
        out_img.write_bytes(base64.b64decode(b64))
        if _validate_image(out_img):
            print(f"[renderer] {label}: Cloudflare FLUX AI IMAGE '{prompt[:40]}'")
            return {
                "type": "AI Image (Ken Burns)",
                "query": prompt,
                "provider": "Cloudflare Workers AI (FLUX Schnell)",
                "license": "Generated Original Image",
                "source_url": "cloudflare-workers-ai",
            }
    except Exception as exc:
        print(f"[renderer] Cloudflare AI image skipped: {exc}")
    return None


# -----------------------------
# VIDEO ASSEMBLY HELPERS
# -----------------------------

def make_ken_burns_clip(img_path: Path, out_path: Path, width: int, height: int, duration: float, cut_index: int) -> None:
    with Image.open(img_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")
        bg = ImageOps.fit(im, (width, height), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=34))
        bg = Image.eval(bg, lambda px: int(px * 0.45))

        fg_max_w = int(width * 0.96)
        fg_max_h = int(height * 0.72)
        ratio = min(fg_max_w / im.width, fg_max_h / im.height)
        new_w, new_h = max(1, int(im.width * ratio)), max(1, int(im.height * ratio))
        fg = im.resize((new_w, new_h), Image.Resampling.LANCZOS)

        canvas = bg.copy()
        canvas.paste(fg, ((width - new_w) // 2, max(40, (height - new_h) // 2 - int(height * 0.04))))
        canvas = canvas.resize((int(width * 1.12), int(height * 1.12)), Image.Resampling.LANCZOS)
        prepared_png = out_path.with_suffix(".png")
        canvas.save(prepared_png, optimize=False)

    frames = max(15, int(round(duration * 30)))
    z_expr = "min(zoom+0.0018,1.12)" if cut_index % 2 == 0 else "if(eq(on,1),1.12,max(1.0,zoom-0.0018))"
    vf = f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps=30,format=yuv420p"
    run_ffmpeg([
        "-loop", "1", "-i", str(prepared_png), "-t", f"{duration:.3f}", "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out_path),
    ])


def normalize_video_clip(raw_clip: Path, out_path: Path, width: int, height: int, duration: float) -> None:
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps=30,"
        f"eq=brightness=0.02:contrast=1.08:saturation=1.12,format=yuv420p"
    )
    run_ffmpeg([
        "-stream_loop", "-1", "-i", str(raw_clip), "-t", f"{duration:.3f}", "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out_path),
    ])


def make_clean_dark_motion_fallback(out_path: Path, width: int, height: int, duration: float, index: int) -> dict:
    palettes = [((15, 23, 42), (30, 58, 138)), ((17, 24, 39), (15, 118, 110)), ((24, 24, 27), (76, 29, 149))]
    c1, c2 = palettes[index % len(palettes)]
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        draw.line([(0, y), (width, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    png_path = out_path.with_suffix(".png")
    img.save(png_path)
    run_ffmpeg([
        "-loop", "1", "-i", str(png_path), "-t", f"{duration:.3f}",
        "-vf", f"scale={width}:{height},fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out_path),
    ])
    return {
        "type": "Visual Background", "query": "dark-motion-fallback",
        "provider": "AetherStudio", "license": "Original Procedural Visual", "source_url": "local",
    }


def _detect_best_visual_type(scene: dict, topic: str) -> str:
    hint = str(scene.get("visual_type") or "").lower().strip()
    if hint in ("space_nasa", "real_photo", "stock_video", "aesthetic_photo", "ai_art"):
        return hint
    blob = f"{topic} {scene.get('narration', '')} {scene.get('visual_query', '')}".lower()
    if any(k in blob for k in SPACE_KEYWORDS):
        return "space_nasa"
    if any(k in blob for k in BRAND_NEWS_HINTS):
        return "real_photo"
    return "stock_video"


def _build_scene_queries(visual_query: str, narration: str, topic: str) -> list[str]:
    queries = []
    if visual_query.strip():
        queries.append(visual_query.strip())
    narr_kw = _extract_keywords(narration, limit=4)
    if narr_kw:
        queries.append(" ".join(narr_kw[:3]))
        queries.append(" ".join(narr_kw[:2]))
    if topic.strip():
        queries.append(topic.strip())
        topic_kw = _extract_keywords(topic, limit=3)
        if topic_kw:
            queries.append(" ".join(topic_kw[:2]))
    return list(dict.fromkeys(q for q in queries if q))


def _resolve_smart_cut(
    vtype: str,
    queries: list[str],
    raw_img: Path,
    raw_vid: Path,
    used_vid_ids: set[str],
    used_img_urls: set[str],
    cache: dict,
    label: str,
) -> tuple[dict | None, str]:
    """True active router: runs providers in BEST-FIT order for this scene's visual_type."""
    q0 = queries[0] if queries else "news"

    # Build ordered provider callables for THIS exact shot
    if vtype == "space_nasa":
        order = ["nasa", "wikimedia", "coverr", "pixabay", "openverse", "unsplash"]
    elif vtype == "real_photo":
        order = ["wikimedia", "openverse", "unsplash", "coverr", "pixabay", "cf_ai"]
    elif vtype == "aesthetic_photo":
        order = ["unsplash", "coverr", "openverse", "pixabay", "wikimedia", "cf_ai"]
    elif vtype == "ai_art":
        order = ["cf_ai", "unsplash", "openverse", "wikimedia", "coverr", "pixabay"]
    else:  # stock_video
        order = ["coverr", "pixabay", "unsplash", "wikimedia", "openverse", "cf_ai"]

    for q in queries:
        for provider in order:
            if provider == "nasa":
                meta, kind = fetch_nasa_media(q, raw_img, raw_vid, used_img_urls, cache, label)
                if meta:
                    return meta, kind
            elif provider == "coverr":
                meta = fetch_coverr_video(q, raw_vid, used_vid_ids, cache, label)
                if meta:
                    return meta, "video"
            elif provider == "pixabay":
                meta = fetch_pixabay_video(q, raw_vid, used_vid_ids, cache, label)
                if meta:
                    return meta, "video"
            elif provider == "unsplash":
                meta = fetch_unsplash_photo(q, raw_img, used_img_urls, cache, label)
                if meta:
                    return meta, "photo"
            elif provider == "openverse":
                meta = fetch_openverse_photo(q, raw_img, used_img_urls, cache, label)
                if meta:
                    return meta, "photo"
            elif provider == "wikimedia":
                meta = fetch_wikimedia_or_wikipedia_photo(q, raw_img, used_img_urls, cache, label)
                if meta:
                    return meta, "photo"
            elif provider == "cf_ai" and q == q0:
                meta = fetch_cloudflare_ai_image(q, raw_img, label)
                if meta:
                    return meta, "photo"
    return None, ""


def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_viral_ass_subtitles(all_timings: list[dict], out_ass: Path, vertical: bool) -> None:
    play_res_x, play_res_y = (1080, 1920) if vertical else (1920, 1080)
    font_size = 66 if vertical else 56
    margin_v = 440 if vertical else 115

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6,3,2,90,90,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for i in range(0, len(all_timings), 2):
        chunk = all_timings[i : i + 2]
        if not chunk:
            continue
        start = format_ass_time(chunk[0]["start"])
        end = format_ass_time(chunk[-1]["end"])
        words = [w["word"].upper() for w in chunk]
        if len(words) >= 2:
            words[-1] = "{\\c&H0038D9FF&}" + words[-1] + "{\\c&H00FFFFFF&}"
        lines.append(f"Dialogue: 0,{start},{end},Viral,,0,0,0,,{' '.join(words).replace(chr(10), ' ')}")
    out_ass.write_text("\n".join(lines), encoding="utf-8")


def _split_scene_durations(total_dur: float, max_cut: float = 4.2) -> list[float]:
    if total_dur <= max_cut:
        return [total_dur]
    n_cuts = max(2, int((total_dur + max_cut - 0.01) // max_cut))
    return [total_dur / n_cuts] * n_cuts


def render_video(
    script_data: dict,
    video_format: str = "shorts_9_16",
    voice: str = "andrew",
    output_mp4: str | Path = "output/final_video.mp4",
) -> tuple[Path, list[dict]]:
    vertical = video_format == "shorts_9_16"
    width, height = (1080, 1920) if vertical else (1920, 1080)
    out_path = Path(output_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    topic = str(script_data.get("topic") or script_data.get("title") or "").strip()
    scenes = script_data.get("scenes", [])
    license_manifest = [{
        "type": "Voiceover", "query": voice, "provider": "Microsoft Edge-TTS",
        "license": "Edge-TTS Neural Voice (Original)", "source_url": "edge-tts",
    }]

    used_vid_ids: set[str] = set()
    used_img_urls: set[str] = set()
    cache: dict = {}
    global_cut_idx = 0

    with tempfile.TemporaryDirectory(prefix="aether_render_") as tmp:
        tmp_dir = Path(tmp)
        visual_clips, audio_parts, all_timings = [], [], []
        timeline_offset = 0.0

        for idx, scene in enumerate(scenes):
            narration = (scene.get("narration") or "").strip()
            if not narration:
                continue

            audio_path = tmp_dir / f"voice_{idx:03d}.mp3"
            timings = asyncio.run(synthesize_voice_with_timings(narration, voice, audio_path))
            dur = probe_duration(audio_path)

            if not timings:
                timings = estimate_word_timings(narration, dur)
            for t in timings:
                all_timings.append({
                    "word": t["word"],
                    "start": timeline_offset + t["start"],
                    "end": timeline_offset + t["end"],
                })

            vtype = _detect_best_visual_type(scene, topic)
            queries = _build_scene_queries(scene.get("visual_query") or "", narration, topic)
            cut_durs = _split_scene_durations(dur, max_cut=4.2 if vertical else 6.0)

            for sub_idx, sub_dur in enumerate(cut_durs):
                label = f"Scene {idx + 1}.{sub_idx + 1} [{vtype}]"
                norm_clip = tmp_dir / f"cut_{global_cut_idx:03d}.mp4"
                raw_vid = tmp_dir / f"raw_{global_cut_idx:03d}.mp4"
                raw_img = tmp_dir / f"img_{global_cut_idx:03d}.jpg"

                rotated = queries[sub_idx % len(queries) :] + queries[: sub_idx % len(queries)] if queries else ["news"]
                meta, kind = _resolve_smart_cut(vtype, rotated, raw_img, raw_vid, used_vid_ids, used_img_urls, cache, label)

                if meta and kind == "video" and raw_vid.exists():
                    normalize_video_clip(raw_vid, norm_clip, width, height, sub_dur)
                elif meta and kind == "photo" and raw_img.exists():
                    make_ken_burns_clip(raw_img, norm_clip, width, height, sub_dur, global_cut_idx)
                else:
                    meta = make_clean_dark_motion_fallback(norm_clip, width, height, sub_dur, global_cut_idx)

                license_manifest.append(meta)
                visual_clips.append(norm_clip)
                global_cut_idx += 1

            audio_parts.append(audio_path)
            timeline_offset += dur

        v_list = tmp_dir / "v_list.txt"
        v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in visual_clips), encoding="utf-8")
        concat_video = tmp_dir / "concat_video.mp4"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(concat_video)])

        a_list = tmp_dir / "a_list.txt"
        a_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in audio_parts), encoding="utf-8")
        concat_audio = tmp_dir / "concat_audio.mp3"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "libmp3lame", "-b:a", "192k", str(concat_audio)])

        ass_path = tmp_dir / "captions.ass"
        build_viral_ass_subtitles(all_timings, ass_path, vertical)
        ass_escaped = ass_path.as_posix().replace(":", "\\:")

        run_ffmpeg([
            "-i", str(concat_video), "-i", str(concat_audio),
            "-vf", f"ass='{ass_escaped}'",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(out_path),
        ])

    return out_path, license_manifest

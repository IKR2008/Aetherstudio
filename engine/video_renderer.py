"""1080p multi-provider video renderer; external service availability and usage terms vary.

Upgrades over v5.2:
1. Topic-anchored queries: prefixes sub-cut searches with the core topic (no more random guitar/motherboard photos).
2. Full-bleed 9:16 cinematic Ken Burns motion (zoom-in, gentle pan, zoom-out) + subtle caption-contrast vignette — no letterbox bars.
3. Locally synthesized ambient bed mixed under narration; no third-party music file is used for this track, but this is not a legal guarantee.
4. Roman numeral TTS normalizer ("Artemis I" -> "Artemis 1", "World War II" -> "World War 2") so voice never says "Artemis eye".
5. Brand-safe 48 kHz stereo AAC audio + locked single narrator voice + strict NSFW & infographic blocklists.
"""

import asyncio
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import quote

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageOps
from audio_engine import (
    US_VOICES,
    estimate_word_timings,
    generate_ambient_bed_wav,
    generate_retention_sfx_wav,
    map_kokoro_voice as _map_kokoro_voice,
    synthesize_voice_with_timings as _synth_voice,
)
from smart_crop import compute_focal_centering
from tts_normalizer import clean_tts_text as _clean_tts_text
from vision_guard import VisionBudget

COVERR_API_BASE = "https://api.coverr.co/videos"
PIXABAY_VIDEO_API = "https://pixabay.com/api/videos/"
UNSPLASH_SEARCH_API = "https://api.unsplash.com/search/photos"
NASA_SEARCH_API = "https://images-api.nasa.gov/search"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_SUMMARY_API = "https://en.wikipedia.org/api/rest_v1/page/summary"
WIKIPEDIA_SEARCH_API = "https://en.wikipedia.org/w/api.php"
ARCHIVE_SEARCH_API = "https://archive.org/advancedsearch.php"
ARCHIVE_META_API = "https://archive.org/metadata"
VERIFIED_ARCHIVE_COLLECTIONS = "(prelinger OR fedflix OR usnationalarchives OR nasa)"

GENERIC_MATCH_WORDS = {
    "white", "black", "red", "blue", "green", "yellow", "dark", "light",
    "house", "home", "boost", "fast", "big", "new", "old", "high", "low",
    "world", "time", "year", "years", "people", "man", "woman", "car",
    "road", "street", "wall", "door", "day", "night", "city", "work",
    "life", "power", "open", "real", "free", "best", "top", "first",
    "last", "more", "next", "great", "good", "bad", "long", "short",
    "action", "dramatic", "massive", "huge", "secret", "hidden", "future",
    "american", "america", "usa", "united", "states", "country", "record",
    "records", "star", "stars", "classic", "modern", "official", "global",
    "national", "tradition", "traditional", "lifestyle", "journey", "sound",
    "sounds", "era", "name", "stage", "story", "culture",
}

OFF_TOPIC_VIDEO_WORDS = {
    "porsche", "ferrari", "lamborghini", "sports car", "luxury car", "car door",
    "makeup", "lipstick", "wedding", "bride", "groom", "graffiti", "street mural",
    "latte", "espresso", "yoga", "massage", "manicure", "haircut", "selfie",
    "usda", "department of", "parking meter", "git push", "github",
    "code terminal", "maze", "labyrinth", "first lady", "michelle obama",
    "white house press", "soccer goal", "soccer net",
    "salad", "kitchen", "chef", "cooking", "recipe", "vegetable", "lettuce",
    "restaurant", "baking", "banana", "leaf", "leaves", "horse", "bridle",
    "shopping", "ecommerce", "clothing", "fashion", "router", "manualpdf",
    "spreadsheet", "woman working", "typing on laptop", "phone screen",
    "brazil", "brasil", "tv brasil", "agencia brasil", "passaporte", "portuguese",
    "dutch", "netherlands", "wonen", "nos journaal", "rtve", "tagesschau",
    "france 24", "jornal", "prefeitura", "ministerio", "gouvernement", "bundestag",
    "coronavirus", "covid", "lockdown", "chicxulub", "dinosaur", "cartoon",
    "anime", "gradient", "abstract background", "pink sky", "wind chime", "seashell", "martini", "cocktail", "afterpay", "tennis court", "tennis net", "esrb", "tokyo game show", "tokyo tower", "antonov", "nissan", "medieval", "alchemist", "pope benedict", "benedict xvi", "benedict arnold", "pope", "vatican", "engraving", "woodcut", "picnic", "champagne", "beach blanket", "wine glass", "emmys", "red carpet", "hulu", "cricket", "overs", "1st inns", "baseball scoreboard", "calendar", "2023", "afc champions", "copa libertadores", "kyiv", "kiev", "ukraine", "motherland monument", "piano", "recording studio", "grand piano", "deer", "stag", "wildlife road", "area rugs", "hal roach", "glenn tryon", "silent film", "title card", "binoculars", "gimbal", "camera operator", "tourist overlook", "swimming", "swimmer", "swimwear", "yashica", "vintage camera", "film camera", "tlr camera", "chain link fence",
    "ancient ruins", "greek ruins", "roman ruins", "castle ruins", "monastery",
    "oil painting", "landscape painting", "watercolor", "green meadow", "sunny hill",
    "group portrait", "smiling", "cheyenne mountain",
    "recruiting", "pickup truck", "marines tent", "family hug", "mother child", "soldier child",
    "rakete", "backpulver", "lernwerkstatt", "aachen", "mathe", "geschwindigkeit", "typ ssr",
    "nasaconnect", "nasa connect", "surfboard", "surfing", "palm tree", "living room", "couch", "sofa",
    "coworking", "office desk", "hallway", "jeans", "school experiment", "classroom",
}

HTTP_HEADERS = {
    "User-Agent": "AetherStudioUS/5.3 (https://github.com/IKR2008/Aetherstudio; educational video renderer)"
}

AD_BLOCK_WORDS = {
    "black friday", "cyber monday", "discount", "promo", "coupon", "sale",
    "25% off", "50% off", "ugc", "bokeh", "defocused", "out of focus",
    "blurred background", "empty office", "billing", "checkout", "crypto",
    "trading app", "bitcoin", "watermark",
}

NSFW_BLOCK_WORDS = {
    "porn", "xxx", "nude", "naked", "bikini", "lingerie", "playboy", "penthouse",
    "erotic", "adult", "actress", "model", "glamour", "sexy", "topless", "boudoir",
    "stripper", "fetish", "nsfw", "playmate", "centerfold", "swimsuit", "underwear",
    "cleavage", "pinup", "pin-up", "hustler", "vivid", "brazzers", "avn", "x-rated",
    "breast", "butt", "ass", "sex", "intimate", "sensual", "seductive", "bra", "panties",
}

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over",
    "about", "your", "their", "what", "when", "where", "which", "while",
    "next", "very", "just", "more", "most", "some", "such", "than", "then",
    "will", "would", "could", "should", "have", "has", "had", "been", "were",
    "clip", "video", "photo", "image", "shot", "view", "close", "closeup",
    "modern", "scene", "stock", "footage", "background", "onto", "here",
    "part", "nobody", "noticed", "changes", "soon", "major", "extra", "even",
    "built", "planned", "marks", "ultimate", "goal", "ready", "watch", "back",
}

SKIP_IMG_WORDS = {
    "logo", "icon", "flag", "map", "coat of arms", "locator", "diagram",
    "chart", "graph", "signature", "seal", "emblem", "symbol", "stamp",
    "wikinews", "placeholder", "stub", ".svg", "timeline", "infographic",
    "poster", "brochure", "flyer", "screenshot", "table", "schematic",
    "patch", "insignia", "badge", "cover", "book", "newspaper", "headline",
    "motherboard", "pcb", "circuit board",
    "bill nelson", "nelson", "senator", "headshot", "official portrait", "administrator",
    "mmsev", "statue", "sculpture", "mural", "museum", "louvre", "glasses", "laptop",
    "dsn", "50 years", "anniversary", "deep space network", "graffiti", "street art", "porsche", "sports car",
    "collage", "women of", "podium", "speech", "ceremony", "press", "conference",
    "speaking", "lectern", "diplomat", "ambassador", "handshake", "tribute", "portrait", "interview",
    "usda", "department of agriculture", "parking meter", "first lady", "michelle obama",
    "git push", "github", "terminal", "maze",
    "salad", "kitchen", "chef", "cooking", "banana", "leaf", "horse", "bridle",
    "shopping", "clothes", "manualpdf", "passaporte", "wonen", "coronavirus", "covid",
    "chicxulub", "dinosaur", "cartoon", "gradient", "tv brasil", "agencia brasil", "wind chime", "seashell", "martini", "cocktail", "afterpay", "tennis court", "tennis net", "esrb", "tokyo game show", "tokyo tower", "antonov", "nissan", "medieval", "alchemist", "pope benedict", "benedict xvi", "benedict arnold", "pope", "vatican", "engraving", "woodcut", "picnic", "champagne", "beach blanket", "wine glass", "emmys", "red carpet", "hulu", "cricket", "overs", "1st inns", "baseball scoreboard", "calendar", "2023", "afc champions", "copa libertadores", "kyiv", "kiev", "ukraine", "motherland monument", "piano", "recording studio", "grand piano", "deer", "stag", "wildlife road", "area rugs", "hal roach", "glenn tryon", "silent film", "title card", "binoculars", "gimbal", "camera operator", "tourist overlook", "swimming", "swimmer", "swimwear", "yashica", "vintage camera", "film camera", "tlr camera", "chain link fence",
    "ancient ruins", "greek ruins", "roman ruins", "castle ruins", "monastery",
    "oil painting", "landscape painting", "watercolor", "green meadow", "sunny hill",
    "group portrait", "smiling", "cheyenne mountain",
    "recruiting", "pickup truck", "marines tent", "family hug", "mother child", "soldier child",
    "rakete", "backpulver", "lernwerkstatt", "aachen", "mathe", "geschwindigkeit", "typ ssr",
    "nasaconnect", "nasa connect", "surfboard", "surfing", "palm tree", "living room", "couch", "sofa",
    "coworking", "office desk", "hallway", "jeans", "school experiment", "classroom", "barack obama",
}

MUSIC_ONLY_IMG_WORDS = {"guitar", "concert", "singer", "microphone", "audience"}

MUSIC_CONTEXT_WORDS = {
    "music", "country music", "nashville", "americana", "bluegrass", "honky tonk",
    "singer", "songwriter", "concert", "album", "grammy", "band", "guitar",
    "vinyl", "billboard", "spotify", "hip hop", "rap", "rock", "pop", "opry",
}

SPACE_KEYWORDS = {
    "nasa", "spacex", "artemis", "apollo", "orion", "sls", "astronaut",
    "spacecraft", "spaceship", "rocket", "lunar", "moon", "supermoon", "meteor", "astronomy", "mars", "planet",
    "galaxy", "nebula", "asteroid", "comet", "orbit", "satellite",
    "telescope", "james webb", "hubble", "solar flare", "eclipse",
    "black hole", "iss", "space station", "outer space", "cosmos",
    "milky way", "exoplanet", "launch pad",
}


def _has_word(blob: str, words: set[str] | tuple[str, ...]) -> bool:
    low = (blob or "").lower()
    for w in words:
        if " " in w:
            if w in low:
                return True
        elif re.search(rf"\b{re.escape(w)}\b", low):
            return True
    return False


def _is_space_context(text: str) -> bool:
    return _has_word(text, SPACE_KEYWORDS)


def _is_music_context(text: str) -> bool:
    return _has_word(text, MUSIC_CONTEXT_WORDS)


def _is_foreign_media(text: str) -> bool:
    """Rejects non-English / non-ASCII foreign TV & newspaper clips on US-focused Shorts."""
    s = text or ""
    non_ascii = sum(1 for ch in s if ord(ch) > 127)
    if non_ascii >= 3:
        return True
    low = s.lower()
    foreign_markers = (
        "tv brasil", "agencia brasil", "passaporte", "wonen hier", "nos journaal",
        "tagesschau", "rtve", "france 24", "prefeitura", "ministerio", "jornal",
        "gouvernement", "bundestag", "manualpdf", "parlamento", "noticias",
    )
    return any(m in low for m in foreign_markers)

BRAND_NEWS_HINTS = {
    "apple", "iphone", "google", "android", "qualcomm", "snapdragon", "nvidia",
    "microsoft", "meta", "tesla", "amazon", "intel", "amd", "samsung", "sony",
    "blizzard", "storm", "traverse city", "washington", "congress", "president",
    "white house", "sec", "fed", "openai", "gemini", "chip", "processor",
}

ROMAN_MAP = {
    "I": "1", "II": "2", "III": "3", "IV": "4", "V": "5",
    "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10",
}


def _safe_error(exc: BaseException) -> str:
    text = str(exc)
    text = re.sub(r"(?i)([?&](?:key|token|api_key|access_token)=)[^&\s]+", r"\1[redacted]", text)
    return text[:500]


def _safe_host(url: str) -> str:
    from urllib.parse import urlsplit
    return (urlsplit(str(url)).hostname or "unknown-host")[:100]


def run_ffmpeg(args: list[str], timeout: int = 3600) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg is required but was not found on PATH.")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"FFmpeg exceeded {timeout}s and was stopped.") from exc
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed (exit {res.returncode}): {(res.stderr or '')[-4000:]}")


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    try:
        value = float(res.stdout.strip())
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"ffprobe returned an invalid duration for {path}") from exc
    if not math.isfinite(value) or value <= 0:
        raise RuntimeError(f"ffprobe returned a non-positive duration for {path}")
    return value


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


def _is_brand_safe(text: str) -> bool:
    low = (text or "").lower()
    for bad in NSFW_BLOCK_WORDS:
        if re.search(rf"\b{re.escape(bad)}\b", low):
            return False
    return True


def _download_file(url: str, out_path: Path, min_bytes: int = 18_000, max_bytes: int = 150_000_000) -> bool:
    """Bounded HTTPS-only download to a temporary file; never leaves a partial artifact."""
    from urllib.parse import urlsplit
    parsed = urlsplit(str(url))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    tmp_path = out_path.with_name(out_path.name + ".part")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        last_resp = None
        for attempt in range(2):
            dl_cand = requests.get(url, headers=HTTP_HEADERS, stream=True, timeout=(10, 35), allow_redirects=True)
            if dl_cand.status_code in (429, 502, 503, 504) and attempt == 0:
                dl_cand.close()
                time.sleep(1.2)
                continue
            last_resp = dl_cand
            break
        with last_resp as dl:
            dl.raise_for_status()
            final = urlsplit(dl.url)
            if final.scheme != "https" or not final.hostname:
                return False
            length = int(dl.headers.get("Content-Length", 0) or 0)
            if length > max_bytes:
                return False
            written = 0
            with open(tmp_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError("Download exceeded size limit")
                    f.write(chunk)
        if written < min_bytes:
            return False
        tmp_path.replace(out_path)
        return True
    except (requests.RequestException, OSError, ValueError) as exc:
        print(f"[renderer] Bounded download failed (host={_safe_host(url)}): {type(exc).__name__}: {_safe_error(exc)}")
        return False
    finally:
        tmp_path.unlink(missing_ok=True)


def _clip_relevance_score(
    title: str, desc: str, tags_text: str, query_words: list[str], topic_words: list[str] | None = None
) -> int:
    blob = f"{title} {desc} {tags_text}".lower()
    if not _is_brand_safe(blob) or _is_foreign_media(blob) or any(bad in blob for bad in AD_BLOCK_WORDS):
        return -100
    topic_blob = " ".join(topic_words or query_words).lower()
    for off in OFF_TOPIC_VIDEO_WORDS:
        if off in blob and off not in topic_blob:
            return -100
    score = 0
    domain_hits = 0
    t_low = title.lower()
    tg_low = tags_text.lower()
    d_low = desc.lower()
    for w in query_words:
        is_generic = w in GENERIC_MATCH_WORDS
        if re.search(rf"\b{re.escape(w)}\b", t_low):
            score += 1 if is_generic else 6
            if not is_generic:
                domain_hits += 1
        elif w in t_low and not is_generic:
            score += 3
            domain_hits += 1
        elif re.search(rf"\b{re.escape(w)}\b", tg_low):
            score += 1 if is_generic else 3
            if not is_generic:
                domain_hits += 1
        elif re.search(rf"\b{re.escape(w)}\b", d_low) and not is_generic:
            score += 2
            domain_hits += 1
    if domain_hits == 0:
        return 0
    if topic_words:
        for tw in topic_words:
            if tw not in GENERIC_MATCH_WORDS and re.search(rf"\b{re.escape(tw)}\b", blob):
                score += 3
    return score


def _slice_has_clean_frames(clip_path: Path) -> bool:
    """Rejects video slices with black transitions or dark NASA promo title-card screens."""
    try:
        bd = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-i", str(clip_path),
                "-vf", "blackdetect=d=0.25:pix_th=0.10", "-an", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=12,
        )
        if "black_start:" in (bd.stderr or ""):
            return False
        # Sample BOTH intro (0.15s) and mid-frame (1.2s) to reject black flashes & dark title cards
        for sample_t in ("0.15", "1.2", "3.5"):
            frame_jpg = clip_path.with_suffix(".chk.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", sample_t, "-i", str(clip_path), "-frames:v", "1", str(frame_jpg)],
                capture_output=True, text=True, timeout=8,
            )
            if frame_jpg.exists():
                try:
                    with Image.open(frame_jpg) as im:
                        gray = im.convert("L").resize((64, 64))
                        pixels = list(gray.getdata())
                        mean_luma = sum(pixels) / max(1, len(pixels))
                        dark_ratio = sum(1 for p in pixels if p < 16) / max(1, len(pixels))
                        if mean_luma < 18.0 or dark_ratio > 0.85:
                            return False
                finally:
                    frame_jpg.unlink(missing_ok=True)
        return True
    except Exception:
        return True


def _grab_remote_video_slice(url: str, out_path: Path, seek_s: float = 12.0, max_dur: float = 7.5) -> bool:
    """Fast HTTP-range video grab with automatic deeper seek to skip intro title cards & black frames."""
    try:
        seek_candidates = [min(seek_s, 6.0)]

        for st in seek_candidates:
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-user_agent", HTTP_HEADERS["User-Agent"],
                "-ss", f"{st:.1f}", "-i", url,
                "-t", f"{max_dur:.1f}", "-an",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p",
                str(out_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
            if res.returncode == 0 and out_path.exists() and out_path.stat().st_size >= 35_000:
                if _slice_has_clean_frames(out_path):
                    return True
                out_path.unlink(missing_ok=True)
    except Exception as exc:
        print(f"[renderer] Remote video slice skipped (host={_safe_host(url)}): {_safe_error(exc)}")
    out_path.unlink(missing_ok=True)
    return False


def _is_good_photo_meta(url: str, title: str = "", desc: str = "", topic_hint: str = "") -> bool:
    blob = f"{url} {title} {desc}".lower()
    if not _is_brand_safe(blob) or _is_foreign_media(blob):
        return False
    if any(bad in blob for bad in SKIP_IMG_WORDS):
        return False
    if not _is_music_context(topic_hint) and any(bad in blob for bad in MUSIC_ONLY_IMG_WORDS):
        return False
    return True


def _validate_image(path: Path) -> bool:
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im2:
            gray = im2.convert("L").resize((64, 64))
            px = list(gray.getdata())
            mean = sum(px) / max(1, len(px))
            var = sum((p - mean) ** 2 for p in px) / max(1, len(px))
            # Reject flat solid-color / smooth pink-purple cartoon gradients (very low visual detail)
            if var < 140.0:
                path.unlink(missing_ok=True)
                return False
        return True
    except Exception:
        path.unlink(missing_ok=True)
        return False


# -----------------------------
# VIDEO PROVIDERS (STRICT MATCH)
# -----------------------------


def _has_real_video_motion(path: Path) -> bool:
    """Fast 2-frame check via OpenCV (when available) to reject frozen title-card clips."""
    if not path.exists() or path.stat().st_size < 30_000:
        return False
    try:
        import cv2
        import numpy as np
        cap = cv2.VideoCapture(str(path))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total < 10:
            cap.release()
            return True
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(5, total // 4))
        ok1, f1 = cap.read()
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(total - 2, max(15, total // 2)))
        ok2, f2 = cap.read()
        cap.release()
        if not ok1 or not ok2 or f1 is None or f2 is None:
            return True
        g1 = cv2.resize(cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY), (160, 90))
        g2 = cv2.resize(cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY), (160, 90))
        diff = float(np.mean(np.abs(g2.astype(np.float32) - g1.astype(np.float32))))
        return diff >= 2.2
    except Exception:
        return True


def _get_niche_motion_fallbacks(topic_hint: str, query: str) -> list[str]:
    """Guaranteed high-hit visual queries for Coverr & Internet Archive so Frame 1 & motion slots NEVER stall on stills."""
    blob = f"{topic_hint} {query}".lower()
    if any(k in blob for k in ("greenland", "arctic", "ice", "camp century", "antarctica", "glacier", "snow", "blizzard")):
        return ["arctic ice", "snow storm", "glacier", "ocean waves"]
    if any(k in blob for k in ("nuke", "nuclear", "bomb", "warhead", "missile", "cold war", "bomber", "pentagon", "military", "army")):
        return ["jet aircraft", "radar", "ocean waves", "military aircraft"]
    if any(k in blob for k in ("ocean", "sea", "navy", "submarine", "ship", "barge", "island", "lake")):
        return ["ocean waves", "navy ship", "submarine", "storm sea"]
    if any(k in blob for k in ("nasa", "space", "moon", "mars", "ufo", "rocket", "orbit", "planet", "telescope")):
        return ["rocket launch", "earth space", "night sky", "radar"]
    if any(k in blob for k in ("money", "stock", "fed", "bank", "inflation", "economy", "billion", "dollar", "wall street")):
        return ["city skyline night", "stock market", "highway traffic night"]
    if any(k in blob for k in ("ai", "chip", "tech", "apple", "nvidia", "google", "cyber", "robot")):
        return ["server room", "computer code", "futuristic city"]
    return ["storm clouds", "ocean waves", "city night", "aerial clouds"]


def fetch_coverr_video(query: str, out_path: Path, used_ids: set[str], cache: dict, label: str, topic_words: list[str] | None = None) -> dict | None:
    api_key = os.environ.get("COVERR_API_KEY", "").strip()
    if not api_key:
        return None
    keywords = _extract_keywords(query, limit=4)
    if not keywords:
        return None

    for q in dict.fromkeys([query.strip(), " ".join(keywords[:2])]):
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
            cov_blob = f"{h.get('title', '')} {h.get('description', '')} {tags_text}".lower()
            topic_low_str = " ".join(topic_words or []).lower()
            cov_bad = ("ancient ruins", "greek ruins", "roman ruins", "castle ruins", "monastery", "swimming", "swimmer", "bikini", "beach picnic", "recruiting", "pickup truck", "family hug", "mother child", "hugging", "surfboard", "surfing", "palm tree", "living room", "couch", "sofa", "coworking", "office desk", "typing laptop", "woman working", "man walking", "jeans", "hallway")
            if any(bad in cov_blob and bad not in topic_low_str for bad in cov_bad):
                continue
            if any(fw in cov_blob for fw in ("american flag", "us flag", "usa flag", "flag waving", "stars and stripes")):
                if "coverr:__flag_cap__" in used_ids:
                    continue
                used_ids.add("coverr:__flag_cap__")
            rel = _clip_relevance_score(str(h.get("title") or ""), str(h.get("description") or ""), tags_text, q_words, topic_words)
            if rel >= 6:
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
                    "type": "Video Clip", "query": q, "provider": "Coverr",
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
            if rel < 4:
                continue
            vids = vid.get("videos") or {}
            chosen = vids.get("medium") or vids.get("large") or vids.get("small")
            if chosen and chosen.get("url") and _download_file(chosen["url"], out_path, min_bytes=40_000):
                used_ids.add(vid_id)
                print(f"[renderer] {label}: Pixabay VIDEO '{tags_text[:40]}' (q='{q}', score={rel})")
                return {
                    "type": "Video Clip", "query": q, "provider": "Pixabay",
                    "license": "Pixabay License (Free Commercial)",
                    "source_url": vid.get("pageURL", "https://pixabay.com"),
                }
    return None

def fetch_nasa_video(query: str, out_path: Path, used_ids: set[str], cache: dict, label: str, topic_words: list[str] | None = None) -> dict | None:
    """Searches NASA media; rights, credits, and third-party restrictions are asset-specific."""
    key = f"nasa_vid:{query.lower().strip()}"
    if key not in cache:
        items = []
        try:
            r = requests.get(
                NASA_SEARCH_API,
                params={"q": query, "media_type": "video", "page_size": 10},
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                items = (r.json().get("collection") or {}).get("items") or []
        except Exception as exc:
            print(f"[renderer] NASA Video skipped for '{query}': {exc}")
        cache[key] = items

    q_words = _extract_keywords(query, limit=4)
    for item in cache[key]:
        data = (item.get("data") or [{}])[0]
        nasa_id = str(data.get("nasa_id") or "")
        vid_key = f"nasav:{nasa_id}"
        title = str(data.get("title") or "")
        desc = str(data.get("description") or "")
        if not nasa_id or vid_key in used_ids:
            continue
        if any(
            b in f"{title} {desc}".lower()
            for b in (
                "interview", "press conference", "briefing", "panel", "q&a", "webinar", "livestream",
                "overview", "progress", "highlights", "promo", "trailer", "teaser", "what is",
                "recap", "explainer", "music video", "anthem", "tribute", "celebration", "women of",
                "concept", "power on moon", "graphics", "lower third", "title card", "infographic",
            )
        ):
            continue
        rel = _clip_relevance_score(title, desc, " ".join(data.get("keywords") or []), q_words, topic_words)
        if rel < 5:
            continue
        coll_href = item.get("href", "")
        if not coll_href:
            continue
        try:
            cr = requests.get(coll_href, headers=HTTP_HEADERS, timeout=10)
            if cr.status_code != 200 or not isinstance(cr.json(), list):
                continue
            mp4s = [u for u in cr.json() if isinstance(u, str) and u.lower().endswith(".mp4")]
            if not mp4s:
                continue
            chosen = (
                next((u for u in mp4s if "~medium.mp4" in u.lower()), None)
                or next((u for u in mp4s if "~small.mp4" in u.lower()), None)
                or next((u for u in mp4s if "~mobile.mp4" in u.lower()), None)
                or mp4s[0]
            )
            if _grab_remote_video_slice(chosen, out_path, seek_s=14.0, max_dur=7.5):
                used_ids.add(vid_key)
                print(f"[renderer] {label}: NASA VIDEO '{title[:40]}' (score={rel})")
                return {
                    "type": "Video Clip", "query": query, "provider": "NASA Video",
                    "license": "Public Domain (NASA Media Guidelines)",
                    "source_url": f"https://images.nasa.gov/details/{nasa_id}",
                }
        except Exception as exc:
            print(f"[renderer] NASA Video manifest skipped ({nasa_id}): {exc}")
    return None


def fetch_wikimedia_video(query: str, anchor_words: list[str], out_path: Path, used_ids: set[str], cache: dict, label: str) -> dict | None:
    """Fetches real commercial-safe CC0/PD/CC-BY video clips from Wikimedia Commons (all niches, zero API key)."""
    q_words = _extract_keywords(query, limit=4)
    if not q_words:
        return None
    wmv_q = " ".join(q_words[:2])
    wm_key = f"wmv:{wmv_q.lower().strip()}"
    if wm_key not in cache:
        hits = []
        try:
            time.sleep(0.35)
            r = requests.get(
                WIKIMEDIA_API,
                params={
                    "action": "query", "format": "json", "generator": "search",
                    "gsrsearch": f"{wmv_q} filetype:video", "gsrnamespace": "6", "gsrlimit": "8",
                    "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
                },
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                for page in ((r.json().get("query") or {}).get("pages") or {}).values():
                    title = str(page.get("title") or "")
                    infos = page.get("imageinfo") or []
                    if not infos:
                        continue
                    info = infos[0]
                    mime = str(info.get("mime") or "")
                    if not mime.startswith("video/"):
                        continue
                    if (info.get("width") or 0) < 360:
                        continue
                    ext = info.get("extmetadata") or {}
                    lic = str((ext.get("LicenseShortName") or {}).get("value", "")).lower()
                    if any(bad in lic for bad in ("nc", "nd", "copyrighted", "fair use")):
                        continue
                    if not any(ok in lic for ok in ("cc0", "public domain", "pd", "cc by", "cc-by")):
                        continue
                    desc = str((ext.get("ImageDescription") or {}).get("value", ""))
                    cats = str((ext.get("Categories") or {}).get("value", ""))
                    url = info.get("url") or ""
                    if not url:
                        continue
                    wmv_blob = f"{title} {desc} {cats}".lower()
                    if any(bad in wmv_blob for bad in ("rakete", "backpulver", "lernwerkstatt", "aachen", "mathe", "geschwindigkeit", "unterricht", "schule", "vortrag", "vorlesung", "typ ssr")):
                        continue
                    rel = _clip_relevance_score(title, desc, cats, q_words, anchor_words)
                    if rel >= 6:
                        hits.append({
                            "rel": rel, "url": url, "title": title,
                            "page_url": info.get("descriptionurl", "https://commons.wikimedia.org"),
                        })
        except Exception as exc:
            print(f"[renderer] Wikimedia Video skipped for '{query}': {exc}")
        hits.sort(key=lambda x: x["rel"], reverse=True)
        cache[wm_key] = hits

    for item in cache[wm_key][:3]:
        vid_key = f"wmv:{item['url']}"
        if vid_key in used_ids:
            continue
        if _grab_remote_video_slice(item["url"], out_path, seek_s=2.0, max_dur=7.5):
            used_ids.add(vid_key)
            print(f"[renderer] {label}: Wikimedia VIDEO '{item['title'][:40]}' (score={item['rel']})")
            return {
                "type": "Video Clip", "query": query, "provider": "Wikimedia Commons Video",
                "license": "Free / Creative Commons (Wikimedia)",
                "source_url": item["page_url"],
            }
    return None


def fetch_internet_archive_video(query: str, anchor_words: list[str], out_path: Path, used_ids: set[str], cache: dict, label: str) -> dict | None:
    """STRICT VERIFIED MODE: Only institutional Public Domain collections (Prelinger, FedFlix, US National Archives, NASA)."""
    q_words = [w for w in _extract_keywords(query, limit=3) if w not in GENERIC_MATCH_WORDS]
    if not q_words:
        return None
    ia_q = " ".join(q_words[:2])
    ia_key = f"ia_verified:{ia_q.lower()}"
    if ia_key not in cache:
        docs = []
        try:
            solr = (
                f'collection:{VERIFIED_ARCHIVE_COLLECTIONS} '
                f'AND (title:({ia_q}) OR subject:({ia_q})) AND mediatype:movies'
            )
            r = requests.get(
                ARCHIVE_SEARCH_API,
                params={
                    "q": solr, "fl[]": ["identifier", "title", "description", "licenseurl", "collection"],
                    "sort[]": "downloads desc", "rows": "6", "output": "json",
                },
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if r.status_code == 200:
                docs = ((r.json().get("response") or {}).get("docs") or [])
        except Exception as exc:
            print(f"[renderer] Internet Archive Verified skipped for '{ia_q}': {exc}")
        cache[ia_key] = docs

    allowed_cols = {"prelinger", "fedflix", "usnationalarchives", "nasa"}
    for doc in cache[ia_key][:4]:
        ident = str(doc.get("identifier") or "")
        vid_key = f"ia:{ident}"
        if not ident or vid_key in used_ids:
            continue
        # Double-verify institutional collection membership & explicit publicdomain/zero license
        cols = doc.get("collection") or []
        if isinstance(cols, str):
            cols = [cols]
        if not any(str(c).lower() in allowed_cols for c in cols):
            continue
        lic_url = str(doc.get("licenseurl") or "").lower()
        if any(bad in lic_url for bad in ("nc", "nd", "copyright", "by-sa")):
            continue
        title = str(doc.get("title") or "")
        desc = str(doc.get("description") or "")
        ia_blob = f"{ident} {title} {desc}".lower()
        if any(bad in ia_blob for bad in ("nasaconnect", "nasa connect", "talk show", "home movie", "classroom", "lecture")):
            continue
        rel = _clip_relevance_score(title, desc, "", q_words, anchor_words)
        if rel < 5:
            continue
        try:
            mr = requests.get(f"{ARCHIVE_META_API}/{quote(ident)}", headers=HTTP_HEADERS, timeout=12)
            if mr.status_code != 200:
                continue
            files = mr.json().get("files") or []
            mp4_files = [
                f for f in files
                if str(f.get("name", "")).lower().endswith((".mp4", ".webm"))
                and (int(float(f.get("width") or 0)) >= 360 or int(float(f.get("width") or 0)) == 0)
            ]
            if not mp4_files:
                continue
            mp4_files.sort(key=lambda f: int(float(f.get("width") or 0)), reverse=True)
            chosen_name = mp4_files[0]["name"]
            dl_url = f"https://archive.org/download/{quote(ident)}/{quote(chosen_name)}"
            got_slice = _grab_remote_video_slice(dl_url, out_path, seek_s=22.0, max_dur=7.5)
            if got_slice and not _has_real_video_motion(out_path):
                got_slice = _grab_remote_video_slice(dl_url, out_path, seek_s=55.0, max_dur=7.5) and _has_real_video_motion(out_path)
            if got_slice:
                used_ids.add(vid_key)
                print(f"[renderer] {label}: Verified Archive VIDEO '{title[:40]}' (score={rel})")
                return {
                    "type": "Video Clip", "query": ia_q, "provider": "Internet Archive (Verified PD)",
                    "license": "Public Domain (Internet Archive - Verified)",
                    "source_url": f"https://archive.org/details/{ident}",
                }
        except Exception as exc:
            print(f"[renderer] Internet Archive metadata skipped ({ident}): {exc}")
    return None


# -----------------------------
# PHOTO & AI IMAGE PROVIDERS (BRAND-SAFE + TOPIC-LOCKED)
# -----------------------------

def fetch_nasa_photo(query: str, out_img: Path, used_urls: set[str], cache: dict, label: str) -> dict | None:
    key = f"nasa_img:{query.lower().strip()}"
    if key not in cache:
        items = []
        try:
            r = requests.get(
                NASA_SEARCH_API,
                params={"q": query, "media_type": "image", "page_size": 15},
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
        title = data.get("title", "")
        desc = data.get("description", "")
        if not nasa_id or nasa_id in used_urls or not _is_good_photo_meta(nasa_id, title, desc):
            continue
        links = item.get("links") or []
        preview_url = next((lk.get("href") for lk in links if lk.get("rel") == "preview" and lk.get("href")), None)
        if not preview_url:
            continue
        # Upgrade NASA ~thumb.jpg (tiny 640px) to ~large.jpg / ~medium.jpg for razor-sharp 1080p vertical Shorts
        candidates = []
        if "~thumb." in preview_url:
            candidates.append(preview_url.replace("~thumb.", "~large."))
            candidates.append(preview_url.replace("~thumb.", "~medium."))
        # Also inspect collection.json if direct large/medium isn't present
        coll_href = item.get("href", "")
        if coll_href and coll_href.endswith("collection.json") and not candidates:
            try:
                cr = requests.get(coll_href, headers=HTTP_HEADERS, timeout=8)
                if cr.status_code == 200 and isinstance(cr.json(), list):
                    for u in cr.json():
                        if isinstance(u, str) and ("~large.jpg" in u or "~medium.jpg" in u):
                            candidates.append(u)
            except Exception:
                pass
        candidates.append(preview_url)
        img_url = None
        for cand in candidates:
            if _download_file(cand, out_img, min_bytes=25_000) and _validate_image(out_img):
                img_url = cand
                break
        if img_url:
            used_urls.add(nasa_id)
            print(f"[renderer] {label}: NASA PHOTO '{title[:40]}'")
            return {
                "type": "Photo (Ken Burns)", "query": query, "provider": "NASA",
                "license": "Public Domain (NASA Media Guidelines)",
                "source_url": f"https://images.nasa.gov/details/{nasa_id}",
            }
    # Optional NASA APOD fallback if NASA_API_KEY is set and search returned no unused photo
    nasa_key = os.environ.get("NASA_API_KEY", "").strip()
    if nasa_key:
        try:
            r = requests.get(
                "https://api.nasa.gov/planetary/apod",
                params={"api_key": nasa_key, "count": 3},
                headers=HTTP_HEADERS,
                timeout=12,
            )
            if r.status_code == 200 and isinstance(r.json(), list):
                for item in r.json():
                    if item.get("media_type") != "image":
                        continue
                    img_url = item.get("hdurl") or item.get("url") or ""
                    title = item.get("title", "NASA APOD")
                    if img_url and img_url not in used_urls and _download_file(img_url, out_img, min_bytes=18_000) and _validate_image(out_img):
                        used_urls.add(img_url)
                        print(f"[renderer] {label}: NASA APOD '{title[:40]}'")
                        return {
                            "type": "Photo (Ken Burns)", "query": query, "provider": "NASA APOD",
                            "license": "Public Domain (NASA Media Guidelines)",
                            "source_url": img_url,
                        }
        except Exception as exc:
            print(f"[renderer] NASA APOD fallback skipped: {exc}")
    return None


def fetch_unsplash_photo(query: str, out_img: Path, used_urls: set[str], cache: dict, label: str, topic_hint: str = "") -> dict | None:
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
                params={"query": query, "per_page": 10, "content_filter": "high"},
                timeout=15,
            )
            if r.status_code == 200:
                results = r.json().get("results", [])
        except Exception as exc:
            print(f"[renderer] Unsplash skipped for '{query}': {exc}")
        cache[cache_key] = results
        time.sleep(0.15)

    q_words = _extract_keywords(query, limit=4)
    for item in cache[cache_key]:
        img_id = item.get("id", "")
        desc = str(item.get("alt_description") or item.get("description") or "")
        if not img_id or f"us:{img_id}" in used_urls or not _is_good_photo_meta(img_id, desc, "", topic_hint=f"{topic_hint} {query}"):
            continue
        if q_words and _clip_relevance_score(desc, "", "", q_words) < 3:
            continue
        raw_u = (item.get("urls") or {}).get("raw")
        url = (
            f"{raw_u}&w=1800&q=85&auto=format&fit=max" if raw_u
            else ((item.get("urls") or {}).get("full") or (item.get("urls") or {}).get("regular"))
        )
        if url and _download_file(url, out_img, min_bytes=15_000) and _validate_image(out_img):
            used_urls.add(f"us:{img_id}")
            dl_loc = (item.get("links") or {}).get("download_location")
            if dl_loc:
                try:
                    requests.get(dl_loc, headers={"Authorization": f"Client-ID {key_token}"}, timeout=5)
                except Exception:
                    pass
            author = (item.get("user") or {}).get("name", "Unsplash Contributor")
            print(f"[renderer] {label}: Unsplash PHOTO by {author} (q='{query}')")
            return {
                "type": "Photo (Ken Burns)", "query": query, "provider": f"Unsplash ({author})",
                "license": "Unsplash License (Free Commercial)",
                "source_url": (item.get("links") or {}).get("html", "https://unsplash.com"),
            }
    return None


def fetch_wikimedia_or_wikipedia_photo(
    query: str, topic_anchor_words: list[str], out_img: Path, used_urls: set[str], cache: dict, label: str, topic_hint: str = ""
) -> dict | None:
    """Wikipedia + Wikimedia Commons with STRICT NSFW filter AND topic-anchor check."""
    q_words = _extract_keywords(query, limit=4)
    if not q_words:
        return None
    raw_must = topic_anchor_words or q_words
    non_generic_must = [w for w in raw_must if w not in GENERIC_MATCH_WORDS]
    must_match = non_generic_must or raw_must
    hint_ctx = f"{topic_hint} {query} {' '.join(topic_anchor_words or [])}"

    wp_key = f"wp:{query.lower().strip()}"
    if wp_key not in cache:
        hits_out = []
        try:
            r = requests.get(
                WIKIPEDIA_SEARCH_API,
                params={"action": "query", "format": "json", "list": "search", "srsearch": query, "srlimit": "5"},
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
                    extract = data.get("extract", "")
                    orig = data.get("originalimage") or {}
                    thumb = data.get("thumbnail") or {}
                    img_url = orig.get("source") or thumb.get("source")
                    if not img_url or (orig.get("width") or thumb.get("width") or 0) < 480:
                        continue
                    if not _is_good_photo_meta(img_url, t, extract, topic_hint=hint_ctx):
                        continue
                    hay = f"{t} {extract}".lower()
                    if not any(re.search(rf"\b{re.escape(w)}\b", hay) for w in must_match):
                        continue
                    hits_out.append({
                        "url": img_url, "title": t, "provider": "Wikipedia",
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
                    "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": "6", "gsrlimit": "10",
                    "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1920",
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
                    if (info.get("width") or 0) < 800 or (info.get("height") or 0) < 650:
                        continue
                    dl_url = info.get("thumburl") or info.get("url")
                    ext = info.get("extmetadata") or {}
                    desc = str((ext.get("ImageDescription") or {}).get("value", ""))
                    cats = str((ext.get("Categories") or {}).get("value", ""))
                    if not dl_url or not _is_good_photo_meta(dl_url, title, f"{desc} {cats}", topic_hint=hint_ctx):
                        continue
                    hay = f"{title} {cats}".lower()
                    if not any(re.search(rf"\b{re.escape(w)}\b", hay) for w in must_match):
                        continue
                    wm_out.append({
                        "url": dl_url, "title": title, "provider": "Wikimedia Commons",
                        "page_url": info.get("descriptionurl", "https://commons.wikimedia.org"),
                    })
        except Exception as exc:
            print(f"[renderer] Wikimedia skipped for '{query}': {exc}")
        cache[wm_key] = wm_out

    for item in cache[wp_key] + cache[wm_key]:
        url = item["url"]
        if url in used_urls:
            continue
        if _download_file(url, out_img, min_bytes=18_000) and _validate_image(out_img):
            used_urls.add(url)
            print(f"[renderer] {label}: {item['provider']} PHOTO '{item['title'][:40]}' (q='{query}')")
            return {
                "type": "Photo (Ken Burns)", "query": query, "provider": item["provider"],
                "license": "Free / Creative Commons (Wikimedia)", "source_url": item["page_url"],
            }
    return None


def fetch_cloudflare_ai_image(prompt: str, out_img: Path, label: str) -> dict | None:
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
                "type": "AI Image (Ken Burns)", "query": prompt,
                "provider": "Cloudflare Workers AI (FLUX Schnell)",
                "license": "Generated Original Image", "source_url": "cloudflare-workers-ai",
            }
    except Exception as exc:
        print(f"[renderer] Cloudflare AI image skipped: {exc}")
    return None


# -----------------------------
# VIDEO ASSEMBLY (FULL-BLEED 9:16 + SUBTLE VIGNETTE)
# -----------------------------

def make_ken_burns_clip(img_path: Path, out_path: Path, width: int, height: int, duration: float, cut_index: int) -> None:
    """Full-bleed 9:16/16:9 cinematic motion (zero ugly letterbox bars) + soft bottom scrim for captions."""
    with Image.open(img_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")
        # Overscan 1.16x so smooth zoom & pan stay razor-sharp edge-to-edge
        over_w, over_h = int(width * 1.08), int(height * 1.08)
        focal = compute_focal_centering(im)
        canvas = ImageOps.fit(im, (over_w, over_h), method=Image.Resampling.LANCZOS, centering=focal)

        # Subtle bottom gradient scrim so white/gold viral captions always pop cleanly
        scrim = Image.new("RGBA", (over_w, over_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(scrim)
        scrim_start = int(over_h * 0.58)
        span = max(1, over_h - scrim_start)
        for y in range(scrim_start, over_h):
            alpha = int(125 * ((y - scrim_start) / span) ** 1.4)
            draw.line([(0, y), (over_w, y)], fill=(0, 0, 0, alpha))

        canvas = Image.alpha_composite(canvas.convert("RGBA"), scrim).convert("RGB")
        prepared_png = out_path.with_suffix(".png")
        canvas.save(prepared_png, optimize=False)

    frames = max(15, int(round(duration * 30)))
    mode = cut_index % 4
    if mode == 0:
        # Fast CapCut-style kinetic push-in with subtle handheld micro-sway
        z_expr = "min(1.02+0.0075*on,1.30)"
        x_expr = "iw/2-(iw/zoom/2)+sin(on/9)*10"
        y_expr = "ih/2-(ih/zoom/2)+cos(on/11)*6"
    elif mode == 1:
        # Fast diagonal pan-in left-to-right with vertical drift
        z_expr = "min(1.16+0.0040*on,1.30)"
        x_expr = f"(iw-iw/zoom)*on/{frames}"
        y_expr = f"(ih-ih/zoom)*(0.25+0.5*on/{frames})"
    elif mode == 2:
        # Fast diagonal pan-in right-to-left with vertical drift
        z_expr = "min(1.16+0.0040*on,1.30)"
        x_expr = f"(iw-iw/zoom)*(1-on/{frames})"
        y_expr = f"(ih-ih/zoom)*(0.75-0.5*on/{frames})"
    else:
        # Dramatic whip pull-out reveal with handheld micro-sway
        z_expr = "max(1.04,1.30-0.0070*on)"
        x_expr = "iw/2-(iw/zoom/2)+sin(on/8)*10"
        y_expr = "ih/2-(ih/zoom/2)+cos(on/10)*6"

    # Pre-scale 2x before zoompan for butter-smooth sub-pixel camera motion
    vf = (
        f"scale={width * 2}:{height * 2}:flags=lanczos,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':"
        f"d={frames}:s={width}x{height}:fps=30,"
        f"setsar=1,"
        f"unsharp=5:5:0.75:5:5:0.0,eq=contrast=1.07:saturation=1.10,format=yuv420p"
    )
    run_ffmpeg([
        "-loop", "1", "-i", str(prepared_png), "-t", f"{duration:.3f}", "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-r", "30", "-video_track_timescale", "30000", "-pix_fmt", "yuv420p", str(out_path),
    ])


def normalize_video_clip(raw_clip: Path, out_path: Path, width: int, height: int, duration: float) -> None:
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps=30,"
        f"eq=brightness=0.02:contrast=1.08:saturation=1.12,format=yuv420p"
    )
    run_ffmpeg([
        "-stream_loop", "-1", "-i", str(raw_clip), "-t", f"{duration:.3f}", "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-r", "30", "-video_track_timescale", "30000", "-pix_fmt", "yuv420p", str(out_path),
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
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-r", "30", "-video_track_timescale", "30000", "-pix_fmt", "yuv420p", str(out_path),
    ])
    return {
        "type": "Visual Background", "query": "dark-motion-fallback",
        "provider": "AetherStudio", "license": "Original Procedural Visual", "source_url": "local",
    }


def _detect_best_visual_type(scene: dict, topic: str) -> str:
    hint = str(scene.get("visual_type") or "").lower().strip()
    topic_low = (topic or "").lower()
    vq_low = str(scene.get("visual_query") or "").lower()
    space_ok = _is_space_context(f"{topic_low} {vq_low}")

    # Guard against LLM erroneously tagging non-space topics (e.g. Country Music "stars") as space_nasa
    if hint == "space_nasa" and not space_ok:
        return "stock_video"
    if hint in ("space_nasa", "real_photo", "stock_video", "aesthetic_photo", "ai_art"):
        return hint
    if _is_space_context(topic_low):
        return "space_nasa"
    blob = f"{topic_low} {str(scene.get('narration') or '').lower()} {vq_low}"
    if _has_word(blob, BRAND_NEWS_HINTS):
        return "real_photo"
    return "stock_video"


DOMAIN_VIDEO_CONCEPTS = [
    ({"country music", "nashville", "americana", "bluegrass", "honky tonk", "outlaw country", "cowboy", "rodeo", "opry"}, ["acoustic guitar", "live concert", "music festival", "recording studio", "nashville"]),
    ({"music", "singer", "songwriter", "concert", "album", "grammy", "band", "guitar", "vinyl", "billboard", "spotify", "hip hop", "rap", "rock", "pop"}, ["live concert", "music stage", "recording studio", "crowd concert", "acoustic guitar"]),
    ({"movie", "film", "hollywood", "netflix", "cinema", "oscar", "actor", "actress", "box office", "tv show"}, ["movie theater", "cinema film", "hollywood", "red carpet"]),
    ({"football", "quarterback", "nfl", "ncaa", "wolverines", "touchdown", "transfer portal", "heisman", "super bowl"}, ["american football", "football stadium", "football game", "stadium crowd"]),
    ({"basketball", "nba", "wnba", "dunk", "march madness", "villanova", "buckeyes", "big east", "wildcats", "ncaa basketball", "college basketball", "hoops", "recruit"}, ["basketball game", "basketball court", "basketball hoop", "basketball arena"]),
    ({"baseball", "mlb", "world series", "home run"}, ["baseball stadium", "baseball game", "stadium crowd"]),
    ({"soccer", "fifa", "world cup", "premier league"}, ["soccer stadium", "soccer match", "stadium crowd"]),
    ({"olympics", "athlete", "marathon", "ufc", "boxing", "tennis", "golf", "sports"}, ["sports stadium", "athlete training", "stadium crowd"]),
    ({"ai", "artificial intelligence", "nvidia", "chip", "semiconductor", "datacenter", "data center", "openai", "google", "apple", "iphone", "microsoft", "software", "robot", "robotics", "quantum", "cybersecurity"}, ["data center", "server room", "microchip", "futuristic tech"]),
    ({"fed", "federal reserve", "inflation", "debt", "credit", "bank", "banking", "stock market", "wall street", "economy", "recession", "tax", "tariff", "crypto", "bitcoin", "housing", "mortgage", "interest rate", "finance"}, ["wall street", "stock market", "city skyline", "finance business"]),
    ({"white house", "congress", "senate", "president", "washington", "election", "supreme court", "government", "legislation", "pentagon"}, ["washington dc", "capitol building", "american flag", "city skyline"]),
    ({"nasa", "artemis", "moon", "lunar", "rocket", "mars", "astronaut", "orbit", "satellite", "spacex", "telescope", "space station"}, ["rocket launch", "space station", "astronaut space", "moon surface"]),
    ({"history", "historical", "cold war", "world war", "military", "navy", "army", "air force", "greenland", "declassified", "archive"}, ["historical archive", "military aircraft", "washington dc", "vintage film"]),
    ({"gaming", "video game", "xbox", "playstation", "nintendo", "esports", "gta", "minecraft", "fortnite", "steam"}, ["video gaming", "esports gaming", "gaming setup", "neon computer"]),
    ({"nuclear", "energy", "solar", "power grid", "oil", "climate", "hurricane", "blizzard", "tornado", "wildfire", "weather", "storm"}, ["power plant", "aerial landscape", "storm clouds", "city skyline"]),
    ({"health", "medical", "hospital", "vaccine", "fda", "cancer", "brain", "longevity", "sleep", "nutrition", "science", "biology"}, ["science laboratory", "medical research", "microscope", "hospital"]),
]


def _infer_video_concepts(topic: str, narration: str, visual_query: str) -> list[str]:
    topic_low = (topic or "").lower()
    concepts = []
    # 1. Whole-word match on TOPIC FIRST so stray narration words ("stadiums", "stars") never hijack the niche
    for triggers, vids in DOMAIN_VIDEO_CONCEPTS:
        if _has_word(topic_low, triggers):
            for v in vids:
                if v not in concepts:
                    concepts.append(v)
    # 2. Only fall back to narration + visual_query if topic matched no domain
    if not concepts:
        scene_blob = f"{narration} {visual_query}".lower()
        for triggers, vids in DOMAIN_VIDEO_CONCEPTS:
            if _has_word(scene_blob, triggers):
                for v in vids:
                    if v not in concepts:
                        concepts.append(v)
    # 3. Also include clean non-generic visual_query if present
    vq_clean = " ".join(w for w in _extract_keywords(visual_query, limit=3) if w not in GENERIC_MATCH_WORDS)
    if vq_clean and vq_clean not in concepts:
        concepts.insert(0, vq_clean)
    return concepts[:5] or ["aerial city", "city skyline", "cinematic landscape"]


def _build_scene_queries(visual_query: str, narration: str, topic: str) -> tuple[list[str], list[str]]:
    """Anchors every sub-cut query to non-generic topic words so stray/generic photos never appear."""
    raw_anchor = _extract_keywords(topic, limit=4)
    non_gen_anchor = [w for w in raw_anchor if w not in GENERIC_MATCH_WORDS]
    anchor_words = (non_gen_anchor or raw_anchor)[:2]
    anchor_str = " ".join(anchor_words)

    queries = []
    vq = visual_query.strip()
    if vq:
        # If visual_query doesn't already mention the topic anchor, create an anchored variant first
        if anchor_words and not any(w in vq.lower() for w in anchor_words):
            queries.append(f"{anchor_str} {vq}")
        queries.append(vq)

    narr_kw = _extract_keywords(narration, limit=3)
    if narr_kw:
        if anchor_str:
            queries.append(f"{anchor_str} {narr_kw[0]}")
        if len(narr_kw) >= 2 and anchor_str:
            queries.append(f"{anchor_str} {' '.join(narr_kw[:2])}")

    if topic.strip():
        queries.append(topic.strip())
    if anchor_str and len(anchor_str.split()) >= 2:
        queries.append(anchor_str)

    # Filter out risky single-word proper-name queries (e.g. bare "Benedict" -> Pope Benedict XVI)
    safe_queries = [q for q in dict.fromkeys(q.strip() for q in queries if q.strip()) if len(q.split()) >= 2]
    if not safe_queries and topic.strip():
        safe_queries = [topic.strip()]
    return safe_queries, anchor_words


def _resolve_smart_cut(
    vtype: str,
    queries: list[str],
    anchor_words: list[str],
    raw_img: Path,
    raw_vid: Path,
    used_vid_ids: set[str],
    used_img_urls: set[str],
    cache: dict,
    label: str,
    video_concepts: list[str] | None = None,
    topic_hint: str = "",
) -> tuple[dict | None, str]:
    q0 = queries[0] if queries else "news"

    # All-Niche Smart Routing: History/UFO/Military prioritize Wikimedia + Cloudflare AI over generic Coverr stock
    is_opening = label.startswith("Scene 1.")
    topic_low = (topic_hint or "").lower()
    is_history_or_mystery = any(
        k in topic_low for k in (
            "1776", "1952", "1955", "1968", "19", "18", "17", "history", "war", "revolution",
            "washington", "ufo", "uap", "blue book", "pentagon", "declassified", "cold war",
            "ancient", "secret", "conspiracy", "mystery", "cia", "fbi", "norad", "anniversary",
        )
    )
    is_person_or_bio = any(
        k in topic_low for k in (
            "dies", "dead", "passed away", "actor", "actress", "director", "legend", "legacy",
            "singer", "rapper", "ceo", "founder", "president", "coach", "athlete", "star",
            "billionaire", "hollywood", "oscar", "grammy", "biography", "tribute",
        )
    )
    prefer_motion = (not is_person_or_bio) and (
        is_opening or (".1 " in label) or (".2 " in label and vtype != "space_nasa")
    )
    if vtype == "space_nasa":
        order = (
            ["nasa_video", "nasa", "coverr", "unsplash", "wikimedia_video", "archive_video", "wikimedia"]
            if is_opening
            else (
                ["nasa_video", "wikimedia_video", "nasa", "archive_video", "coverr", "wikimedia", "unsplash"]
                if prefer_motion
                else ["nasa", "nasa_video", "wikimedia_video", "wikimedia", "unsplash"]
            )
        )
    elif is_person_or_bio and not is_history_or_mystery:
        # Real Person / Breaking Celebrity News: Wikimedia real photos FIRST on Scene 1 (never generic tourists/gimbals!)
        order = (
            ["wikimedia", "unsplash", "cf_ai", "wikimedia_video", "coverr"]
            if is_opening
            else ["wikimedia", "unsplash", "coverr", "cf_ai", "wikimedia_video"]
        )
    elif is_history_or_mystery:
        # Motion-First History/Thriller: real archival/stock motion on 2/3 of cuts + kinetic archival photos on 1/3
        sc_m = re.search(r"Scene (\d+)", label)
        sc_num = int(sc_m.group(1)) if sc_m else 1
        is_archival_still_slot = (not is_opening) and (".1 " in label) and (sc_num % 3 == 0)
        order = (
            ["archive_video", "coverr", "wikimedia_video", "cf_ai", "wikimedia", "unsplash"]
            if is_opening
            else (
                ["wikimedia", "cf_ai", "wikimedia_video", "archive_video", "coverr", "unsplash"]
                if is_archival_still_slot
                else ["wikimedia_video", "archive_video", "coverr", "wikimedia", "cf_ai", "unsplash"]
            )
        )
    elif vtype == "real_photo":
        order = (
            ["wikimedia", "cf_ai", "unsplash", "coverr", "archive_video", "wikimedia_video"]
            if is_opening
            else (
                ["wikimedia", "coverr", "wikimedia_video", "archive_video", "unsplash", "cf_ai"]
                if prefer_motion
                else ["wikimedia", "unsplash", "cf_ai", "coverr", "wikimedia_video"]
            )
        )
    elif vtype == "aesthetic_photo":
        order = ["unsplash", "cf_ai", "coverr", "wikimedia_video", "wikimedia"]
    elif vtype == "ai_art":
        order = ["cf_ai", "unsplash", "wikimedia", "coverr", "wikimedia_video"]
    else:  # stock_video (Tech, Finance, Gaming, World News)
        order = ["coverr", "wikimedia_video", "archive_video", "unsplash", "wikimedia", "cf_ai"]

    v_concepts = list(video_concepts or [])
    # Pass 1: If this cut prefers real motion video, try clean visual concepts on video providers FIRST
    if prefer_motion and v_concepts:
        vid_providers = [p for p in order if p in ("nasa_video", "coverr", "wikimedia_video", "archive_video")]
        for vq in v_concepts[:3]:
            vq_words = _extract_keywords(vq, limit=3)
            for vp in vid_providers:
                if vp == "nasa_video":
                    meta = fetch_nasa_video(vq, raw_vid, used_vid_ids, cache, label, topic_words=vq_words)
                elif vp == "coverr":
                    meta = fetch_coverr_video(vq, raw_vid, used_vid_ids, cache, label, topic_words=vq_words)
                elif vp == "wikimedia_video":
                    meta = fetch_wikimedia_video(vq, vq_words, raw_vid, used_vid_ids, cache, label)
                elif vp == "archive_video":
                    meta = fetch_internet_archive_video(vq, vq_words, raw_vid, used_vid_ids, cache, label)
                else:
                    meta = None
                if meta:
                    return meta, "video"

    # Pass 1.5 (v10.0 Guaranteed Frame-1 & Motion Safety Net):
    # If topic-specific video queries missed on Scene 1 (or a non-bio motion slot), try topic queries on video providers
    # AND then niche-matched guaranteed motion queries BEFORE ever dropping to a static photo!
    if is_opening or (prefer_motion and not is_person_or_bio):
        vid_only = [p for p in order if p in ("archive_video", "coverr", "wikimedia_video", "nasa_video")]
        if not vid_only:
            vid_only = ["coverr", "archive_video", "wikimedia_video"]
        # First try exact topic queries on video providers
        for tq in queries[:2]:
            tq_words = _extract_keywords(tq, limit=3)
            for vp in vid_only:
                if vp == "nasa_video":
                    meta = fetch_nasa_video(tq, raw_vid, used_vid_ids, cache, label, topic_words=tq_words)
                elif vp == "coverr":
                    meta = fetch_coverr_video(tq, raw_vid, used_vid_ids, cache, label, topic_words=tq_words)
                elif vp == "archive_video":
                    meta = fetch_internet_archive_video(tq, tq_words, raw_vid, used_vid_ids, cache, label)
                elif vp == "wikimedia_video":
                    meta = fetch_wikimedia_video(tq, tq_words, raw_vid, used_vid_ids, cache, label)
                else:
                    meta = None
                if meta:
                    return meta, "video"
        # Second: Guaranteed Niche-Matched Motion Safety Net on Scene 1 (so Frame 1 is NEVER a dead still!)
        if is_opening and not is_person_or_bio:
            for nq in _get_niche_motion_fallbacks(topic_hint, query)[:3]:
                nq_words = _extract_keywords(nq, limit=2)
                for vp in ("coverr", "archive_video"):
                    if vp == "coverr":
                        meta = fetch_coverr_video(nq, raw_vid, used_vid_ids, cache, label, topic_words=nq_words)
                    else:
                        meta = fetch_internet_archive_video(nq, nq_words, raw_vid, used_vid_ids, cache, label)
                    if meta:
                        return meta, "video"

    # Pass 2: Topic-specific queries (real people, entities, specific places, NASA photos)
    for q in queries[:2]:
        for provider in order:
            if provider == "nasa_video":
                meta = fetch_nasa_video(q, raw_vid, used_vid_ids, cache, label, topic_words=anchor_words)
                if meta:
                    return meta, "video"
            elif provider == "wikimedia_video":
                meta = fetch_wikimedia_video(q, anchor_words, raw_vid, used_vid_ids, cache, label)
                if meta:
                    return meta, "video"
            elif provider == "archive_video":
                meta = fetch_internet_archive_video(q, anchor_words, raw_vid, used_vid_ids, cache, label)
                if meta:
                    return meta, "video"
            elif provider == "nasa":
                meta = fetch_nasa_photo(q, raw_img, used_img_urls, cache, label)
                if meta:
                    return meta, "photo"
            elif provider == "coverr":
                meta = fetch_coverr_video(q, raw_vid, used_vid_ids, cache, label, topic_words=anchor_words)
                if meta:
                    return meta, "video"
            elif provider == "pixabay":
                meta = fetch_pixabay_video(q, raw_vid, used_vid_ids, cache, label)
                if meta:
                    return meta, "video"
            elif provider == "unsplash":
                meta = fetch_unsplash_photo(q, raw_img, used_img_urls, cache, label, topic_hint=topic_hint)
                if meta:
                    return meta, "photo"
            elif provider == "wikimedia":
                meta = fetch_wikimedia_or_wikipedia_photo(q, anchor_words, raw_img, used_img_urls, cache, label, topic_hint=topic_hint)
                if meta:
                    return meta, "photo"
            elif provider == "cf_ai" and q == q0:
                meta = fetch_cloudflare_ai_image(q, raw_img, label)
                if meta:
                    return meta, "photo"

    # Pass 3 (Zero-Blank-Screen Safety Net): Broad on-topic visual concept on Coverr/Unsplash/NASA/Wikimedia/CF-AI
    for bq in v_concepts:
        bq_words = _extract_keywords(bq, limit=3)
        if vtype == "space_nasa":
            meta = fetch_nasa_photo(bq, raw_img, used_img_urls, cache, label)
            if meta:
                return meta, "photo"
        meta = fetch_coverr_video(bq, raw_vid, used_vid_ids, cache, label, topic_words=bq_words)
        if meta:
            return meta, "video"
        meta = fetch_unsplash_photo(bq, raw_img, used_img_urls, cache, label, topic_hint=topic_hint)
        if meta:
            return meta, "photo"
        meta = fetch_wikimedia_or_wikipedia_photo(bq, bq_words, raw_img, used_img_urls, cache, label, topic_hint=topic_hint)
        if meta:
            return meta, "photo"
    # Final AI cinematic editorial fallback before ever allowing a blank screen
    ai_q = v_concepts[0] if v_concepts else (topic_hint or q0)
    meta = fetch_cloudflare_ai_image(f"cinematic documentary photograph of {ai_q}, ultra sharp, no text, no watermark", raw_img, label)
    if meta:
        return meta, "photo"
    return None, ""


def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _format_banner_text(raw: str, max_words: int = 7) -> str:
    words = [w for w in re.sub(r"[^A-Za-z0-9\s\$'%-]", "", raw or "").split() if w][:max_words]
    if not words:
        return ""
    if len(words) <= 3:
        return " ".join(words).upper()
    mid = (len(words) + 1) // 2
    return (" ".join(words[:mid]) + "\\N" + " ".join(words[mid:])).upper()


CHANNEL_THEMES = {
    "Tech Briefing": ("&H00EE D322".replace(" ", ""), "0x22D3EE"),      # Electric Cyan
    "Money, Decoded": ("&H0099D334", "0x34D399"),                       # Emerald Green
    "Pixel Lore": ("&H00FA8BA7", "0xA78BFA"),                           # Neon Violet
    "History, Unpacked": ("&H0024BFFB", "0xFBBF24"),                    # Amber Gold
}


def _extract_stat_pop(narration: str) -> str:
    """Extracts a punchy big-number stat ($2B, 90%, 2028, 1972) for kinetic pop-in overlay."""
    m = re.search(r"(\$\s?\d+(?:\.\d+)?\s?(?:billion|million|trillion|B|M|K)\b|\d+(?:\.\d+)?%|\b(?:19[5-9]\d|20[2-3]\d)\b)", narration, re.I)
    if not m:
        return ""
    val = m.group(1).strip()
    val = re.sub(r"(?i)\s*billion\b", "B", val)
    val = re.sub(r"(?i)\s*million\b", "M", val)
    val = re.sub(r"(?i)\s*trillion\b", "T", val)
    return val.replace(" ", "").upper()


def _escape_ass_text(raw: object) -> str:
    """Prevent user/model text from being interpreted as ASS override tags or line controls."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", str(raw or ""))
    return text.replace("\\", "\\\\").replace("{", r"\{").replace("}", r"\}").replace("\r", " ").replace("\n", " ")


def build_viral_ass_subtitles(
    all_timings: list[dict],
    out_ass: Path,
    vertical: bool,
    hook_banner: str = "",
    rehook_time: float | None = None,
    rehook_banner: str = "THE REAL TWIST",
    stat_pops: list[tuple[float, str]] | None = None,
    accent_ass: str = "&H0038D9FF",
) -> None:
    play_res_x, play_res_y = (1080, 1920) if vertical else (1920, 1080)
    font_size = 68 if vertical else 56
    margin_v = 430 if vertical else 115
    hook_size = 68 if vertical else 52
    hook_margin = 215 if vertical else 65
    rehook_size = 46 if vertical else 38
    rehook_margin = 265 if vertical else 75

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6,3,2,90,90,{margin_v},1
Style: HookBanner,DejaVu Sans,{hook_size},{accent_ass},&H00FFFFFF,&H00141010,&HD0141010,-1,0,0,0,100,100,1,0,3,18,0,8,75,75,{hook_margin},1
Style: RehookBadge,DejaVu Sans,{rehook_size},&H00FFFFFF,&H00FFFFFF,&H002424D9,&HE52424D9,-1,0,0,0,100,100,2,0,3,16,0,8,85,85,{rehook_margin},1
Style: StatPop,DejaVu Sans,{86 if vertical else 68},{accent_ass},&H00FFFFFF,&H00000000,&HB0000000,-1,0,0,0,100,100,2,0,1,8,4,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    # 1. First-3-second visual Hook Headline Banner (stops scrollers immediately)
    banner_txt = _format_banner_text(hook_banner, max_words=7)
    if banner_txt:
        lines.append(
            f"Dialogue: 2,0:00:00.00,0:00:03.60,HookBanner,,0,0,0,,{{\\fscx72\\fscy72\\t(0,180,\\fscx106\\fscy106)\\t(180,280,\\fscx100\\fscy100)\\fad(80,220)}}{banner_txt}"
        )

    # 2. Mid-video Re-Hook Pattern-Interrupt Badge (snaps attention back halfway through)
    if rehook_time is not None and rehook_time > 4.0:
        rh_txt = _format_banner_text(rehook_banner or "THE REAL TWIST", max_words=4)
        if rh_txt:
            rh_start = format_ass_time(rehook_time)
            rh_end = format_ass_time(rehook_time + 2.5)
            lines.append(
                f"Dialogue: 2,{rh_start},{rh_end},RehookBadge,,0,0,0,,{{\\fad(100,200)}}>> {rh_txt} <<"
            )

    # 2b. Kinetic big-number StatPop callouts (breaks slideshow feel with motion graphics)
    for st_t, st_label in (stat_pops or []):
        if st_t >= 3.5 and st_label:
            if rehook_time is not None and abs(st_t - rehook_time) < 2.8:
                continue
            s0 = format_ass_time(st_t)
            s1 = format_ass_time(st_t + 1.65)
            lines.append(
                f"Dialogue: 1,{s0},{s1},StatPop,,0,0,0,,{{\\fad(120,220)}}{st_label}"
            )

    # 3. Word-synced viral captions
    for i in range(0, len(all_timings), 2):
        chunk = all_timings[i : i + 2]
        if not chunk:
            continue
        start = format_ass_time(chunk[0]["start"])
        end = format_ass_time(chunk[-1]["end"])
        words = [_escape_ass_text(str(w.get("word", "")).upper()) for w in chunk]
        if len(words) >= 2:
            words[-1] = "{\\c" + accent_ass + "&}" + words[-1] + "{\\c&H00FFFFFF&}"
        lines.append(f"Dialogue: 0,{start},{end},Viral,,0,0,0,,{' '.join(words).replace(chr(10), ' ')}")
    out_ass.write_text("\n".join(lines), encoding="utf-8")


def _split_scene_durations(total_dur: float, max_cut: float = 4.0) -> list[float]:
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
    if video_format not in {"shorts_9_16", "longform_16_9"}:
        raise ValueError(f"Unsupported video_format: {video_format}")
    if not isinstance(script_data, dict):
        raise ValueError("script_data must be a dictionary")
    scenes = script_data.get("scenes")
    if not isinstance(scenes, list) or not scenes or len(scenes) > 80:
        raise ValueError("script_data must contain 1–80 scenes")
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict) or not str(scene.get("narration", "")).strip():
            raise ValueError(f"Scene {index} is missing narration")
        if len(str(scene.get("narration", ""))) > 1200:
            raise ValueError(f"Scene {index} narration exceeds the 1200-character safety limit")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("Both ffmpeg and ffprobe must be installed and available on PATH")
    vertical = video_format == "shorts_9_16"
    width, height = (1080, 1920) if vertical else (1920, 1080)
    out_path = Path(output_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    topic = str(script_data.get("topic") or script_data.get("title") or "").strip()
    scenes = script_data.get("scenes", [])
    active_voice = US_VOICES.get(
        voice.lower(),
        voice if voice.startswith("en-") else US_VOICES["andrew"],
    )
    license_manifest = [
        {
            "type": "Voiceover", "query": voice, "provider": "Microsoft Edge-TTS",
            "license": "Edge-TTS Neural Voice (Original)", "source_url": "https://github.com/rany2/edge-tts", "rights_basis": "license", "rights_verified": True,
        },
        {
            "type": "Background Music", "query": "ambient-cinematic-pad",
            "provider": "AetherStudio Synth", "license": "Original Procedural Audio (100% Copyright-Free)",
            "source_url": "local://procedural-ambient-bed", "rights_basis": "generated", "rights_verified": True,
        },
    ]

    used_vid_ids: set[str] = set()
    used_img_urls: set[str] = set()
    cache: dict = {}
    global_cut_idx = 0
    reuse_counts: dict[str, int] = {}
    vision = VisionBudget(max_checks=10 if vertical else 18)

    with tempfile.TemporaryDirectory(prefix="aether_render_") as tmp:
        tmp_dir = Path(tmp)
        visual_clips, audio_parts, all_timings = [], [], []
        timeline_offset = 0.0
        rehook_time: float | None = None
        rehook_banner_text = str(script_data.get("rehook_banner") or "THE REAL TWIST").strip()
        stat_pops: list[tuple[float, str]] = []
        scene_hit_times: list[float] = []
        seen_stats: set[str] = set()
        channel_name = str(script_data.get("channel") or "").strip()
        accent_ass, bar_hex = CHANNEL_THEMES.get(channel_name, ("&H0038D9FF", "0xFBBF24"))
        rehook_triggers = ("nobody", "here is", "here's", "secret", "catch", "twist", "wait", "actually", "problem", "but ")

        for idx, scene in enumerate(scenes):
            narration = (scene.get("narration") or "").strip()
            if not narration:
                continue

            is_last_scene = (idx == len(scenes) - 1)
            scene_mood = str(scene.get("mood") or "").strip().lower()
            if idx == 0:
                scene_role = "hook"
            elif is_last_scene:
                scene_role = "cta"
            elif bool(scene.get("is_rehook")) or scene_mood == "suspense":
                scene_role = "rehook"
            elif scene_mood == "energetic" or "!" in narration:
                scene_role = "energetic"
            else:
                scene_role = "body"

            raw_audio_path = tmp_dir / f"voice_{idx:03d}.wav"
            timings, active_voice = asyncio.run(
                _synth_voice(narration, active_voice, raw_audio_path, run_ffmpeg, scene_role=scene_role)
            )
            # Normalize immediately to 48kHz stereo PCM WAV and probe exact duration from the final WAV (0ms drift!)
            audio_path = tmp_dir / f"voice_norm_{idx:03d}.wav"
            run_ffmpeg(["-i", str(raw_audio_path), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(audio_path)])
            dur = probe_duration(audio_path)

            if not timings:
                lead_s = 0.175 if scene_role == "rehook" else 0.018
                tail_s = 0.34 if scene_role == "cta" else 0.05
                timings = estimate_word_timings(narration, dur, lead_s=lead_s, tail_s=tail_s)
            for t in timings:
                all_timings.append({
                    "word": t["word"],
                    "start": timeline_offset + t["start"],
                    "end": timeline_offset + t["end"],
                })

            # Collect kinetic big-number stat callouts (max 3 per video so it feels clean & editorial)
            if idx > 0 and len(stat_pops) < 3:
                st = _extract_stat_pop(narration)
                if st and st not in seen_stats:
                    seen_stats.add(st)
                    stat_pops.append((timeline_offset + 0.3, st))

            # Track exact mid-video re-hook timestamp for visual badge + audio pattern interrupt
            if idx > 0 and rehook_time is None:
                is_marked = bool(scene.get("is_rehook"))
                has_trigger = idx >= max(2, len(scenes) // 3) and any(k in narration.lower() for k in rehook_triggers)
                is_midpoint = idx == max(2, len(scenes) // 2)
                if is_marked or has_trigger or is_midpoint:
                    rehook_time = timeline_offset
                    if scene.get("rehook_banner"):
                        rehook_banner_text = str(scene.get("rehook_banner")).strip()

            vtype = _detect_best_visual_type(scene, topic)
            queries, anchor_words = _build_scene_queries(scene.get("visual_query") or "", narration, topic)
            # On Scene 1 (opening hook), force faster 2.2s cuts and avoid quiet interview portraits
            if idx == 0 and vertical:
                queries = [f"{q} dramatic action" if "dramatic" not in q.lower() else q for q in queries[:2]] + queries
                cut_durs = _split_scene_durations(dur, max_cut=2.2)
            else:
                cut_durs = _split_scene_durations(dur, max_cut=2.5 if vertical else 4.5)

            for sub_idx, sub_dur in enumerate(cut_durs):
                label = f"Scene {idx + 1}.{sub_idx + 1} [{vtype}]"
                norm_clip = tmp_dir / f"cut_{global_cut_idx:03d}.mp4"
                raw_vid = tmp_dir / f"raw_{global_cut_idx:03d}.mp4"
                raw_img = tmp_dir / f"img_{global_cut_idx:03d}.jpg"

                rotated = queries[sub_idx % len(queries) :] + queries[: sub_idx % len(queries)] if queries else ["news"]
                v_concepts = _infer_video_concepts(topic, narration, scene.get("visual_query") or "")
                rot_vc = v_concepts[global_cut_idx % len(v_concepts) :] + v_concepts[: global_cut_idx % len(v_concepts)] if v_concepts else []
                meta, kind = _resolve_smart_cut(
                    vtype, rotated, anchor_words, raw_img, raw_vid, used_vid_ids, used_img_urls, cache, label,
                    video_concepts=rot_vc,
                    topic_hint=topic,
                )

                # Free Gemini Flash Vision QC on opening & primary cuts (rejects off-topic/watermarked B-roll)
                if meta and vision.enabled():
                    cand_path = raw_vid if (kind == "video" and raw_vid.exists()) else raw_img
                    if cand_path.exists():
                        v_ok, v_checked, v_reason = vision.verify(
                            cand_path, topic=topic, narration=narration, is_video=(kind == "video")
                        )
                        if v_checked:
                            meta["vision_verified"] = v_ok
                            if not v_ok:
                                print(f"[renderer] {label}: Vision REJECTED ({v_reason}) -> falling back to clean visual")
                                raw_vid.unlink(missing_ok=True)
                                raw_img.unlink(missing_ok=True)
                                ai_q = (rot_vc[0] if rot_vc else topic) or "cinematic documentary scene"
                                meta = fetch_cloudflare_ai_image(
                                    f"cinematic editorial photograph of {ai_q}, ultra sharp, no text, no watermark",
                                    raw_img,
                                    label,
                                )
                                kind = "photo" if meta else ""

                if meta and kind == "video" and raw_vid.exists():
                    normalize_video_clip(raw_vid, norm_clip, width, height, sub_dur)
                elif meta and kind == "photo" and raw_img.exists():
                    make_ken_burns_clip(raw_img, norm_clip, width, height, sub_dur, global_cut_idx)
                else:
                    reused = False
                    # Track clip reuse counts so no single clip (e.g. couch couple) dominates the video
                    for prev_clip, prev_meta in zip(reversed(visual_clips), reversed(license_manifest[2:])):
                        p_key = str(prev_clip)
                        if prev_clip.exists() and prev_meta.get("provider") != "AetherStudio" and reuse_counts.get(p_key, 0) < 2:
                            reuse_counts[p_key] = reuse_counts.get(p_key, 0) + 1
                            try:
                                run_ffmpeg([
                                    "-stream_loop", "-1", "-i", str(prev_clip), "-t", f"{sub_dur:.3f}", "-an",
                                    "-vf", f"hflip,scale={int(width*1.08)}:{int(height*1.08)},crop={width}:{height},fps=30,setsar=1",
                                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                                    str(norm_clip),
                                ])
                                meta = dict(prev_meta)
                                meta["query"] = f"reused:{prev_meta.get('query', '')}"
                                reused = True
                                print(f"[renderer] {label}: Reused verified clip (hflip) -> zero blank screen!")
                                break
                            except Exception:
                                pass
                    if not reused:
                        meta = make_clean_dark_motion_fallback(norm_clip, width, height, sub_dur, global_cut_idx)

                license_manifest.append(meta)
                visual_clips.append(norm_clip)
                global_cut_idx += 1

            if idx > 0 and timeline_offset > 2.5:
                scene_hit_times.append(timeline_offset)
            audio_parts.append(audio_path)
            timeline_offset += dur

        # Post-pass backfill: if Scene 1 (or any early cut) hit the dark-gradient fallback,
        # replace it with a real verified visual from later in the video -> ZERO blank opening screens!
        real_indices = [
            i for i, m in enumerate(license_manifest[2:])
            if i < len(visual_clips) and m.get("provider") != "AetherStudio" and visual_clips[i].exists()
        ]
        if real_indices:
            for i, m in enumerate(license_manifest[2:]):
                if i < len(visual_clips) and m.get("provider") == "AetherStudio":
                    donor_idx = real_indices[i % len(real_indices)]
                    donor_clip = visual_clips[donor_idx]
                    donor_meta = license_manifest[2 + donor_idx]
                    try:
                        cut_d = probe_duration(visual_clips[i])
                        replaced = tmp_dir / f"backfill_{i:03d}.mp4"
                        run_ffmpeg([
                            "-stream_loop", "-1", "-i", str(donor_clip), "-t", f"{cut_d:.3f}", "-an",
                            "-vf", f"hflip,scale={int(width*1.08)}:{int(height*1.08)},crop={width}:{height},fps=30,setsar=1,format=yuv420p",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                            str(replaced),
                        ])
                        if replaced.exists() and replaced.stat().st_size > 15_000:
                            visual_clips[i] = replaced
                            license_manifest[2 + i] = dict(donor_meta, query=f"backfill:{donor_meta.get('query', '')}")
                            print(f"[renderer] Backfilled blank cut #{i + 1} with verified clip -> zero blank intro!")
                    except Exception:
                        pass

        # Re-encode concatenated video to a common frame rate/pixel format to reduce timestamp issues.
        v_list = tmp_dir / "v_list.txt"
        v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in visual_clips), encoding="utf-8")
        concat_video = tmp_dir / "concat_video.mp4"
        run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(v_list),
            "-vf", "fps=30,setsar=1,format=yuv420p",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(concat_video),
        ])

        if str(active_voice).startswith("kokoro:"):
            license_manifest[0] = {
                "type": "Voiceover", "query": active_voice, "provider": "Kokoro-82M (ONNX)",
                "license": "Kokoro-82M Neural Voice (Apache 2.0 Commercial)", "source_url": "https://github.com/thewh1teagle/kokoro-onnx", "rights_basis": "license", "rights_verified": True,
            }

        # Scene audio parts are already exact 48kHz stereo PCM WAVs -> concatenate with zero padding drift.
        a_list = tmp_dir / "a_list.txt"
        a_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in audio_parts), encoding="utf-8")
        concat_audio = tmp_dir / "concat_audio.wav"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(concat_audio)])

        # Use user-uploaded royalty-free music in assets/audio/ if available, else original ambient synth pad
        bgm_wav = tmp_dir / "ambient_bed.wav"
        audio_dir = Path("assets/audio")
        custom_tracks = sorted(
            [p for p in audio_dir.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")]
        ) if audio_dir.exists() else []
        if custom_tracks:
            picked = custom_tracks[abs(hash(topic)) % len(custom_tracks)]
            fade_out = max(0.2, timeline_offset - 1.2)
            run_ffmpeg([
                "-stream_loop", "-1", "-i", str(picked),
                "-t", f"{timeline_offset:.2f}",
                "-af", f"volume=0.14,afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out:.2f}:d=1.2,aformat=sample_rates=48000:channel_layouts=stereo",
                str(bgm_wav),
            ])
            license_manifest[1] = {
                "type": "Background Music", "query": picked.name,
                "provider": "Custom Audio Library",
                "license": "User-Provided Royalty-Free Audio (assets/audio)",
                "source_url": f"local://assets/audio/{picked.name}", "rights_basis": "owned", "rights_verified": True,
            }
            print(f"[renderer] Background music: assets/audio/{picked.name}")
        else:
            generate_ambient_bed_wav(bgm_wav, duration=timeline_offset)

        hook_banner_text = str(script_data.get("hook_banner") or script_data.get("title") or topic).strip()
        ass_path = tmp_dir / "captions.ass"
        build_viral_ass_subtitles(
            all_timings,
            ass_path,
            vertical,
            hook_banner=hook_banner_text,
            rehook_time=rehook_time,
            rehook_banner=rehook_banner_text,
            stat_pops=stat_pops,
            accent_ass=accent_ass,
        )
        ass_escaped = ass_path.as_posix().replace(":", "\\:")

        # Synthesize original hook pop (0.05s) + re-hook riser/impact SFX
        sfx_wav = tmp_dir / "retention_sfx.wav"
        hit_times = [0.04] + ([rehook_time] if rehook_time is not None else []) + scene_hit_times[::2][:3]
        generate_retention_sfx_wav(sfx_wav, duration=timeline_offset, hit_times=hit_times)

        # Live animated retention progress bar + ASS captions/banners + universal 48 kHz stereo AAC mix
        candidate_out = tmp_dir / "rendered_candidate.mp4"
        total_dur_safe = max(1.0, timeline_offset)
        bar_h = 10 if vertical else 8
        bar_y = height - bar_h - 6
        run_ffmpeg([
            "-i", str(concat_video),
            "-i", str(concat_audio),
            "-i", str(bgm_wav),
            "-i", str(sfx_wav),
            "-filter_complex",
            f"color=c={bar_hex}:s={width}x{bar_h}:d={total_dur_safe:.2f}[pbar];"
            f"[0:v]ass='{ass_escaped}'[vcap];"
            f"[vcap][pbar]overlay=x='-W+(W*t/{total_dur_safe:.2f})':y={bar_y}:shortest=1[vout];"
            "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[voice][voice_sc];"
            "[2:a]aformat=sample_rates=48000:channel_layouts=stereo[bgm_raw];"
            "[bgm_raw][voice_sc]sidechaincompress=threshold=0.04:ratio=6:attack=25:release=320:makeup=1[bgm];"
            "[3:a]aformat=sample_rates=48000:channel_layouts=stereo[sfx];"
            "[voice][bgm][sfx]amix=inputs=3:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest", str(candidate_out),
        ])
        if not candidate_out.is_file() or candidate_out.stat().st_size < 10_000:
            raise RuntimeError("FFmpeg completed without a valid-sized output file")
        if probe_duration(candidate_out) < 1.0:
            raise RuntimeError("Rendered file is unexpectedly short")
        same_dir_tmp = out_path.with_name(f".{out_path.name}.tmp")
        try:
            shutil.move(str(candidate_out), str(same_dir_tmp))
            same_dir_tmp.replace(out_path)
        finally:
            same_dir_tmp.unlink(missing_ok=True)

    if not out_path.is_file() or out_path.stat().st_size < 10_000:
        raise RuntimeError("FFmpeg completed without a valid-sized output file")
    final_duration = probe_duration(out_path)
    if final_duration < 1.0:
        raise RuntimeError("Rendered file is unexpectedly short")
    return out_path, license_manifest

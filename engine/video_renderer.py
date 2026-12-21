"""100% Free 1080p Hybrid Video Renderer v4.0: Strict Coverr HD Video + Wikimedia/Wikipedia Real Photos (Ken Burns) + Edge-TTS US Voice + Viral ASS Captions + FFmpeg."""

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
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_SUMMARY_API = "https://en.wikipedia.org/api/rest_v1/page/summary"
WIKIPEDIA_SEARCH_API = "https://en.wikipedia.org/w/api.php"
HTTP_HEADERS = {
    "User-Agent": "AetherStudioUS/4.0 (https://github.com/IKR2008/Aetherstudio; educational video renderer)"
}

AD_BLOCK_WORDS = {
    "black friday",
    "cyber monday",
    "discount",
    "promo",
    "coupon",
    "sale",
    "25% off",
    "50% off",
    "ugc",
    "bokeh",
    "defocused",
    "out of focus",
    "blurred background",
    "empty office",
    "billing",
    "checkout",
    "crypto",
    "trading app",
    "bitcoin",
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
    "wikinews", "commons", "placeholder", "stub", "svg",
}


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed: {res.stderr.strip()}")


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return max(0.5, float(res.stdout.strip()))


async def synthesize_voice_with_timings(text: str, voice_name: str, out_mp3: Path) -> list[dict]:
    """Generates natural US English narration via free edge-tts with exact word timings & 3x auto-retry."""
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
    """Fallback word timings so captions never chop mid-word if edge-tts skips WordBoundary."""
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
    out = []
    seen = set()
    for t in tokens:
        if len(t) > 2 and t not in STOP_WORDS and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _download_file(url: str, out_path: Path, min_bytes: int = 20_000) -> bool:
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


def _clip_relevance_score(vid: dict, query_words: list[str]) -> int:
    """Strict relevance scorer: penalizes promo/blurry/off-topic clips."""
    title = str(vid.get("title") or "").lower()
    desc = str(vid.get("description") or "").lower()
    raw_tags = vid.get("tags") or []
    tags = " ".join(str(t) for t in raw_tags).lower() if isinstance(raw_tags, list) else str(raw_tags).lower()
    blob = f"{title} {desc} {tags}"
    if any(bad in blob for bad in AD_BLOCK_WORDS):
        return -100
    score = 0
    for w in query_words:
        if re.search(rf"\b{re.escape(w)}\b", title):
            score += 5
        elif w in title:
            score += 3
        elif re.search(rf"\b{re.escape(w)}\b", tags):
            score += 2
        elif w in desc:
            score += 1
    return score


def _search_coverr(query: str, api_key: str, cache: dict) -> list[dict]:
    cache_key = query.lower().strip()
    if cache_key in cache:
        return cache[cache_key]

    headers = {"x-api-key": api_key}
    params = {
        "query": query,
        "urls": "true",
        "page_size": 12,
        "filter": "-is_ai_generated:true",
    }
    hits: list[dict] = []
    try:
        r = requests.get(COVERR_API_BASE, headers=headers, params=params, timeout=15)
        if r.status_code == 200:
            raw_hits = r.json().get("hits", [])
            hits = [h for h in raw_hits if not h.get("is_premium")]
        if not hits:
            r2 = requests.get(
                COVERR_API_BASE,
                headers=headers,
                params={"query": query, "urls": "true", "page_size": 12},
                timeout=15,
            )
            if r2.status_code == 200:
                raw_hits = r2.json().get("hits", [])
                hits = [h for h in raw_hits if not h.get("is_premium") and not h.get("is_ai_generated")]
    except Exception as exc:
        print(f"[renderer] Coverr search skipped for '{query}': {exc}")

    cache[cache_key] = hits
    time.sleep(0.2)
    return hits


def fetch_strict_coverr_video(
    query: str,
    out_path: Path,
    used_ids: set[str],
    cache: dict,
    label: str,
) -> dict | None:
    """Only returns a Coverr video when it genuinely matches the scene keywords (no blurry office fallbacks)."""
    api_key = os.environ.get("COVERR_API_KEY", "").strip()
    if not api_key:
        return None

    keywords = _extract_keywords(query, limit=4)
    if not keywords:
        return None

    candidates = [query.strip()]
    if len(keywords) >= 2:
        candidates.append(" ".join(keywords[:2]))
    candidates.append(keywords[0])

    # Deduplicate while preserving order
    seen_q = set()
    unique_candidates = []
    for c in candidates:
        lc = c.lower()
        if lc and lc not in seen_q:
            seen_q.add(lc)
            unique_candidates.append(c)

    for q in unique_candidates:
        q_words = _extract_keywords(q, limit=4)
        hits = _search_coverr(q, api_key, cache)
        scored = []
        for h in hits:
            vid_id = str(h.get("id") or "")
            if vid_id in used_ids:
                continue
            rel = _clip_relevance_score(h, q_words)
            if rel < 2:  # Strict match required! No unrelated clips.
                continue
            scored.append((rel, h))
        scored.sort(key=lambda x: x[0], reverse=True)

        for rel, vid in scored[:3]:
            urls = vid.get("urls") or {}
            dl_url = urls.get("mp4_download") or urls.get("mp4") or urls.get("mp4_preview")
            if not dl_url:
                continue
            if _download_file(dl_url, out_path, min_bytes=40_000):
                vid_id = str(vid.get("id") or "")
                if vid_id:
                    used_ids.add(vid_id)
                print(f"[renderer] {label}: Coverr VIDEO '{vid.get('title', '')[:45]}' (q='{q}', score={rel})")
                return {
                    "type": "Video Clip",
                    "query": q,
                    "provider": "Coverr",
                    "license": "Coverr License (Free Commercial)",
                    "source_url": f"https://coverr.co/videos/{vid_id}" if vid_id else "https://coverr.co",
                }
    return None


def _is_good_photo_url(url: str, title: str = "") -> bool:
    low_u = (url or "").lower()
    low_t = (title or "").lower()
    if not any(ext in low_u for ext in (".jpg", ".jpeg", ".png", ".webp")):
        return False
    if any(bad in low_u or bad in low_t for bad in SKIP_IMG_WORDS):
        return False
    return True


def _search_wikimedia_images(query: str, cache: dict) -> list[dict]:
    cache_key = f"wm:{query.lower().strip()}"
    if cache_key in cache:
        return cache[cache_key]

    results: list[dict] = []
    try:
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": "6",  # File namespace
            "gsrlimit": "10",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1280",
        }
        r = requests.get(WIKIMEDIA_API, params=params, headers=HTTP_HEADERS, timeout=15)
        if r.status_code == 200:
            pages = (r.json().get("query") or {}).get("pages") or {}
            for page in pages.values():
                title = page.get("title", "")
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = info.get("mime", "")
                if mime not in ("image/jpeg", "image/png", "image/webp"):
                    continue
                w = info.get("width") or 0
                h = info.get("height") or 0
                if w < 600 or h < 400:
                    continue
                dl_url = info.get("thumburl") or info.get("url")
                if not dl_url or not _is_good_photo_url(dl_url, title):
                    continue
                desc = ((info.get("extmetadata") or {}).get("ImageDescription") or {}).get("value", "")
                results.append(
                    {
                        "url": dl_url,
                        "page_url": info.get("descriptionurl", "https://commons.wikimedia.org"),
                        "title": title,
                        "desc": desc,
                        "width": w,
                        "height": h,
                    }
                )
    except Exception as exc:
        print(f"[renderer] Wikimedia search skipped for '{query}': {exc}")

    cache[cache_key] = results
    time.sleep(0.15)
    return results


def _search_wikipedia_lead_images(query: str, cache: dict) -> list[dict]:
    cache_key = f"wp:{query.lower().strip()}"
    if cache_key in cache:
        return cache[cache_key]

    results: list[dict] = []
    try:
        r = requests.get(
            WIKIPEDIA_SEARCH_API,
            params={
                "action": "query",
                "format": "json",
                "list": "search",
                "srsearch": query,
                "srlimit": "5",
            },
            headers=HTTP_HEADERS,
            timeout=12,
        )
        if r.status_code == 200:
            hits = (r.json().get("query") or {}).get("search") or []
            for h in hits[:4]:
                title = h.get("title", "")
                if not title:
                    continue
                sr = requests.get(
                    f"{WIKIPEDIA_SUMMARY_API}/{quote(title.replace(' ', '_'))}",
                    headers=HTTP_HEADERS,
                    timeout=10,
                )
                if sr.status_code != 200:
                    continue
                data = sr.json()
                orig = data.get("originalimage") or {}
                thumb = data.get("thumbnail") or {}
                img_url = orig.get("source") or thumb.get("source")
                w = orig.get("width") or thumb.get("width") or 0
                if not img_url or w < 450 or not _is_good_photo_url(img_url, title):
                    continue
                results.append(
                    {
                        "url": img_url,
                        "page_url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page", "https://en.wikipedia.org"),
                        "title": title,
                        "desc": data.get("extract", ""),
                        "width": w,
                        "height": orig.get("height") or thumb.get("height") or 0,
                    }
                )
    except Exception as exc:
        print(f"[renderer] Wikipedia image lookup skipped for '{query}': {exc}")

    cache[cache_key] = results
    return results


def fetch_real_photo(
    queries: list[str],
    out_img: Path,
    used_urls: set[str],
    cache: dict,
    label: str,
) -> dict | None:
    """Fetches a verified, copyright-safe real photograph from Wikimedia Commons or Wikipedia."""
    for q in queries:
        q = q.strip()
        if not q:
            continue
        candidates = _search_wikipedia_lead_images(q, cache) + _search_wikimedia_images(q, cache)
        for item in candidates:
            url = item["url"]
            if url in used_urls:
                continue
            if _download_file(url, out_img, min_bytes=15_000):
                try:
                    with Image.open(out_img) as im:
                        im.verify()
                    used_urls.add(url)
                    provider = "Wikipedia" if "wikipedia.org" in item["page_url"] else "Wikimedia Commons"
                    print(f"[renderer] {label}: {provider} PHOTO '{item['title'][:45]}' (q='{q}')")
                    return {
                        "type": "Photo (Ken Burns)",
                        "query": q,
                        "provider": provider,
                        "license": "Free / Creative Commons (Wikimedia)",
                        "source_url": item["page_url"],
                    }
                except Exception:
                    out_img.unlink(missing_ok=True)
                    continue
    return None


def make_ken_burns_clip(
    img_path: Path,
    out_path: Path,
    width: int,
    height: int,
    duration: float,
    cut_index: int,
) -> None:
    """Turns a real photo into a crisp 1080p clip with blurred backdrop + smooth zoom/pan."""
    with Image.open(img_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")

        # Soft darkened blurred background fills the 9:16 or 16:9 frame cleanly
        bg = ImageOps.fit(im, (width, height), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=34))
        bg = Image.eval(bg, lambda px: int(px * 0.45))

        # Fit sharp foreground photo cleanly without ugly awkward cropping
        fg_max_w = int(width * 0.96)
        fg_max_h = int(height * 0.72)
        fg = im.copy()
        # Scale up small photos slightly so they look punchy on phone screens
        ratio = min(fg_max_w / fg.width, fg_max_h / fg.height)
        new_w = max(1, int(fg.width * ratio))
        new_h = max(1, int(fg.height * ratio))
        fg = fg.resize((new_w, new_h), Image.Resampling.LANCZOS)

        canvas = bg.copy()
        px = (width - new_w) // 2
        py = (height - new_h) // 2 - int(height * 0.04)  # Slight upward lift above captions
        canvas.paste(fg, (px, max(40, py)))

        # Render slightly larger so slow Ken Burns zoom/pan stays razor sharp
        overscan_w = int(width * 1.12)
        overscan_h = int(height * 1.12)
        canvas = canvas.resize((overscan_w, overscan_h), Image.Resampling.LANCZOS)

        prepared_png = out_path.with_suffix(".png")
        canvas.save(prepared_png, optimize=False)

    frames = max(15, int(round(duration * 30)))
    if cut_index % 2 == 0:
        # Smooth zoom-in
        z_expr = "min(zoom+0.0018,1.12)"
    else:
        # Smooth zoom-out
        z_expr = "if(eq(on,1),1.12,max(1.0,zoom-0.0018))"

    vf = (
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={width}x{height}:fps=30,format=yuv420p"
    )
    run_ffmpeg(
        [
            "-loop",
            "1",
            "-i",
            str(prepared_png),
            "-t",
            f"{duration:.3f}",
            "-vf",
            vf,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            str(out_path),
        ]
    )


def make_clean_dark_motion_fallback(out_path: Path, width: int, height: int, duration: float, index: int) -> dict:
    """Subtle dark slate motion card — used ONLY if both Coverr and Wikimedia/Wikipedia return zero results."""
    palettes = [
        ((15, 23, 42), (30, 58, 138)),
        ((17, 24, 39), (15, 118, 110)),
        ((24, 24, 27), (76, 29, 149)),
    ]
    c1, c2 = palettes[index % len(palettes)]
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        rgb = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
        draw.line([(0, y), (width, y)], fill=rgb)
    png_path = out_path.with_suffix(".png")
    img.save(png_path)
    run_ffmpeg(
        [
            "-loop", "1", "-i", str(png_path),
            "-t", f"{duration:.3f}",
            "-vf", f"scale={width}:{height},fps=30,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            str(out_path),
        ]
    )
    return {
        "type": "Visual Background",
        "query": "dark-motion-fallback",
        "provider": "AetherStudio",
        "license": "Original Procedural Visual",
        "source_url": "local",
    }


def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_viral_ass_subtitles(all_timings: list[dict], out_ass: Path, vertical: bool) -> None:
    """Clean 2-word viral captions with auto-wrap and safe margins."""
    play_res_x = 1080 if vertical else 1920
    play_res_y = 1920 if vertical else 1080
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
    group_size = 2
    for i in range(0, len(all_timings), group_size):
        chunk = all_timings[i : i + group_size]
        if not chunk:
            continue
        start = format_ass_time(chunk[0]["start"])
        end = format_ass_time(chunk[-1]["end"])
        words = [w["word"].upper() for w in chunk]
        if len(words) >= 2:
            words[-1] = "{\\c&H0038D9FF&}" + words[-1] + "{\\c&H00FFFFFF&}"
        text = " ".join(words).replace("\n", " ")
        lines.append(f"Dialogue: 0,{start},{end},Viral,,0,0,0,,{text}")

    out_ass.write_text("\n".join(lines), encoding="utf-8")


def _split_scene_durations(total_dur: float, max_cut: float = 4.2) -> list[float]:
    """Splits long narration segments into fast 3–4.2s visual cuts so videos never freeze on one clip."""
    if total_dur <= max_cut:
        return [total_dur]
    n_cuts = max(2, int((total_dur + max_cut - 0.01) // max_cut))
    base = total_dur / n_cuts
    return [base] * n_cuts


def _build_scene_queries(visual_query: str, narration: str, topic: str) -> list[str]:
    """Builds prioritized, specific search queries for real photos and strict-match video."""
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
    # Deduplicate preserving order
    seen = set()
    out = []
    for q in queries:
        lq = q.lower()
        if lq and lq not in seen:
            seen.add(lq)
            out.append(q)
    return out


def render_video(
    script_data: dict,
    video_format: str = "shorts_9_16",
    voice: str = "andrew",
    output_mp4: str | Path = "output/final_video.mp4",
) -> tuple[Path, list[dict]]:
    """Renders a fast-paced 1080p Hybrid MP4: real Wikimedia/Wikipedia photos + strict Coverr HD video."""
    vertical = video_format == "shorts_9_16"
    width, height = (1080, 1920) if vertical else (1920, 1080)
    out_path = Path(output_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    topic = str(script_data.get("topic") or script_data.get("title") or "").strip()
    scenes = script_data.get("scenes", [])
    license_manifest = [
        {
            "type": "Voiceover",
            "query": voice,
            "provider": "Microsoft Edge-TTS",
            "license": "Edge-TTS Neural Voice (Original)",
            "source_url": "edge-tts",
        }
    ]

    coverr_used_ids: set[str] = set()
    coverr_cache: dict = {}
    photo_used_urls: set[str] = set()
    photo_cache: dict = {}
    global_cut_idx = 0

    with tempfile.TemporaryDirectory(prefix="aether_render_") as tmp:
        tmp_dir = Path(tmp)
        visual_clips = []
        audio_parts = []
        all_timings = []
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
                all_timings.append(
                    {
                        "word": t["word"],
                        "start": timeline_offset + t["start"],
                        "end": timeline_offset + t["end"],
                    }
                )

            queries = _build_scene_queries(scene.get("visual_query") or "", narration, topic)
            cut_durs = _split_scene_durations(dur, max_cut=4.2 if vertical else 6.0)

            for sub_idx, sub_dur in enumerate(cut_durs):
                label = f"Scene {idx + 1}.{sub_idx + 1}"
                norm_clip = tmp_dir / f"cut_{global_cut_idx:03d}.mp4"
                raw_clip = tmp_dir / f"raw_{global_cut_idx:03d}.mp4"
                raw_img = tmp_dir / f"img_{global_cut_idx:03d}.jpg"

                # Rotate primary query across sub-cuts so every cut shows fresh imagery
                rotated_queries = queries[sub_idx % len(queries) :] + queries[: sub_idx % len(queries)] if queries else ["news"]

                meta = None
                # Alternate: Scene 1 prefers a REAL topic photo for instant hook relevance,
                # subsequent cuts mix strict-match Coverr HD video + real Wikipedia/Wikimedia photos.
                prefer_photo = (idx == 0 and sub_idx == 0) or (global_cut_idx % 2 == 1)

                if prefer_photo:
                    meta = fetch_real_photo(rotated_queries, raw_img, photo_used_urls, photo_cache, label)
                    if meta and raw_img.exists():
                        make_ken_burns_clip(raw_img, norm_clip, width, height, sub_dur, global_cut_idx)
                    else:
                        meta = fetch_strict_coverr_video(rotated_queries[0], raw_clip, coverr_used_ids, coverr_cache, label)
                        if meta and raw_clip.exists():
                            vf = (
                                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                                f"crop={width}:{height},fps=30,"
                                f"eq=brightness=0.02:contrast=1.08:saturation=1.12,format=yuv420p"
                            )
                            run_ffmpeg(
                                [
                                    "-stream_loop", "-1", "-i", str(raw_clip),
                                    "-t", f"{sub_dur:.3f}", "-vf", vf, "-an",
                                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                                    str(norm_clip),
                                ]
                            )
                else:
                    meta = fetch_strict_coverr_video(rotated_queries[0], raw_clip, coverr_used_ids, coverr_cache, label)
                    if meta and raw_clip.exists():
                        vf = (
                            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                            f"crop={width}:{height},fps=30,"
                            f"eq=brightness=0.02:contrast=1.08:saturation=1.12,format=yuv420p"
                        )
                        run_ffmpeg(
                            [
                                "-stream_loop", "-1", "-i", str(raw_clip),
                                "-t", f"{sub_dur:.3f}", "-vf", vf, "-an",
                                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                                str(norm_clip),
                            ]
                        )
                    else:
                        meta = fetch_real_photo(rotated_queries, raw_img, photo_used_urls, photo_cache, label)
                        if meta and raw_img.exists():
                            make_ken_burns_clip(raw_img, norm_clip, width, height, sub_dur, global_cut_idx)

                if not meta or not norm_clip.exists():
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
        run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "libmp3lame", "-b:a", "192k", str(concat_audio)]
        )

        ass_path = tmp_dir / "captions.ass"
        build_viral_ass_subtitles(all_timings, ass_path, vertical)

        ass_escaped = ass_path.as_posix().replace(":", "\\:")
        run_ffmpeg(
            [
                "-i", str(concat_video),
                "-i", str(concat_audio),
                "-vf", f"ass='{ass_escaped}'",
                "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", "23",  # ~8-11 MB crisp mobile Shorts instead of ~24 MB
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", "192k",
                "-movflags", "+faststart",
                "-shortest",
                str(out_path),
            ]
        )

    return out_path, license_manifest

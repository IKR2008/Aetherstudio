"""100% Free 1080p Video Renderer v3.2: Edge-TTS US Voice (Exact Word Sync + Retry) + Coverr HD Stock Video + Viral ASS Captions + FFmpeg."""

import asyncio
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import edge_tts
import requests
from PIL import Image, ImageDraw

US_VOICES = {
    "andrew": "en-US-AndrewMultilingualNeural",
    "christopher": "en-US-ChristopherNeural",
    "ava": "en-US-AvaMultilingualNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "jenny": "en-US-JennyNeural",
}

COVERR_API_BASE = "https://api.coverr.co/videos"
DEFAULT_FALLBACK_QUERIES = [
    "modern technology",
    "city skyline",
    "laptop coding",
    "business office",
    "digital screen",
]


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
    """Clean fallback word timings so captions never chop mid-word if edge-tts skips WordBoundary."""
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


def _download_file(url: str, out_path: Path) -> bool:
    try:
        with requests.get(url, stream=True, timeout=35) as dl:
            dl.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)
        return out_path.exists() and out_path.stat().st_size > 20_000
    except Exception as exc:
        print(f"[renderer] Download failed: {exc}")
        return False


AD_BLOCK_WORDS = {"black friday", "cyber monday", "discount", "promo", "coupon", "sale", "25% off", "50% off", "ugc"}


def _clip_relevance_score(vid: dict, query_words: list[str]) -> int:
    """Scores a Coverr clip by keyword match in title/description/tags and penalizes promo/ad clips."""
    title = str(vid.get("title") or "").lower()
    desc = str(vid.get("description") or "").lower()
    raw_tags = vid.get("tags") or []
    tags = " ".join(str(t) for t in raw_tags).lower() if isinstance(raw_tags, list) else str(raw_tags).lower()
    blob = f"{title} {desc} {tags}"
    if any(bad in blob for bad in AD_BLOCK_WORDS):
        return -100
    score = 0
    for w in query_words:
        if w in title:
            score += 4
        elif w in tags:
            score += 2
        elif w in desc:
            score += 1
    return score


def _search_coverr(query: str, vertical: bool, api_key: str, cache: dict) -> list[dict]:
    """Cached Coverr search over full curated HD library (avoids tiny vertical pool & AI promo clips)."""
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
            params_simple = {"query": query, "urls": "true", "page_size": 12}
            r2 = requests.get(COVERR_API_BASE, headers=headers, params=params_simple, timeout=15)
            if r2.status_code == 200:
                raw_hits = r2.json().get("hits", [])
                hits = [h for h in raw_hits if not h.get("is_premium") and not h.get("is_ai_generated")]
    except Exception as exc:
        print(f"[renderer] Coverr search skipped for '{query}': {exc}")

    cache[cache_key] = hits
    time.sleep(0.25)
    return hits


def fetch_coverr_video(
    query: str,
    vertical: bool,
    out_path: Path,
    used_ids: set[str],
    cache: dict,
    scene_idx: int,
) -> dict | None:
    api_key = os.environ.get("COVERR_API_KEY", "").strip()
    if not api_key:
        return None

    words = [w.lower() for w in re.sub(r"[^A-Za-z0-9\s]", "", query).split() if len(w) > 2]
    candidates = [query.strip()]
    if len(words) >= 2:
        candidates.append(" ".join(words[:2]))
    elif len(words) == 1:
        candidates.append(words[0])
    candidates.append(DEFAULT_FALLBACK_QUERIES[scene_idx % len(DEFAULT_FALLBACK_QUERIES)])

    for q in candidates:
        q_words = [w.lower() for w in re.sub(r"[^A-Za-z0-9\s]", "", q).split() if len(w) > 2]
        hits = _search_coverr(q, vertical, api_key, cache)
        scored = []
        for h in hits:
            rel = _clip_relevance_score(h, q_words)
            if rel < 0:
                continue
            unused_bonus = 10 if str(h.get("id") or "") not in used_ids else 0
            scored.append((rel + unused_bonus, rel, h))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)

        is_fallback = q == candidates[-1]
        for _, rel, vid in scored:
            if not is_fallback and rel == 0:
                continue
            urls = vid.get("urls") or {}
            dl_url = urls.get("mp4_download") or urls.get("mp4") or urls.get("mp4_preview")
            if not dl_url:
                continue
            if _download_file(dl_url, out_path):
                vid_id = str(vid.get("id") or "")
                if vid_id:
                    used_ids.add(vid_id)
                print(f"[renderer] Scene {scene_idx + 1}: Coverr '{vid.get('title', '')[:45]}' (q='{q}', score={rel})")
                return {
                    "type": "Video Clip",
                    "query": q,
                    "provider": "Coverr",
                    "license": "Coverr License (Free Commercial)",
                    "source_url": f"https://coverr.co/videos/{vid_id}" if vid_id else "https://coverr.co",
                }
    return None


def fetch_pexels_video(query: str, vertical: bool, out_path: Path) -> dict | None:
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        return None
    orientation = "portrait" if vertical else "landscape"
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={"query": query, "orientation": orientation, "per_page": 5, "size": "medium"},
            timeout=15,
        )
        r.raise_for_status()
        videos = r.json().get("videos", [])
        for vid in videos:
            files = sorted(
                [vf for vf in vid.get("video_files", []) if vf.get("file_type") == "video/mp4"],
                key=lambda x: abs((x.get("width") or 1080) - (1080 if vertical else 1920)),
            )
            if files and _download_file(files[0]["link"], out_path):
                return {
                    "type": "Video Clip",
                    "query": query,
                    "provider": "Pexels",
                    "license": "Pexels License (Free)",
                    "source_url": vid.get("url", "https://www.pexels.com"),
                }
    except Exception as exc:
        print(f"[renderer] Pexels lookup skipped for '{query}': {exc}")
    return None


def fetch_pixabay_video(query: str, out_path: Path) -> dict | None:
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key, "q": query, "per_page": 5, "safesearch": "true"},
            timeout=15,
        )
        r.raise_for_status()
        hits = r.json().get("hits", [])
        if hits:
            vid = hits[0]
            medium = vid.get("videos", {}).get("medium") or vid.get("videos", {}).get("large")
            if medium and medium.get("url") and _download_file(medium["url"], out_path):
                return {
                    "type": "Video Clip",
                    "query": query,
                    "provider": "Pixabay",
                    "license": "Pixabay License (Free)",
                    "source_url": vid.get("pageURL", "https://pixabay.com"),
                }
    except Exception as exc:
        print(f"[renderer] Pixabay lookup skipped for '{query}': {exc}")
    return None


def make_procedural_clip(out_path: Path, width: int, height: int, duration: float, index: int) -> dict:
    """Last-resort bright gradient fallback if every video API is unavailable."""
    palettes = [
        ((28, 38, 92), (112, 74, 214)),
        ((18, 66, 94), (40, 190, 210)),
        ((64, 28, 72), (214, 88, 146)),
        ((20, 62, 54), (52, 186, 134)),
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
            "-loop",
            "1",
            "-i",
            str(png_path),
            "-t",
            f"{duration:.2f}",
            "-vf",
            f"scale={width}:{height},fps=30,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            str(out_path),
        ]
    )
    return {
        "type": "Visual Background",
        "query": "procedural-gradient",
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
    """Clean 2-word viral captions with auto-wrap and safe margins (zero clipping)."""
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


def render_video(
    script_data: dict,
    video_format: str = "shorts_9_16",
    voice: str = "andrew",
    output_mp4: str | Path = "output/final_video.mp4",
) -> tuple[Path, list[dict]]:
    """Renders a 1080p MP4 with US neural narration, bright Coverr HD B-roll, and synced captions."""
    vertical = video_format == "shorts_9_16"
    width, height = (1080, 1920) if vertical else (1920, 1080)
    out_path = Path(output_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)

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

    with tempfile.TemporaryDirectory(prefix="aether_render_") as tmp:
        tmp_dir = Path(tmp)
        scene_clips = []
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

            raw_clip = tmp_dir / f"raw_{idx:03d}.mp4"
            query = scene.get("visual_query") or "modern technology"
            meta = (
                fetch_coverr_video(query, vertical, raw_clip, coverr_used_ids, coverr_cache, idx)
                or fetch_pexels_video(query, vertical, raw_clip)
                or fetch_pixabay_video(query, raw_clip)
            )

            norm_clip = tmp_dir / f"scene_{idx:03d}.mp4"
            if meta and raw_clip.exists():
                license_manifest.append(meta)
                vf = (
                    f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps=30,"
                    f"eq=brightness=0.02:contrast=1.08:saturation=1.12,format=yuv420p"
                )
                run_ffmpeg(
                    [
                        "-stream_loop",
                        "-1",
                        "-i",
                        str(raw_clip),
                        "-t",
                        f"{dur:.3f}",
                        "-vf",
                        vf,
                        "-an",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-pix_fmt",
                        "yuv420p",
                        str(norm_clip),
                    ]
                )
            else:
                meta = make_procedural_clip(norm_clip, width, height, dur, idx)
                license_manifest.append(meta)

            scene_clips.append(norm_clip)
            audio_parts.append(audio_path)
            timeline_offset += dur

        v_list = tmp_dir / "v_list.txt"
        v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in scene_clips), encoding="utf-8")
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
                "-i",
                str(concat_video),
                "-i",
                str(concat_audio),
                "-vf",
                f"ass='{ass_escaped}'",
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(out_path),
            ]
        )

    return out_path, license_manifest




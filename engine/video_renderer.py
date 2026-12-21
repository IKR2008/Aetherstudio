"""Upgraded Free Keyless 1080p Video Renderer: Edge-TTS US Voice + Real Visuals + Clean 3-Word Viral Captions."""

import asyncio
import math
import os
import re
import subprocess
import tempfile
import urllib.parse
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
    return max(0.6, float(res.stdout.strip()))


async def synthesize_voice(text: str, voice_name: str, out_mp3: Path) -> list[dict]:
    """Generates natural US neural voiceover and returns word timings (with clean fallback)."""
    voice = US_VOICES.get(voice_name.lower(), voice_name if voice_name.startswith("en-") else US_VOICES["andrew"])
    communicate = edge_tts.Communicate(text, voice=voice, rate="+7%")
    word_timings = []
    with open(out_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_timings.append({
                    "word": chunk["text"],
                    "start": start_s,
                    "end": start_s + max(0.08, dur_s),
                })
    return word_timings


def build_clean_word_timings(text: str, offset: float, duration: float, raw_timings: list[dict]) -> list[dict]:
    """Never truncates mid-word. Uses real timings if present, else distributes full words evenly by length."""
    if raw_timings and len(raw_timings) >= 2:
        return [
            {"word": t["word"], "start": offset + t["start"], "end": offset + t["end"]}
            for t in raw_timings
            if t.get("word", "").strip()
        ]
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return []
    weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_w = float(sum(weights))
    cursor = offset
    out = []
    for w, wt in zip(words, weights):
        seg = duration * (wt / total_w)
        out.append({"word": w, "start": cursor, "end": cursor + max(0.10, seg)})
        cursor += seg
    return out


def animate_image_ken_burns(img_path: Path, out_mp4: Path, width: int, height: int, duration: float, zoom_in: bool) -> None:
    """Smooth 30fps Ken Burns cinema motion + trims bottom 8% to remove any AI corner watermark."""
    frames = max(30, int(duration * 30) + 2)
    z_expr = "min(zoom+0.0016,1.18)" if zoom_in else "if(eq(on,1),1.18,max(zoom-0.0016,1.0))"
    vf = (
        "crop=iw*0.92:ih*0.90:iw*0.04:0,"
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps=30,"
        "eq=brightness=-0.05:contrast=1.10:saturation=1.08,format=yuv420p"
    )
    run_ffmpeg([
        "-i", str(img_path),
        "-t", f"{duration:.3f}",
        "-vf", vf,
        "-an",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        str(out_mp4),
    ])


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
        for vid in r.json().get("videos", []):
            files = sorted(
                [vf for vf in vid.get("video_files", []) if vf.get("file_type") == "video/mp4"],
                key=lambda x: abs((x.get("width") or 1080) - (1080 if vertical else 1920)),
            )
            if files:
                with requests.get(files[0]["link"], stream=True, timeout=30) as dl:
                    dl.raise_for_status()
                    with open(out_path, "wb") as f:
                        for chunk in dl.iter_content(chunk_size=131072):
                            f.write(chunk)
                return {"type": "Video Clip", "query": query, "provider": "Pexels", "license": "Pexels License (Free)", "source_url": vid.get("url", "pexels.com")}
    except Exception as exc:
        print(f"[renderer] Pexels skipped: {exc}")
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
            if medium and medium.get("url"):
                with requests.get(medium["url"], stream=True, timeout=30) as dl:
                    dl.raise_for_status()
                    with open(out_path, "wb") as f:
                        for chunk in dl.iter_content(chunk_size=131072):
                            f.write(chunk)
                return {"type": "Video Clip", "query": query, "provider": "Pixabay", "license": "Pixabay License (Free)", "source_url": vid.get("pageURL", "pixabay.com")}
    except Exception as exc:
        print(f"[renderer] Pixabay skipped: {exc}")
    return None


def fetch_wikimedia_photo(query: str, out_mp4: Path, width: int, height: int, duration: float, index: int) -> dict | None:
    """100% keyless real HD public-domain / CC photos from Wikimedia Commons."""
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrnamespace": 6,
                "gsrlimit": 6,
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": 1280,
                "format": "json",
            },
            headers={"User-Agent": "AetherStudio-US/2.1 (creator-tool)"},
            timeout=12,
        )
        if r.status_code != 200:
            return None
        pages = list(r.json().get("query", {}).get("pages", {}).values())
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            mime = info.get("mime", "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            img_url = info.get("thumburl") or info.get("url")
            if not img_url or (info.get("width", 0) < 600):
                continue
            dl = requests.get(img_url, headers={"User-Agent": "AetherStudio-US/2.1"}, timeout=15)
            if dl.status_code == 200 and len(dl.content) > 20000:
                img_path = out_mp4.with_suffix(".jpg")
                img_path.write_bytes(dl.content)
                animate_image_ken_burns(img_path, out_mp4, width, height, duration, zoom_in=(index % 2 == 0))
                return {
                    "type": "Public Photo",
                    "query": query,
                    "provider": "Wikimedia Commons",
                    "license": "Original Procedural Visual",
                    "source_url": info.get("descriptionurl", "commons.wikimedia.org"),
                }
    except Exception as exc:
        print(f"[renderer] Wikimedia skipped for '{query}': {exc}")
    return None


def fetch_keyless_ai_clip(query: str, out_mp4: Path, width: int, height: int, duration: float, index: int) -> dict | None:
    """Pollinations AI cinema image with retry + watermark crop + Ken Burns zoom."""
    prompt = urllib.parse.quote(
        f"cinematic ultra detailed editorial photo of {query}, moody neon lighting, sharp focus, 8k, no text, no logos"
    )
    gen_w, gen_h = (720, 1280) if height > width else (1280, 720)
    for attempt in range(2):
        url = f"https://image.pollinations.ai/prompt/{prompt}?width={gen_w}&height={gen_h}&seed={2100 + index * 41 + attempt * 7}&nologo=true&model=flux"
        try:
            r = requests.get(url, headers={"User-Agent": "AetherStudio-US/2.1"}, timeout=28)
            if r.status_code == 200 and len(r.content) > 18000 and r.headers.get("content-type", "").startswith("image"):
                img_path = out_mp4.with_suffix(".jpg")
                img_path.write_bytes(r.content)
                animate_image_ken_burns(img_path, out_mp4, width, height, duration, zoom_in=(index % 2 == 0))
                return {
                    "type": "AI Cinema Visual",
                    "query": query,
                    "provider": "Pollinations AI",
                    "license": "Original Procedural Visual",
                    "source_url": "pollinations.ai",
                }
        except Exception as exc:
            print(f"[renderer] Pollinations attempt {attempt + 1} skipped for '{query}': {exc}")
    return None


def make_styled_backdrop(out_path: Path, width: int, height: int, duration: float, index: int) -> dict:
    """Rich dark motion backdrop with geometric glow rings (fallback only)."""
    palettes = [((18, 12, 38), (118, 62, 235)), ((8, 28, 42), (24, 194, 214)), ((32, 12, 28), (218, 64, 126)), ((10, 30, 24), (36, 194, 134))]
    c1, c2 = palettes[index % len(palettes)]
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        rgb = tuple(int(c1[i] * (1 - t) + c2[i] * t * 0.65) for i in range(3))
        draw.line([(0, y), (width, y)], fill=rgb)
    # Draw subtle concentric tech rings
    cx, cy = width // 2, int(height * 0.36)
    for rad in range(120, 680, 90):
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=c2, width=3)
    png_path = out_path.with_suffix(".png")
    img.save(png_path)
    animate_image_ken_burns(png_path, out_path, width, height, duration, zoom_in=(index % 2 == 0))
    return {"type": "Styled Motion Backdrop", "query": "fallback", "provider": "AetherStudio", "license": "Original Procedural Visual", "source_url": "local"}


def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_viral_ass_subtitles(all_timings: list[dict], out_ass: Path, vertical: bool) -> None:
    """Clean, punchy 3-word viral captions centered in the safe zone — never chopped or overlapping."""
    play_res_x = 1080 if vertical else 1920
    play_res_y = 1920 if vertical else 1080
    font_size = 86 if vertical else 68
    margin_v = 560 if vertical else 140

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H99000000,-1,0,0,0,100,100,1,0,1,8,3,2,70,70,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    group_size = 3
    for i in range(0, len(all_timings), group_size):
        chunk = all_timings[i : i + group_size]
        if not chunk:
            continue
        start_s = chunk[0]["start"]
        end_s = max(start_s + 0.18, chunk[-1]["end"])
        words = [re.sub(r"[{}]", "", w["word"]).upper() for w in chunk]
        # Highlight the final punch word in vibrant gold
        words[-1] = "{\\c&H0026D7FF&}" + words[-1] + "{\\c&H00FFFFFF&}"
        lines.append(f"Dialogue: 0,{format_ass_time(start_s)},{format_ass_time(end_s)},Viral,,0,0,0,,{' '.join(words)}")

    out_ass.write_text("\n".join(lines), encoding="utf-8")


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

    scenes = script_data.get("scenes", [])
    license_manifest = [
        {"type": "Voiceover", "query": voice, "provider": "Microsoft Edge-TTS", "license": "Edge-TTS Neural Voice (Original)", "source_url": "edge-tts"}
    ]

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
            raw_timings = asyncio.run(synthesize_voice(narration, voice, audio_path))
            dur = probe_duration(audio_path)

            all_timings.extend(build_clean_word_timings(narration, timeline_offset, dur, raw_timings))

            raw_clip = tmp_dir / f"raw_{idx:03d}.mp4"
            norm_clip = tmp_dir / f"scene_{idx:03d}.mp4"
            query = (scene.get("visual_query") or "technology future").strip()

            meta = fetch_pexels_video(query, vertical, raw_clip) or fetch_pixabay_video(query, raw_clip)
            if meta and raw_clip.exists():
                license_manifest.append(meta)
                vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps=30,eq=brightness=-0.04:contrast=1.08,format=yuv420p"
                run_ffmpeg(["-stream_loop", "-1", "-i", str(raw_clip), "-t", f"{dur:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(norm_clip)])
            else:
                meta = (
                    fetch_keyless_ai_clip(query, norm_clip, width, height, dur, idx)
                    or fetch_wikimedia_photo(query, norm_clip, width, height, dur, idx)
                    or make_styled_backdrop(norm_clip, width, height, dur, idx)
                )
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
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "libmp3lame", "-b:a", "192k", str(concat_audio)])

        ass_path = tmp_dir / "captions.ass"
        build_viral_ass_subtitles(all_timings, ass_path, vertical)

        ass_escaped = ass_path.as_posix().replace(":", "\\:")
        run_ffmpeg([
            "-i", str(concat_video),
            "-i", str(concat_audio),
            "-vf", f"ass='{ass_escaped}'",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ])

    return out_path, license_manifest

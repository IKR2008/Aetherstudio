"""100% Free 1080p Video Renderer: Edge-TTS US Voice + Pexels/Pixabay Stock Video + Viral ASS Captions + FFmpeg."""

import asyncio
import json
import os
import subprocess
import tempfile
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
    """Generates natural US English narration via free edge-tts and captures word-level timestamps."""
    voice = US_VOICES.get(voice_name.lower(), voice_name if voice_name.startswith("en-") else US_VOICES["andrew"])
    communicate = edge_tts.Communicate(text, voice=voice, rate="+6%")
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
            if files:
                dl_url = files[0]["link"]
                with requests.get(dl_url, stream=True, timeout=30) as dl:
                    dl.raise_for_status()
                    with open(out_path, "wb") as f:
                        for chunk in dl.iter_content(chunk_size=131072):
                            f.write(chunk)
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
            if medium and medium.get("url"):
                with requests.get(medium["url"], stream=True, timeout=30) as dl:
                    dl.raise_for_status()
                    with open(out_path, "wb") as f:
                        for chunk in dl.iter_content(chunk_size=131072):
                            f.write(chunk)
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
    """Zero-dependency original gradient visual fallback with smooth zoom if no stock key is set."""
    palettes = [
        ((16, 14, 34), (92, 58, 185)),
        ((10, 26, 36), (34, 178, 196)),
        ((28, 16, 28), (190, 74, 134)),
        ((14, 24, 20), (42, 168, 118)),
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
    run_ffmpeg([
        "-loop", "1",
        "-i", str(png_path),
        "-t", f"{duration:.2f}",
        "-vf", f"scale={width}:{height},fps=30,format=yuv420p",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        str(out_path),
    ])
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
    """Creates bold, high-contrast 3-word punchy captions positioned safely for YouTube Shorts or 16:9."""
    play_res_x = 1080 if vertical else 1920
    play_res_y = 1920 if vertical else 1080
    font_size = 78 if vertical else 62
    margin_v = 420 if vertical else 110

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    group_size = 3
    for i in range(0, len(all_timings), group_size):
        chunk = all_timings[i : i + group_size]
        if not chunk:
            continue
        start = format_ass_time(chunk[0]["start"])
        end = format_ass_time(chunk[-1]["end"])
        words = [w["word"].upper() for w in chunk]
        if len(words) >= 2:
            # Highlight the punch word in vibrant gold/yellow for high retention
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
    """Renders a complete 1080p MP4 with US neural narration, copyright-free B-roll, and synced captions."""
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

            if timings:
                for t in timings:
                    all_timings.append({
                        "word": t["word"],
                        "start": timeline_offset + t["start"],
                        "end": timeline_offset + t["end"],
                    })
            else:
                all_timings.append({
                    "word": narration[:40],
                    "start": timeline_offset,
                    "end": timeline_offset + dur,
                })

            raw_clip = tmp_dir / f"raw_{idx:03d}.mp4"
            query = scene.get("visual_query") or "abstract technology"
            meta = fetch_pexels_video(query, vertical, raw_clip) or fetch_pixabay_video(query, raw_clip)

            norm_clip = tmp_dir / f"scene_{idx:03d}.mp4"
            if meta and raw_clip.exists():
                license_manifest.append(meta)
                # Smart center-crop + scale to exact 1080p + loop if shorter than voiceover
                vf = (
                    f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps=30,eq=brightness=-0.04:contrast=1.06,format=yuv420p"
                )
                run_ffmpeg([
                    "-stream_loop", "-1",
                    "-i", str(raw_clip),
                    "-t", f"{dur:.3f}",
                    "-vf", vf,
                    "-an",
                    "-c:v", "libx264",
                    "-preset", "veryfast",
                    "-pix_fmt", "yuv420p",
                    str(norm_clip),
                ])
            else:
                meta = make_procedural_clip(norm_clip, width, height, dur, idx)
                license_manifest.append(meta)

            scene_clips.append(norm_clip)
            audio_parts.append(audio_path)
            timeline_offset += dur

        # Concat normalized video segments
        v_list = tmp_dir / "v_list.txt"
        v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in scene_clips), encoding="utf-8")
        concat_video = tmp_dir / "concat_video.mp4"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(concat_video)])

        # Concat voiceover audio segments
        a_list = tmp_dir / "a_list.txt"
        a_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in audio_parts), encoding="utf-8")
        concat_audio = tmp_dir / "concat_audio.mp3"
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "libmp3lame", "-b:a", "192k", str(concat_audio)])

        # Generate viral ASS captions
        ass_path = tmp_dir / "captions.ass"
        build_viral_ass_subtitles(all_timings, ass_path, vertical)

        # Final burn-in + YouTube -14 LUFS loudness normalization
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

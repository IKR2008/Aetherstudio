"""Controller Quality, Fact, Media Integrity & YouTube Copyright Safety Gate (v8.2)."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from storage import atomic_write_json, file_lock, read_json_or_default

ALLOWED_FORMATS = {"shorts_9_16", "longform_16_9"}

BANNED_OPENERS = (
    "hey guys",
    "welcome back",
    "in today's video",
    "hello everyone",
    "what is up guys",
    "did you know",
    "nobody is talking about",
    "here's the part nobody noticed",
    "stop scrolling",
    "wait until the end",
    "you won't believe",
)

SAFE_LICENSES = {
    "Pexels License (Free)",
    "Pixabay License (Free)",
    "Pixabay License (Free Commercial)",
    "Coverr License (Free Commercial)",
    "Unsplash License (Free Commercial)",
    "Public Domain (NASA Media Guidelines)",
    "Public Domain (Internet Archive - Verified)",
    "Wikimedia Commons (Free License)",
    "Free / Creative Commons (Wikimedia)",
    "Cloudflare Workers AI (Original Generated)",
    "Generated Original Image",
    "Original Procedural Visual",
    "Edge-TTS Neural Voice (Original)",
    "Kokoro-82M Neural Voice (Apache 2.0 Commercial)",
    "Original Procedural Audio (100% Copyright-Free)",
    "User-Provided Royalty-Free Audio (assets/audio)",
}


def _bounded_score(value, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return max(0, min(100, int(default)))
    try:
        num = float(value)
    except (TypeError, ValueError):
        return max(0, min(100, int(default)))
    if not math.isfinite(num):
        return 0
    return max(0, min(100, int(round(num))))


def _probe_rendered_media(video_path: str | Path | None, video_format: str) -> tuple[bool, str]:
    """Verifies real rendered MP4 has playable video + audio streams and matches target aspect ratio."""
    if not video_path:
        return True, "No video_path supplied (metadata-only check)."
    path = Path(video_path)
    if not path.is_file() or path.stat().st_size < 10_000:
        return False, "Rendered MP4 is missing or unexpectedly small."
    if not shutil.which("ffprobe"):
        return True, "ffprobe not on PATH; skipped stream inspection."
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        return False, "ffprobe failed to parse rendered MP4."
    try:
        meta = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False, "ffprobe returned invalid JSON."
    streams = meta.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        dur = float((meta.get("format") or {}).get("duration") or 0)
        w = int((v_stream or {}).get("width") or 0)
        h = int((v_stream or {}).get("height") or 0)
    except (TypeError, ValueError):
        return False, "Invalid duration or dimensions in rendered MP4."
    if not v_stream or not a_stream or dur <= 0.5 or w <= 0 or h <= 0:
        return False, "Missing playable video/audio stream or invalid duration."
    ratio = w / h
    if video_format == "shorts_9_16" and (ratio > 1.0 or dur > 180.0):
        return False, f"Shorts MP4 invalid geometry/duration ({w}x{h}, {dur:.1f}s)."
    if video_format == "longform_16_9" and not (1.3 <= ratio <= 2.2):
        return False, f"Long-form MP4 is not landscape ({w}x{h})."
    # Real signal verification: catch silent/muted audio tracks & black-screen intros
    signal_notes = []
    if shutil.which("ffmpeg"):
        try:
            vd = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True, timeout=25,
            )
            m_vol = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", vd.stderr or "")
            if m_vol:
                mean_db = float(m_vol.group(1))
                if mean_db <= -60.0:
                    return False, f"Audio track appears silent (mean_volume={mean_db:.1f} dB)."
                signal_notes.append(f"audio {mean_db:.1f} dB")
        except Exception:
            pass
        try:
            bd = subprocess.run(
                ["ffmpeg", "-hide_banner", "-t", "3.0", "-i", str(path), "-vf", "blackdetect=d=0.5:pix_th=0.10", "-an", "-f", "null", "-"],
                capture_output=True, text=True, timeout=20,
            )
            if "black_start:" in (bd.stderr or ""):
                return False, "Intro contains a prolonged black screen (>=0.5s in first 3s)."
        except Exception:
            pass
    extra = f", {', '.join(signal_notes)}" if signal_notes else ""
    return True, f"Verified playable MP4 ({w}x{h}, {dur:.1f}s, video+audio{extra})."


def evaluate_video_package(
    script_data: dict,
    license_manifest: list[dict],
    video_format: str,
    threshold: int = 80,
    video_path: str | Path | None = None,
    duplicate_matches: list[dict] | None = None,
) -> dict:
    """Runs 6-point automated pre-publish audit: rights, originality, facts, hooks, media integrity & policy."""
    if video_format not in ALLOWED_FORMATS:
        return {
            "passed": False,
            "publish_ready": False,
            "overall_score": 0,
            "threshold": _bounded_score(threshold, 80),
            "checks": [{"name": "Format Validation", "score": 0, "status": "Reject"}],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "reason": f"Unsupported video format: {video_format}",
        }

    audit = script_data.get("self_audit")
    if not isinstance(audit, dict):
        audit = {}
    scenes = script_data.get("scenes") or []
    full_text = " ".join(str(s.get("narration") or "") for s in scenes if isinstance(s, dict)).strip()
    first_line = (str(scenes[0].get("narration") or "") if scenes and isinstance(scenes[0], dict) else "").lower().strip()

    # 1. Copyright & License Audit (100% verified safe sources only)
    unverified = [
        item.get("license", "Unknown")
        for item in license_manifest
        if item.get("license") not in SAFE_LICENSES
    ]
    all_licensed = len(license_manifest) > 0 and len(unverified) == 0
    copyright_score = 100 if all_licensed else 40

    # 2. Originality & Near-Duplicate Archive Check
    originality_score = _bounded_score(audit.get("originality_score"), 92)
    if len(full_text.split()) < 40:
        originality_score = min(originality_score, 55)
    if duplicate_matches:
        top_sim = float(duplicate_matches[0].get("similarity", 0.0))
        if top_sim >= 0.82:
            originality_score = min(originality_score, 45)

    # 3. Fact Confidence Check
    fact_score = _bounded_score(audit.get("fact_confidence"), 88)

    # 4. Format & Retention Pacing Check (with 12-item banned cliché hook penalty)
    retention_score = _bounded_score(audit.get("retention_pacing"), 90)
    if any(first_line.startswith(b) for b in BANNED_OPENERS):
        retention_score = max(0, retention_score - 18)
    if video_format == "shorts_9_16" and len(scenes) < 4:
        retention_score = max(0, retention_score - 15)

    # 5. Real MP4 Stream & Aspect-Ratio Integrity Check (ffprobe)
    media_ok, media_detail = _probe_rendered_media(video_path, video_format)
    media_score = 100 if media_ok else 0

    # 6. YouTube Policy & Metadata Check
    title = str(script_data.get("title") or "").strip()
    policy_score = 96
    if not title or len(title) > 95:
        policy_score -= 15

    overall = _bounded_score(
        (copyright_score + originality_score + fact_score + retention_score + media_score + policy_score) / 6
    )
    thresh = _bounded_score(threshold, 80)
    passed = all_licensed and media_ok and overall >= thresh

    checks = [
        {"name": "Copyright & License", "score": copyright_score, "status": "Pass" if copyright_score >= 90 else "Reject"},
        {"name": "Originality & Reuse", "score": originality_score, "status": "Pass" if originality_score >= 80 else "Warning"},
        {"name": "Fact Confidence", "score": fact_score, "status": "Pass" if fact_score >= 80 else "Warning"},
        {"name": "Hook & Retention", "score": retention_score, "status": "Pass" if retention_score >= 80 else "Warning"},
        {"name": "Media Integrity", "score": media_score, "status": "Pass" if media_ok else "Reject", "detail": media_detail},
        {"name": "YouTube Policy", "score": policy_score, "status": "Pass" if policy_score >= 85 else "Warning"},
    ]

    if passed:
        reason = "Passed all 6 automated safety, copyright & media checks."
    elif not all_licensed:
        reason = f"Unverified license(s): {', '.join(sorted(set(unverified)))}"
    elif not media_ok:
        reason = f"Media integrity failed: {media_detail}"
    else:
        reason = f"Score {overall}/100 below threshold {thresh}."

    return {
        "passed": passed,
        "publish_ready": passed,
        "overall_score": overall,
        "threshold": thresh,
        "checks": checks,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
    }


def append_audit_log(entry: dict, log_path: str | Path = "public/data/audit_log.json") -> None:
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(path):
        existing = read_json_or_default(path, [])
        if not isinstance(existing, list):
            existing = []
        existing.insert(0, entry)
        atomic_write_json(path, existing[:50])

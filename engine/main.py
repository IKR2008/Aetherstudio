"""Main AetherStudio US Autopilot Pipeline Orchestrator (Ultimate v8.2)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(override=False)
except ImportError:
    pass

from controller_gate import append_audit_log, evaluate_video_package
from originality import compare_to_archive, compare_to_history, load_recent_history, pick_fresh_trend
from script_writer import generate_viral_script
from storage import atomic_write_json, file_lock, read_json_or_default
from trends_us import crawl_us_trends
from video_renderer import render_video
from youtube_uploader import upload_to_youtube

CHANNEL_DEFAULT_CATEGORIES = {
    "Tech Briefing": "28",      # Science & Technology
    "History, Unpacked": "27",  # Education
    "Money, Decoded": "27",     # Education
    "Pixel Lore": "20",         # Gaming
}


def _parse_bool_flag(raw: str | bool) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on"}


def update_pipeline_feed(record: dict, feed_path: str | Path = "public/data/pipeline.json") -> None:
    path = Path(feed_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(path):
        items = read_json_or_default(path, [])
        if not isinstance(items, list):
            items = []
        items.insert(0, record)
        atomic_write_json(path, items[:40])


def main() -> None:
    parser = argparse.ArgumentParser(description="AetherStudio US Autopilot Video Engine v8.2")
    parser.add_argument("--topic", default="", help="Custom topic (if blank, picks top live US viral trend)")
    parser.add_argument("--channel", default="Tech Briefing", help="Channel brain preset")
    parser.add_argument("--format", default="shorts_9_16", choices=["shorts_9_16", "longform_16_9"])
    parser.add_argument("--voice", default="andrew", help="US neural voice: andrew, christopher, ava, brian, jenny")
    parser.add_argument("--threshold", type=int, default=80, help="Controller auto-reject score threshold")
    parser.add_argument("--upload", default="false", help="true to upload to YouTube, false to render artifact only")
    parser.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    parser.add_argument("--category-id", default="", help="Optional YouTube category ID override")
    parser.add_argument("--duplicate-threshold", type=float, default=0.82, help="Archive Jaccard similarity warning threshold")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--feed-path", type=Path, default=Path("public/data/pipeline.json"))
    args = parser.parse_args()

    # 0. Load persistent GitHub pipeline.json history so cloud runs NEVER repeat past videos
    recent_history = load_recent_history(args.feed_path, limit=40)

    # 1. Crawl live US trends (concurrent + atomic) and auto-skip already-covered topics
    trends_data = crawl_us_trends()
    topic = args.topic.strip()
    is_manual_topic = bool(topic)
    channel = args.channel.strip() or "Tech Briefing"
    if not topic:
        candidates = [t for t in trends_data.get("items", []) if t.get("channel") == channel] or trends_data.get("items", [])
        if not candidates:
            raise RuntimeError("No US trends fetched and no custom topic provided.")
        chosen = pick_fresh_trend(candidates, recent_history)
        topic = chosen["title"]
        channel = chosen.get("channel", channel)
    print(f"[main] Topic: {topic} | Channel: {channel} | Format: {args.format} | History loaded: {len(recent_history)}")

    # 2. Generate original US viral script via Dynamic Per-Video Brain Router (with anti-repetition memory)
    script_data = generate_viral_script(
        topic=topic,
        channel=channel,
        video_format=args.format,
        recent_history=recent_history,
    )
    router_meta = script_data.get("llm_router") or {}
    writer_ai = script_data.get("writer_provider") or router_meta.get("draft_provider", "auto")
    auditor_ai = script_data.get("auditor_provider") or router_meta.get("audit_provider", "none")
    brain_reason = script_data.get("brain_reason") or router_meta.get("route_reason", "")
    print(
        f"[main] Script generated: '{script_data['title']}' "
        f"({len(script_data['scenes'])} scenes | writer={writer_ai} | auditor={auditor_ai})"
    )

    # 2b. Check local output archive for near-duplicate scripts
    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    dup_matches = compare_to_archive(script_data, out_dir, threshold=args.duplicate_threshold)
    hist_matches = compare_to_history(script_data, recent_history, threshold=0.72)
    dup_matches = sorted(dup_matches + hist_matches, key=lambda m: m["similarity"], reverse=True)
    if dup_matches:
        print(f"[main] WARNING: Near-duplicate script detected against '{dup_matches[0]['title']}' (sim={dup_matches[0]['similarity']})")

    # 3. Render real 1080p MP4 with Kokoro-82M/Edge-TTS + smart multi-API visuals + viral captions
    slug = "".join(c if c.isalnum() else "_" for c in script_data["title"].lower())[:38].strip("_") or "aether_video"
    mp4_path = out_dir / f"{slug}_{args.format}.mp4"
    mp4_path, license_manifest = render_video(
        script_data=script_data,
        video_format=args.format,
        voice=args.voice,
        output_mp4=mp4_path,
    )
    media_providers = sorted({m.get("provider", "Unknown") for m in license_manifest if m.get("provider")})
    vision_verified_cuts = sum(1 for m in license_manifest if m.get("vision_verified") is True)
    print(f"[main] Rendered 1080p video -> {mp4_path} | Media: {', '.join(media_providers)}")

    # Save metadata + license manifest atomically next to the video
    manifest_path = out_dir / f"{slug}_manifest.json"
    atomic_write_json(
        manifest_path,
        {
            "script": script_data,
            "routing": {
                "writer_provider": writer_ai,
                "auditor_provider": auditor_ai,
                "brain_reason": brain_reason,
                "media_providers": media_providers,
            },
            "duplicate_matches": dup_matches,
            "licenses": license_manifest,
        },
    )

    # 4. Run Controller 6-point safety, copyright & ffprobe media integrity gate
    # Auto-mode enforces strict duplicate blocking; manual topic / GitHub rerun is always allowed
    audit = evaluate_video_package(
        script_data,
        license_manifest,
        args.format,
        threshold=args.threshold,
        video_path=mp4_path,
        duplicate_matches=(None if is_manual_topic else dup_matches),
    )
    append_audit_log({
        "title": script_data["title"],
        "channel": channel,
        "format": "Shorts" if args.format == "shorts_9_16" else "Long-Form",
        "writer_ai": writer_ai,
        "auditor_ai": auditor_ai,
        "media_providers": media_providers,
        "passed": audit["passed"],
        "score": audit["overall_score"],
        "reason": audit["reason"],
        "timestamp": audit["timestamp"],
    })
    print(f"[main] Controller Audit: {audit['overall_score']}/100 -> {'PASSED' if audit['passed'] else 'REJECTED'} ({audit['reason']})")

    # 5. Optional YouTube Data API v3 Upload
    upload_result = {"uploaded": False, "reason": "Upload disabled (artifact only)"}
    if _parse_bool_flag(args.upload):
        if audit["passed"]:
            used_ai_visuals = any("Cloudflare" in str(m.get("provider", "")) for m in license_manifest)
            resolved_cat = args.category_id.strip() or CHANNEL_DEFAULT_CATEGORIES.get(channel, "28")
            upload_result = upload_to_youtube(
                video_path=mp4_path,
                title=script_data["title"],
                description=script_data.get("description", ""),
                tags=script_data.get("tags", []),
                video_format=args.format,
                privacy_status=args.privacy,
                contains_synthetic_media=used_ai_visuals,
                made_for_kids=False,
                category_id=resolved_cat,
            )
            print(f"[main] YouTube upload result: {upload_result}")
        else:
            upload_result = {"uploaded": False, "reason": f"Blocked by Controller Gate: {audit['reason']}"}

    # 6. Update Phone Dashboard pipeline feed atomically with AI Brain & Media telemetry
    stage = (
        "Scheduled / Published"
        if upload_result.get("uploaded")
        else ("QC & Copyright Gate" if audit["passed"] else "Ideation & Scripting")
    )
    update_pipeline_feed(
        {
            "id": int(datetime.now(timezone.utc).timestamp() * 1000),
            "title": script_data["title"],
            "topic": topic,
            "channel": channel,
            "format": "Shorts" if args.format == "shorts_9_16" else "Long-Form",
            "stage": stage,
            "progress": 100,
            "time": datetime.now(timezone.utc).strftime("Cloud · %b %d %H:%M UTC"),
            "score": audit["overall_score"],
            "tag": "YT UPLOADED" if upload_result.get("uploaded") else ("CLOUD READY" if audit["passed"] else "REJECTED"),
            "color": "#34d399" if audit["passed"] else "#f87171",
            "youtube_url": upload_result.get("url", ""),
            "hook": script_data.get("selected_hook", ""),
            "writer_ai": writer_ai,
            "auditor_ai": auditor_ai,
            "brain_reason": brain_reason,
            "media_providers": media_providers,
            "vision_verified_cuts": vision_verified_cuts,
            "licenses": license_manifest,
        },
        feed_path=args.feed_path,
    )


if __name__ == "__main__":
    main()

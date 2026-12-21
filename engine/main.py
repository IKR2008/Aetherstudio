"""Main AetherStudio US Autopilot Pipeline Orchestrator."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from trends_us import crawl_us_trends
from script_writer import generate_viral_script
from video_renderer import render_video
from controller_gate import evaluate_video_package, append_audit_log
from youtube_uploader import upload_to_youtube


def update_pipeline_feed(record: dict, feed_path: str | Path = "public/data/pipeline.json") -> None:
    path = Path(feed_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    items = []
    if path.exists():
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            items = []
    items.insert(0, record)
    path.write_text(json.dumps(items[:40], indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="AetherStudio US Autopilot Video Engine")
    parser.add_argument("--topic", default="", help="Custom topic (if blank, picks top live US viral trend)")
    parser.add_argument("--channel", default="Tech Briefing", help="Channel brain preset")
    parser.add_argument("--format", default="shorts_9_16", choices=["shorts_9_16", "longform_16_9"])
    parser.add_argument("--voice", default="andrew", help="US neural voice: andrew, christopher, ava, brian, jenny")
    parser.add_argument("--threshold", type=int, default=80, help="Controller auto-reject score threshold")
    parser.add_argument("--upload", default="false", help="true to upload to YouTube, false to render artifact only")
    parser.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    args = parser.parse_args()

    # 1. Crawl live US trends
    trends_data = crawl_us_trends()
    topic = args.topic.strip()
    channel = args.channel.strip() or "Tech Briefing"
    if not topic:
        candidates = [t for t in trends_data.get("items", []) if t.get("channel") == channel] or trends_data.get("items", [])
        if not candidates:
            raise RuntimeError("No US trends fetched and no custom topic provided.")
        chosen = candidates[0]
        topic = chosen["title"]
        channel = chosen.get("channel", channel)
    print(f"[main] Topic: {topic} | Channel: {channel} | Format: {args.format}")

    # 2. Generate original US viral script
    script_data = generate_viral_script(topic=topic, channel=channel, video_format=args.format)
    print(f"[main] Script generated: '{script_data['title']}' ({len(script_data['scenes'])} scenes)")

    # 3. Render real 1080p MP4 with US neural voice + copyright-free B-roll + viral captions
    out_dir = Path("output")
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(c if c.isalnum() else "_" for c in script_data["title"].lower())[:38].strip("_")
    mp4_path = out_dir / f"{slug}_{args.format}.mp4"
    mp4_path, license_manifest = render_video(
        script_data=script_data,
        video_format=args.format,
        voice=args.voice,
        output_mp4=mp4_path,
    )
    print(f"[main] Rendered 1080p video -> {mp4_path}")

    # Save metadata + license manifest next to the video
    (out_dir / f"{slug}_manifest.json").write_text(
        json.dumps({"script": script_data, "licenses": license_manifest}, indent=2),
        encoding="utf-8",
    )

    # 4. Run Controller 5-point safety & copyright gate
    audit = evaluate_video_package(script_data, license_manifest, args.format, threshold=args.threshold)
    append_audit_log({
        "title": script_data["title"],
        "channel": channel,
        "format": "Shorts" if args.format == "shorts_9_16" else "Long-Form",
        "passed": audit["passed"],
        "score": audit["overall_score"],
        "reason": audit["reason"],
        "timestamp": audit["timestamp"],
    })
    print(f"[main] Controller Audit: {audit['overall_score']}/100 -> {'PASSED' if audit['passed'] else 'REJECTED'}")

    # 5. Optional YouTube Data API v3 Upload
    upload_result = {"uploaded": False, "reason": "Upload disabled (artifact only)"}
    if args.upload.lower() == "true":
        if audit["passed"]:
            upload_result = upload_to_youtube(
                video_path=mp4_path,
                title=script_data["title"],
                description=script_data.get("description", ""),
                tags=script_data.get("tags", []),
                video_format=args.format,
                privacy_status=args.privacy,
            )
            print(f"[main] YouTube upload result: {upload_result}")
        else:
            upload_result = {"uploaded": False, "reason": f"Blocked by Controller Gate: {audit['reason']}"}

    # 6. Update Phone Dashboard pipeline feed
    stage = (
        "Scheduled / Published"
        if upload_result.get("uploaded")
        else ("QC & Copyright Gate" if audit["passed"] else "Ideation & Scripting")
    )
    update_pipeline_feed({
        "id": int(datetime.now(timezone.utc).timestamp() * 1000),
        "title": script_data["title"],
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
        "licenses": license_manifest,
    })


if __name__ == "__main__":
    main()

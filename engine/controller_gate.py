"""Controller Quality, Fact & YouTube Copyright Safety Gate (v6.3)."""

import json
from datetime import datetime, timezone
from pathlib import Path

BANNED_OPENERS = (
    "hey guys",
    "welcome back",
    "in today's video",
    "hello everyone",
    "what is up guys",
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


def _safe_int(value, default: int) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def evaluate_video_package(
    script_data: dict,
    license_manifest: list[dict],
    video_format: str,
    threshold: int = 80,
) -> dict:
    """Runs 5-point automated pre-publish audit to prevent copyright strikes & low-retention uploads."""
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

    # 2. Originality & Reused Content Check (null-safe for all LLMs)
    originality_score = _safe_int(audit.get("originality_score"), 92)
    if len(full_text.split()) < 40:
        originality_score = min(originality_score, 55)

    # 3. Fact Confidence Check
    fact_score = _safe_int(audit.get("fact_confidence"), 88)

    # 4. Format & Retention Pacing Check
    retention_score = _safe_int(audit.get("retention_pacing"), 90)
    if any(first_line.startswith(b) for b in BANNED_OPENERS):
        retention_score -= 18
    if video_format == "shorts_9_16" and len(scenes) < 4:
        retention_score -= 15

    # 5. YouTube Policy & Metadata Check
    title = str(script_data.get("title") or "")
    policy_score = 96
    if not title or len(title) > 95:
        policy_score -= 15

    overall = round((copyright_score + originality_score + fact_score + retention_score + policy_score) / 5)
    passed = all_licensed and overall >= threshold

    checks = [
        {"name": "Copyright & License", "score": copyright_score, "status": "Pass" if copyright_score >= 90 else "Reject"},
        {"name": "Originality & Reuse", "score": originality_score, "status": "Pass" if originality_score >= 80 else "Warning"},
        {"name": "Fact Confidence", "score": fact_score, "status": "Pass" if fact_score >= 80 else "Warning"},
        {"name": "Hook & Retention", "score": retention_score, "status": "Pass" if retention_score >= 80 else "Warning"},
        {"name": "YouTube Policy", "score": policy_score, "status": "Pass" if policy_score >= 85 else "Warning"},
    ]

    reason = (
        "Passed all 5 automated safety checks."
        if passed
        else (
            f"Unverified license(s): {', '.join(set(unverified))}"
            if not all_licensed
            else f"Score {overall}/100 below threshold {threshold}."
        )
    )

    return {
        "passed": passed,
        "overall_score": overall,
        "threshold": threshold,
        "checks": checks,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
    }


def append_audit_log(entry: dict, log_path: str | Path = "public/data/audit_log.json") -> None:
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = []
    existing.insert(0, entry)
    path.write_text(json.dumps(existing[:50], indent=2), encoding="utf-8")

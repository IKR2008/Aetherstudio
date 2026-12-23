"""Local near-duplicate screen for generated scripts (not a YouTube policy detector)."""
from __future__ import annotations

import json
import re
from pathlib import Path

STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "your", "their", "have", "has", "was", "were", "what", "when", "where", "which", "will", "would", "could", "should", "about", "they", "them", "then", "than", "here", "there", "just", "more", "most", "some", "such", "very", "really", "thing", "things", "people", "video", "today", "know", "think", "look", "like", "make", "made", "first", "next", "actually"}


def _tokens(script: dict) -> list[str]:
    scenes = script.get("scenes", []) if isinstance(script, dict) else []
    text = " ".join(str(s.get("narration", "")) for s in scenes if isinstance(s, dict))
    return [w for w in re.findall(r"[a-z0-9]+", text.casefold()) if len(w) > 2 and w not in STOP]


def _shingles(tokens: list[str], size: int = 4) -> set[tuple[str, ...]]:
    if not tokens:
        return set()
    if len(tokens) < size:
        return {tuple(tokens)}
    return {tuple(tokens[i:i + size]) for i in range(len(tokens) - size + 1)}


def jaccard_similarity(left: dict, right: dict) -> float:
    a, b = _shingles(_tokens(left)), _shingles(_tokens(right))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def compare_to_archive(script: dict, output_dir: str | Path, threshold: float = 0.0) -> list[dict]:
    """Return matches to prior locally archived scripts. Corrupt manifests are skipped, never trusted."""
    root = Path(output_dir)
    matches = []
    if not root.is_dir():
        return matches
    for path in root.glob("*_manifest.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            previous = record.get("script", {})
            score = jaccard_similarity(script, previous)
            if score:
                matches.append({"path": str(path), "title": str(previous.get("title", ""))[:120], "similarity": round(score, 4)})
        except (OSError, json.JSONDecodeError, AttributeError, TypeError):
            continue
    return sorted(matches, key=lambda row: row["similarity"], reverse=True)


def _topic_tokens(text: str) -> set[str]:
    extra_stop = STOP | {"over", "are", "new", "usa", "us"}
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").casefold()) if len(w) > 2 and w not in extra_stop}


def topic_similarity(a: str, b: str) -> float:
    ta, tb = _topic_tokens(a), _topic_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    jaccard = inter / len(ta | tb)
    overlap = (inter / min(len(ta), len(tb))) if min(len(ta), len(tb)) >= 2 else 0.0
    return max(jaccard, overlap * 0.85)


def load_recent_history(feed_path: str | Path = "public/data/pipeline.json", limit: int = 40) -> list[dict]:
    """Reads persistent GitHub-committed pipeline.json so fresh cloud runners remember past videos."""
    path = Path(feed_path)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data[:limit] if isinstance(item, dict)]


def is_topic_already_covered(topic: str, history: list[dict], threshold: float = 0.55) -> bool:
    """True if a trending topic overlaps heavily with a recently produced video title or topic."""
    for item in history:
        prev_title = str(item.get("title") or "")
        prev_topic = str(item.get("topic") or "")
        if topic_similarity(topic, prev_title) >= threshold or topic_similarity(topic, prev_topic) >= threshold:
            return True
    return False


def pick_fresh_trend(candidates: list[dict], history: list[dict], threshold: float = 0.55) -> dict:
    """Picks the highest-ranked trend not already covered in pipeline.json (falls back to #1 if all covered)."""
    for cand in candidates:
        title = str(cand.get("title") or "").strip()
        if title and not is_topic_already_covered(title, history, threshold=threshold):
            return cand
    return candidates[0]


def compare_to_history(script_data: dict, history: list[dict], threshold: float = 0.65) -> list[dict]:
    """Checks new script title + opening hook against persistent pipeline.json history."""
    new_title = str(script_data.get("title") or "")
    scenes = script_data.get("scenes") or []
    new_hook = str(script_data.get("selected_hook") or (scenes[0].get("narration") if scenes and isinstance(scenes[0], dict) else "") or "")
    matches = []
    for item in history:
        prev_title = str(item.get("title") or "")
        prev_hook = str(item.get("hook") or "")
        t_sim = topic_similarity(new_title, prev_title)
        h_sim = jaccard_similarity(
            {"scenes": [{"narration": new_hook}]},
            {"scenes": [{"narration": prev_hook}]},
        ) if (new_hook and prev_hook) else 0.0
        best = max(t_sim, h_sim)
        if best >= threshold:
            matches.append({"source": "pipeline.json", "title": prev_title, "similarity": round(best, 3)})
    return sorted(matches, key=lambda m: m["similarity"], reverse=True)

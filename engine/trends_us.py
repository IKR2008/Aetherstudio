"""US-targeted live viral trend crawler (100% free sources: Google Trends US, Google News US, Reddit US)."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import feedparser
import requests

USER_AGENT = "AetherStudio-US-Crawler/2.0 (Educational/Creator Tool)"

US_FEEDS = [
    ("Google Trends US", "https://trends.google.com/trending/rss?geo=US", "Trending"),
    ("Google News US · Tech", "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en", "Tech Briefing"),
    ("Google News US · Business", "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en", "Money, Decoded"),
    ("Google News US · Science", "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en", "History, Unpacked"),
    ("Google News US · Entertainment", "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=en-US&gl=US&ceid=US:en", "Pixel Lore"),
]

US_SUBREDDITS = [
    ("technology", "Tech Briefing"),
    ("todayilearned", "History, Unpacked"),
    ("personalfinance", "Money, Decoded"),
    ("gaming", "Pixel Lore"),
]


def clean_title(raw: str) -> str:
    text = re.sub(r"\s+-\s+[^-]+$", "", raw or "").strip()
    return re.sub(r"\s+", " ", text)


def fetch_rss_trends() -> list[dict]:
    items = []
    for source_name, url, default_channel in US_FEEDS:
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.text)
            for idx, entry in enumerate(parsed.entries[:8]):
                title = clean_title(entry.get("title", ""))
                if not title or len(title) < 10:
                    continue
                # Higher base velocity for Google Trends US breakout items
                base_score = 96 - idx * 2 if "Trends" in source_name else 88 - idx * 2
                items.append({
                    "title": title,
                    "url": entry.get("link", ""),
                    "source": source_name,
                    "channel": default_channel if default_channel != "Trending" else infer_channel(title),
                    "virality_score": max(65, min(99, base_score)),
                    "format": "Long-Form 16:9" if idx % 3 == 0 else "Short 9:16",
                    "region": "US",
                    "published": entry.get("published", ""),
                })
        except Exception as exc:
            print(f"[trends_us] Skipped {source_name}: {exc}")
    return items


def fetch_reddit_trends() -> list[dict]:
    items = []
    for sub, channel in US_SUBREDDITS:
        try:
            url = f"https://www.reddit.com/r/{sub}/hot.json?limit=6"
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
            if resp.status_code != 200:
                continue
            children = resp.json().get("data", {}).get("children", [])
            for child in children:
                data = child.get("data", {})
                if data.get("stickied") or data.get("over_18"):
                    continue
                title = clean_title(data.get("title", ""))
                ups = int(data.get("ups", 0))
                if not title or ups < 300:
                    continue
                score = min(98, 72 + min(26, int(ups / 500)))
                items.append({
                    "title": title,
                    "url": f"https://reddit.com{data.get('permalink', '')}",
                    "source": f"Reddit r/{sub}",
                    "channel": channel,
                    "virality_score": score,
                    "format": "Short 9:16" if len(title) < 95 else "Long-Form 16:9",
                    "region": "US",
                    "published": "",
                })
        except Exception as exc:
            print(f"[trends_us] Skipped r/{sub}: {exc}")
    return items


def infer_channel(title: str) -> str:
    lower = title.lower()
    if any(k in lower for k in ["ai", "apple", "google", "nvidia", "tesla", "iphone", "tech", "openai", "chip"]):
        return "Tech Briefing"
    if any(k in lower for k in ["stock", "bitcoin", "fed", "bank", "money", "tax", "dollar", "economy", "market", "salary"]):
        return "Money, Decoded"
    if any(k in lower for k in ["game", "gta", "playstation", "xbox", "nintendo", "steam", "movie", "marvel"]):
        return "Pixel Lore"
    return "History, Unpacked"


def crawl_us_trends(output_path: str | Path = "public/data/trends.json", limit: int = 30) -> dict:
    all_items = fetch_rss_trends() + fetch_reddit_trends()
    seen = set()
    deduped = []
    for item in sorted(all_items, key=lambda x: x["virality_score"], reverse=True):
        key = re.sub(r"[^a-z0-9]", "", item["title"].lower())[:48]
        if key and key not in seen:
            seen.add(key)
            deduped.append(item)
        if len(deduped) >= limit:
            break

    payload = {
        "region": "US",
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "count": len(deduped),
        "items": deduped,
    }
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[trends_us] Saved {len(deduped)} US viral topics to {out}")
    return payload


if __name__ == "__main__":
    crawl_us_trends()

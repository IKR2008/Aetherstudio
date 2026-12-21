"""US-targeted live viral trend crawler (Google Trends US, Google News US, Reddit US, Currents API, NewsData.io)."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import feedparser
import requests

USER_AGENT = "AetherStudio-US-Crawler/6.0 (Educational/Creator Tool)"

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


def infer_channel(title: str) -> str:
    lower = title.lower()
    if any(k in lower for k in ["ai", "apple", "google", "nvidia", "tesla", "iphone", "tech", "openai", "chip", "nasa", "spacex"]):
        return "Tech Briefing"
    if any(k in lower for k in ["stock", "bitcoin", "fed", "bank", "money", "tax", "dollar", "economy", "market", "salary", "401k"]):
        return "Money, Decoded"
    if any(k in lower for k in ["game", "gta", "playstation", "xbox", "nintendo", "steam", "movie", "marvel", "anime"]):
        return "Pixel Lore"
    return "History, Unpacked"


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


def fetch_currents_trends() -> list[dict]:
    api_key = os.environ.get("CURRENTS_API_KEY", "").strip()
    if not api_key:
        return []
    items = []
    try:
        r = requests.get(
            "https://api.currentsapi.services/v1/latest-news",
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT},
            params={"language": "en", "country": "US", "page_size": 10},
            timeout=12,
        )
        if r.status_code == 200:
            for idx, entry in enumerate((r.json().get("news") or [])[:10]):
                title = clean_title(entry.get("title", ""))
                if not title or len(title) < 12:
                    continue
                items.append({
                    "title": title,
                    "url": entry.get("url", ""),
                    "source": "Currents API · US",
                    "channel": infer_channel(title),
                    "virality_score": max(74, 91 - idx * 2),
                    "format": "Short 9:16" if idx % 3 != 0 else "Long-Form 16:9",
                    "region": "US",
                    "published": (entry.get("published") or "")[:19],
                })
    except Exception as exc:
        print(f"[trends_us] Skipped Currents API: {exc}")
    return items


def fetch_newsdata_trends() -> list[dict]:
    api_key = os.environ.get("NEWSDATA_API_KEY", "").strip()
    if not api_key:
        return []
    items = []
    try:
        r = requests.get(
            "https://newsdata.io/api/1/latest",
            headers={"X-ACCESS-KEY": api_key, "User-Agent": USER_AGENT},
            params={"country": "us", "language": "en", "category": "technology,business,science"},
            timeout=12,
        )
        if r.status_code == 200:
            for idx, entry in enumerate((r.json().get("results") or [])[:8]):
                title = clean_title(entry.get("title", ""))
                if not title or len(title) < 12:
                    continue
                items.append({
                    "title": title,
                    "url": entry.get("link", ""),
                    "source": "NewsData.io · US",
                    "channel": infer_channel(title),
                    "virality_score": max(72, 87 - idx * 2),
                    "format": "Short 9:16" if idx % 2 == 0 else "Long-Form 16:9",
                    "region": "US",
                    "published": (entry.get("pubDate") or "")[:19],
                })
    except Exception as exc:
        print(f"[trends_us] Skipped NewsData.io: {exc}")
    return items


def crawl_us_trends(output_path: str | Path = "public/data/trends.json", limit: int = 35) -> dict:
    all_items = (
        fetch_rss_trends()
        + fetch_currents_trends()
        + fetch_newsdata_trends()
        + fetch_reddit_trends()
    )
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

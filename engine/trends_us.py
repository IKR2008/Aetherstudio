"""US-targeted trend-signal collector (RSS, Reddit and optional news APIs).

Scores are source-order/upvote heuristics, not measured cross-platform virality. Every
item retains its originating URL and source so a human can validate the underlying story.
"""

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import feedparser
import requests
from storage import atomic_write_json, file_lock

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


NON_US_FILLER_MARKERS = (
    "greek super league", "olympiacos", "aek athens", "panathinaikos", "paok",
    "super lig", "eredivisie", "j-league", "k-league", "indian super league",
    "ranji trophy", "county championship", "ligue 2", "serie b", "2. bundesliga",
    "scottish premiership", "belgian pro league", "austrian bundesliga",
)

US_ANCHOR_OVERRIDE = (
    "usmnt", "uswnt", "world cup", "olympics", "nba", "nfl", "mlb", "nhl",
    "ncaa", "mls", "usa", "american", "united states",
)


def _is_non_us_filler(title: str) -> bool:
    low = (title or "").lower()
    if any(m in low for m in NON_US_FILLER_MARKERS) and not any(u in low for u in US_ANCHOR_OVERRIDE):
        return True
    return False


def clean_title(raw: str) -> str:
    text = re.sub(r"\s+-\s+[^-]+$", "", raw or "").strip()
    return re.sub(r"\s+", " ", text)


def _has_kw(text: str, kws: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(k)}\b", text) for k in kws)


def infer_channel(title: str) -> str:
    lower = (title or "").lower()
    if _has_kw(lower, ["ai", "apple", "google", "nvidia", "tesla", "iphone", "tech", "openai", "chip", "nasa", "spacex"]):
        return "Tech Briefing"
    if _has_kw(lower, ["stock", "bitcoin", "fed", "bank", "money", "tax", "dollar", "economy", "market", "salary", "401k"]):
        return "Money, Decoded"
    if _has_kw(lower, ["game", "gta", "playstation", "xbox", "nintendo", "steam", "movie", "marvel", "anime", "music", "nfl", "nba"]):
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
                    "virality_score": max(0, min(100, base_score)),
                    "score_basis": "Google Trends feed order" if "Trends" in source_name else "Google News feed order (not measured virality)",
                    "confidence": "source-rank heuristic",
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
                    "score_basis": f"Reddit upvotes proxy (ups={ups})",
                    "confidence": "engagement proxy; not cross-platform virality",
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
                    "virality_score": max(0, 60 - idx * 2),
                    "score_basis": "News API result order; not measured virality",
                    "confidence": "source-rank heuristic",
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
                    "virality_score": max(0, 55 - idx * 2),
                    "score_basis": "News API result order; not measured virality",
                    "confidence": "source-rank heuristic",
                    "format": "Short 9:16" if idx % 2 == 0 else "Long-Form 16:9",
                    "region": "US",
                    "published": (entry.get("pubDate") or "")[:19],
                })
    except Exception as exc:
        print(f"[trends_us] Skipped NewsData.io: {exc}")
    return items


def crawl_us_trends(output_path: str | Path = "public/data/trends.json", limit: int = 35) -> dict:
    limit = max(1, min(200, int(limit)))
    # Run independent sources concurrently: a slow optional endpoint must not serialize every feed.
    from concurrent.futures import ThreadPoolExecutor
    sources = (fetch_rss_trends, fetch_currents_trends, fetch_newsdata_trends, fetch_reddit_trends)
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        futures = [pool.submit(fn) for fn in sources]
        all_items = []
        for future in futures:
            try:
                all_items.extend(future.result(timeout=55))
            except Exception as exc:
                print(f"[trends_us] Source group failed: {type(exc).__name__}: {exc}")
    # Deduplicate AND track cross-source consensus (same story on 2+ feeds = stronger signal)
    buckets: dict[str, dict] = {}
    source_sets: dict[str, set[str]] = {}
    for item in sorted(all_items, key=lambda x: x.get("virality_score", 0), reverse=True):
        title = str(item.get("title", "")).strip()
        url = str(item.get("url", "")).strip()
        parsed_url = urlsplit(url)
        if len(title) < 8 or len(title) > 500 or parsed_url.scheme != "https" or not parsed_url.netloc:
            continue
        if _is_non_us_filler(title):
            continue
        key = re.sub(r"[^a-z0-9]", "", title.casefold())
        if not key:
            continue
        src = str(item.get("source", "")).strip() or "unknown"
        if key not in buckets:
            item["title"] = title
            buckets[key] = item
            source_sets[key] = {src}
        else:
            source_sets[key].add(src)
    deduped = []
    for key, item in buckets.items():
        hits = len(source_sets[key])
        item["cross_source_hits"] = hits
        if hits >= 2:
            boosted = min(100, int(item.get("virality_score", 0)) + 5 * (hits - 1))
            item["virality_score"] = boosted
            item["confidence"] = f"cross-source consensus ({hits} feeds)"
            item["sources"] = sorted(source_sets[key])
        deduped.append(item)
    deduped.sort(key=lambda x: x.get("virality_score", 0), reverse=True)
    deduped = deduped[:limit]

    payload = {
        "region": "US",
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "count": len(deduped),
        "items": deduped,
    }
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(out):
        atomic_write_json(out, payload)
    print(f"[trends_us] Saved {len(deduped)} US viral topics to {out}")
    return payload


if __name__ == "__main__":
    crawl_us_trends()

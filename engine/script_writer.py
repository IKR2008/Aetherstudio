"""Fact-grounded, US-audience viral script generator using Gemini Free Tier + live Google News US RSS."""

import html
import json
import os
import re
import time
from urllib.parse import quote_plus

import feedparser
import requests
from google import genai
from google.genai import types

USER_AGENT = "AetherStudio-US-FactChecker/2.2 (Educational/Creator Tool)"

DEFAULT_BRAIN_RULES = {
    "Tech Briefing": "Fast-paced US tech & AI explainer. Use concrete verified numbers, bold contrasts, no filler intros, American English.",
    "Money, Decoded": "Clear US personal finance & business breakdown. Use USD ($), relatable American examples, high-retention curiosity gap.",
    "Pixel Lore": "Energetic US gaming & pop-culture deep dive. Vivid storytelling, quick scene shifts, engaging payoff.",
    "History, Unpacked": "Mind-blowing US/world facts & real documented history. Open with an unexpected real twist and build to a memorable payoff.",
}


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_verified_sources(topic: str, max_items: int = 8) -> str:
    """Fetches real, recent US news headlines & snippets (free, no API key) to ground the script."""
    chunks: list[str] = []

    # 1. Google News US RSS search
    try:
        url = (
            f"https://news.google.com/rss/search?q={quote_plus(topic)}"
            "&hl=en-US&gl=US&ceid=US:en"
        )
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
        for entry in parsed.entries[:max_items]:
            title = _strip_html(entry.get("title", ""))
            summary = _strip_html(entry.get("summary", ""))
            published = _strip_html(entry.get("published", ""))
            source = ""
            if isinstance(entry.get("source"), dict):
                source = _strip_html(entry["source"].get("title", ""))
            if not title:
                continue
            line = f"- [{source or 'News'} | {published}] {title}"
            if summary and summary.lower() != title.lower():
                line += f" — {summary[:280]}"
            chunks.append(line)
    except Exception as exc:
        print(f"[script_writer] Google News lookup failed: {exc}")

    # 2. Wikipedia summary fallback for evergreen/history/science topics
    if len(chunks) < 3:
        try:
            search_url = (
                "https://en.wikipedia.org/w/api.php"
                f"?action=query&list=search&srsearch={quote_plus(topic)}"
                "&srlimit=3&format=json"
            )
            s_resp = requests.get(search_url, headers={"User-Agent": USER_AGENT}, timeout=10)
            if s_resp.status_code == 200:
                hits = s_resp.json().get("query", {}).get("search", [])
                for hit in hits:
                    page_title = hit.get("title", "")
                    snippet = _strip_html(hit.get("snippet", ""))
                    if page_title and snippet:
                        chunks.append(f"- [Wikipedia: {page_title}] {snippet}")
        except Exception as exc:
            print(f"[script_writer] Wikipedia fallback failed: {exc}")

    if not chunks:
        return "NO LIVE SOURCES FOUND. Stick strictly to widely established, verifiable facts and avoid specific statistics, dates, or percentages."

    return "\n".join(chunks)


def generate_viral_script(
    topic: str,
    channel: str = "Tech Briefing",
    video_format: str = "shorts_9_16",
    brain_rules: str | None = None,
) -> dict:
    """Generates a fact-grounded, original, high-retention script tailored to a US audience."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Get a free key at https://aistudio.google.com/apikey"
        )

    verified_context = fetch_verified_sources(topic)
    print(f"[script_writer] Loaded {verified_context.count(chr(10)) + 1} verified source lines for: {topic}")

    client = genai.Client(api_key=api_key)
    rules = brain_rules or DEFAULT_BRAIN_RULES.get(channel, DEFAULT_BRAIN_RULES["Tech Briefing"])
    is_short = video_format == "shorts_9_16"

    format_spec = (
        """FORMAT: YouTube Short (9:16 vertical), target duration 40-50 seconds (110-130 spoken words total).
- Create 10-12 rapid scenes (each 3.5 to 4.5 seconds) so visuals switch constantly for high retention.
- End with ONE complete, punchy closing sentence (for example, a sharp takeaway or question). NEVER leave a sentence unfinished or repeat the opening hook mid-sentence."""
        if is_short
        else """FORMAT: YouTube Long-Form Video (16:9 horizontal), target duration 3 to 5 minutes (450-700 spoken words total).
- Structure into a punchy Hook + 4 clear Chapters + Outro CTA.
- Create 24-35 visual scenes (each 6 to 9 seconds) with clear chapter titles."""
    )

    prompt = f"""You are an accurate, high-retention US YouTube writer for the channel "{channel}".
Channel Brain Rules: {rules}

TOPIC: "{topic}"

VERIFIED LIVE SOURCES (YOUR ONLY SOURCE OF SPECIFIC FACTS & NUMBERS):
{verified_context}

{format_spec}

STRICT ACCURACY & QUALITY RULES:
1. Target a **United States audience** (natural American English, USD $, US context).
2. 100% original, transformative commentary — never copy headlines verbatim.
3. **FACT LOCK:** ONLY mention statistics, percentages, dates, version numbers, pricing, or feature details that explicitly appear in VERIFIED LIVE SOURCES above (or indisputable general knowledge).
   - If a specific number or benchmark is NOT in the sources above, DO NOT invent it or guess it.
   - NEVER exaggerate free-tier limits or claim something works differently than the sources state.
   - Always write as an independent commentator (e.g., "Google just rolled out..." or "According to reports..."). NEVER say "our internal benchmarks" or "we launched."
4. First, brainstorm 5 different 3-second scroll-stopping hooks (curiosity gap, verified fact, bold contrast, instant payoff, pattern interrupt) and pick the strongest one. NEVER start with "Hey guys", "Welcome back", or "In today's video".
5. Every scene MUST include a concrete, copyright-free stock video search query (`visual_query`) of 2-4 bright, visually clear words for Pixabay/Pexels (e.g., "developer coding laptop", "modern tech office", "smartphone app screen", "city skyline sunset"). Avoid dark/abstract queries.
6. Every scene's `narration` MUST be a complete, grammatical sentence or complete phrase ending cleanly with punctuation.
7. Provide accurate, non-clickbait YouTube metadata (Title under 68 chars, Description mentioning sources, 8-12 US tags).
8. Return ONLY valid JSON matching this exact schema:
{{
  "title": "string",
  "description": "string",
  "tags": ["string"],
  "hook_candidates": ["string", "string", "string", "string", "string"],
  "selected_hook": "string",
  "self_audit": {{
    "hook_strength": 90,
    "originality_score": 96,
    "fact_confidence": 92,
    "retention_pacing": 92,
    "notes": "string"
  }},
  "scenes": [
    {{
      "scene_number": 1,
      "chapter": "Hook",
      "narration": "Spoken line for this scene.",
      "visual_query": "2-4 word bright stock video query",
      "mood": "energetic | suspense | inspiring | analytical"
    }}
  ]
}}"""

    model_name = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    last_error: Exception | None = None

    for attempt in range(1, 4):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.3,
                ),
            )
            raw_text = (response.text or "").strip()
            raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.MULTILINE)
            data = json.loads(raw_text)

            if not data.get("scenes"):
                raise ValueError("Gemini returned an empty scene list.")
            return data
        except Exception as exc:
            last_error = exc
            wait_s = attempt * 4
            print(f"[script_writer] Attempt {attempt}/3 failed ({exc}); retrying in {wait_s}s...")
            time.sleep(wait_s)

    raise RuntimeError(f"Gemini script generation failed after 3 attempts: {last_error}")


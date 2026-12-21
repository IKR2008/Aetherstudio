"""Fact-grounded, US-audience viral script generator v3.0 (₹0, no billing required).

Layer 1: Live Google News US RSS + full Wikipedia intro extracts (real source URLs).
Layer 2: Script draft at temperature=0.3 locked to verified sources only.
Layer 3: Strict Fact Auditor pass at temperature=0.0 that strips/fixes unsupported claims.
"""

import html
import json
import os
import re
import time
from urllib.parse import quote, quote_plus

import feedparser
import requests
from google import genai
from google.genai import types

USER_AGENT = "AetherStudio-US-FactChecker/3.0 (Educational/Creator Tool)"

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


def fetch_verified_sources(topic: str, max_news: int = 8) -> tuple[str, list[str]]:
    """Fetches real US news headlines/snippets + Wikipedia intro paragraphs (100% free, no API key)."""
    chunks: list[str] = []
    source_urls: list[str] = []

    # 1. Google News US RSS search (live breaking US news)
    try:
        url = (
            f"https://news.google.com/rss/search?q={quote_plus(topic)}"
            "&hl=en-US&gl=US&ceid=US:en"
        )
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
        for entry in parsed.entries[:max_news]:
            title = _strip_html(entry.get("title", ""))
            summary = _strip_html(entry.get("summary", ""))
            published = _strip_html(entry.get("published", ""))
            link = (entry.get("link") or "").strip()
            source = ""
            if isinstance(entry.get("source"), dict):
                source = _strip_html(entry["source"].get("title", ""))
            if not title:
                continue
            line = f"- [{source or 'Google News US'} | {published}] {title}"
            if summary and summary.lower() != title.lower():
                line += f" — {summary[:320]}"
            chunks.append(line)
            if link and len(source_urls) < 5:
                source_urls.append(f"{source or 'News'}: {link}")
    except Exception as exc:
        print(f"[script_writer] Google News lookup failed: {exc}")

    # 2. Wikipedia search + full intro paragraph (great for history, science, & background context)
    try:
        search_url = (
            "https://en.wikipedia.org/w/api.php"
            f"?action=query&list=search&srsearch={quote_plus(topic)}"
            "&srlimit=2&format=json"
        )
        s_resp = requests.get(search_url, headers={"User-Agent": USER_AGENT}, timeout=10)
        if s_resp.status_code == 200:
            hits = s_resp.json().get("query", {}).get("search", [])
            for hit in hits:
                page_title = hit.get("title", "")
                if not page_title:
                    continue
                sum_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(page_title.replace(' ', '_'))}"
                w_resp = requests.get(sum_url, headers={"User-Agent": USER_AGENT}, timeout=10)
                if w_resp.status_code == 200:
                    w_data = w_resp.json()
                    extract = (w_data.get("extract") or "").strip()
                    page_url = (
                        w_data.get("content_urls", {}).get("desktop", {}).get("page", "")
                    )
                    if extract:
                        chunks.append(f"- [Wikipedia: {page_title}] {extract[:550]}")
                        if page_url and len(source_urls) < 6:
                            source_urls.append(f"Wikipedia ({page_title}): {page_url}")
    except Exception as exc:
        print(f"[script_writer] Wikipedia lookup failed: {exc}")

    if not chunks:
        return (
            "NO LIVE SOURCES FOUND. Stick strictly to widely established, verifiable facts. Do NOT state specific percentages, dates, benchmarks, or dollar figures.",
            [],
        )

    return "\n".join(chunks), source_urls


def _call_gemini_json(client: genai.Client, model_name: str, prompt: str, temperature: float) -> dict:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=temperature,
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
    raise RuntimeError(f"Gemini call failed after 3 attempts: {last_error}")


def audit_script_facts(
    client: genai.Client,
    model_name: str,
    draft: dict,
    verified_context: str,
) -> dict:
    """Pass 2 (temperature=0.0): removes or rewrites any unsupported number, claim, or broken line."""
    audit_prompt = f"""You are a strict fact-checker. Audit the draft YouTube script JSON against VERIFIED SOURCES ONLY.

VERIFIED SOURCES:
{verified_context}

DRAFT SCRIPT JSON:
{json.dumps(draft, ensure_ascii=False)}

STRICT AUDIT RULES:
1. Check EVERY number, percentage, date, version number, price, and feature claim in every scene's `narration`, `title`, and `description`.
2. If a specific claim or number is NOT directly supported by VERIFIED SOURCES (or indisputable common knowledge), REMOVE or rewrite it into a safe, accurate, general statement.
3. NEVER allow first-person corporate voice like "our internal benchmarks" or "we launched." Always write as an independent commentator ("Google rolled out...", "According to reports...").
4. Make sure every scene's `narration` is a complete, clean sentence or phrase ending cleanly — NEVER cut off mid-sentence or repeat the opening hook abruptly.
5. Keep the same engaging pace, scene count, `visual_query` values, and exact JSON schema. Return ONLY the audited valid JSON."""

    try:
        audited = _call_gemini_json(client, model_name, audit_prompt, temperature=0.0)
        return audited
    except Exception as exc:
        print(f"[script_writer] Fact-audit pass skipped ({exc}); using guarded draft.")
        return draft


def generate_viral_script(
    topic: str,
    channel: str = "Tech Briefing",
    video_format: str = "shorts_9_16",
    brain_rules: str | None = None,
) -> dict:
    """Generates a double-checked, fact-grounded, high-retention script for a US audience."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Get a free key at https://aistudio.google.com/apikey"
        )

    verified_context, source_urls = fetch_verified_sources(topic)
    print(f"[script_writer] Loaded {verified_context.count(chr(10)) + 1} verified source lines for: {topic}")

    client = genai.Client(api_key=api_key)
    model_name = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    rules = brain_rules or DEFAULT_BRAIN_RULES.get(channel, DEFAULT_BRAIN_RULES["Tech Briefing"])
    is_short = video_format == "shorts_9_16"

    format_spec = (
        """FORMAT: YouTube Short (9:16 vertical), target duration 40-50 seconds (110-130 spoken words total).
- Create 10-12 rapid scenes (each 3.5 to 4.5 seconds) so visuals switch constantly for high retention.
- End with ONE complete, punchy closing sentence (a sharp takeaway or question). NEVER leave a sentence unfinished or loop back mid-sentence."""
        if is_short
        else """FORMAT: YouTube Long-Form Video (16:9 horizontal), target duration 3 to 5 minutes (450-700 spoken words total).
- Structure into a punchy Hook + 4 clear Chapters + Outro CTA.
- Create 24-35 visual scenes (each 6 to 9 seconds) with clear chapter titles."""
    )

    draft_prompt = f"""You are an accurate, high-retention US YouTube writer for the channel "{channel}".
Channel Brain Rules: {rules}

TOPIC: "{topic}"

VERIFIED LIVE SOURCES (YOUR ONLY SOURCE OF SPECIFIC FACTS & NUMBERS):
{verified_context}

{format_spec}

STRICT ACCURACY & QUALITY RULES:
1. Target a **United States audience** (natural American English, USD $, US context).
2. 100% original, transformative commentary — never copy headlines verbatim.
3. **FACT LOCK:** ONLY mention statistics, percentages, dates, version numbers, pricing, or feature details explicitly present in VERIFIED LIVE SOURCES above (or indisputable general knowledge).
   - If a number or benchmark is NOT in the sources, DO NOT invent or guess it.
   - Always write as an independent commentator (e.g., "Google just rolled out..." or "Reports say..."). NEVER say "our internal benchmarks" or "we launched."
4. Brainstorm 5 different 3-second scroll-stopping hooks and pick the strongest one. NEVER start with "Hey guys", "Welcome back", or "In today's video".
5. Every scene MUST include a concrete, copyright-free stock video search query (`visual_query`) of 2-3 bright, visually clear words for Coverr (e.g., "developer laptop", "modern office", "city skyline", "smartphone screen"). Avoid dark or abstract terms.
6. Every scene's `narration` MUST be a complete, grammatical sentence or phrase ending cleanly with punctuation.
7. Provide accurate, non-clickbait YouTube metadata (Title under 68 chars, Description, 8-12 US tags).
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
    "fact_confidence": 94,
    "retention_pacing": 92,
    "notes": "string"
  }},
  "scenes": [
    {{
      "scene_number": 1,
      "chapter": "Hook",
      "narration": "Spoken line for this scene.",
      "visual_query": "2-3 word bright stock video query",
      "mood": "energetic | suspense | inspiring | analytical"
    }}
  ]
}}"""

    draft = _call_gemini_json(client, model_name, draft_prompt, temperature=0.3)
    final_data = audit_script_facts(client, model_name, draft, verified_context)

    # Append clickable real source URLs + Coverr free-tier attribution to description
    desc = (final_data.get("description") or "").strip()
    footer_lines = ["", "Videos by Coverr (https://coverr.co)"]
    if source_urls:
        footer_lines.append("")
        footer_lines.append("Sources:")
        footer_lines.extend(source_urls)
    final_data["description"] = (desc + "\n" + "\n".join(footer_lines)).strip()

    return final_data



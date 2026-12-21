"""Fact-grounded, US-audience viral script generator v3.3 (₹0, no billing required).

Layer 1: Live Google News US RSS + full Wikipedia intro extracts (real source URLs).
Layer 2: High-retention script draft with strict scroll-stopper hook rules + multi-model fallback.
Layer 3: Strict Fact Auditor pass (temperature=0.0) that strips/fixes unsupported claims while keeping real product/brand names.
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

USER_AGENT = "AetherStudio-US-FactChecker/3.3 (Educational/Creator Tool)"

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


FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]


def _call_gemini_json(client: genai.Client, model_name: str, prompt: str, temperature: float) -> dict:
    """Calls Gemini with automatic model fallback so a 503 spike on one model never fails the run."""
    models_to_try = [model_name] + [m for m in FALLBACK_MODELS if m != model_name]
    last_error: Exception | None = None

    for candidate in models_to_try:
        for attempt in range(1, 3):
            try:
                cfg_kwargs = {"response_mime_type": "application/json"}
                # 3.5 Flash-Lite ignores custom temperature; keep it only on other models
                if "3.5-flash-lite" not in candidate:
                    cfg_kwargs["temperature"] = temperature
                response = client.models.generate_content(
                    model=candidate,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                raw_text = (response.text or "").strip()
                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.MULTILINE)
                data = json.loads(raw_text)
                if not data.get("scenes"):
                    raise ValueError("Gemini returned an empty scene list.")
                if candidate != model_name:
                    print(f"[script_writer] Succeeded using fallback model: {candidate}")
                return data
            except Exception as exc:
                last_error = exc
                err_str = str(exc)
                if "404" in err_str or "NOT_FOUND" in err_str:
                    print(f"[script_writer] Model {candidate} unavailable (404); switching...")
                    break
                wait_s = attempt * 3
                print(f"[script_writer] {candidate} attempt {attempt}/2 failed ({err_str[:120]}); retrying in {wait_s}s...")
                time.sleep(wait_s)

    raise RuntimeError(f"All Gemini models failed: {last_error}")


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
4. Make sure every scene's `narration` is a complete, clean sentence ending cleanly — NEVER cut off mid-sentence or repeat the opening hook abruptly.
5. ALWAYS keep exact product names, brand names, company names, and concrete features that appear in VERIFIED SOURCES — never water them down into vague words like "a device", "the system", or "this product."
6. Keep the hook punchy, direct, and high-stakes (under 14 words). Keep the same scene count, `visual_query` values, and exact JSON schema. Return ONLY the audited valid JSON."""

    try:
        return _call_gemini_json(client, model_name, audit_prompt, temperature=0.0)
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
        """FORMAT: YouTube Short (9:16 vertical), target duration 38-48 seconds (105-125 spoken words total).
- Create 10-12 rapid scenes (each 3 to 4 seconds) with punchy, short sentences (under 14 words each).
- Build momentum with a re-hook around scene 5 (e.g., "Here's the part nobody noticed.").
- End with ONE complete, sharp closing takeaway or question. NEVER leave a sentence unfinished."""
        if is_short
        else """FORMAT: YouTube Long-Form Video (16:9 horizontal), target duration 3 to 5 minutes (450-700 spoken words total).
- Structure into a punchy Hook + 4 clear Chapters + Outro CTA.
- Create 24-35 visual scenes (each 6 to 9 seconds) with clear chapter titles."""
    )

    draft_prompt = f"""You are a top US YouTube Shorts retention strategist for the channel "{channel}".
Channel Brain Rules: {rules}

TOPIC: "{topic}"

VERIFIED LIVE SOURCES (YOUR ONLY SOURCE OF SPECIFIC FACTS & NUMBERS):
{verified_context}

{format_spec}

HOOK RULES (TARGET 80%+ STAYED-TO-WATCH):
- Scene 1 MUST be under 12 spoken words and create instant stakes, contrast, or an open curiosity gap.
- BANNED openings: slow poetic intros ("He was known simply as..."), biography openings, "Hey guys", "Welcome back", "In today's video", or leading with an unfamiliar name before explaining why the viewer should care.
- Lead with WHY a scrolling American should stop RIGHT NOW (conflict, shocking real number from sources, unexpected twist, or direct impact on them).
- Brainstorm 5 completely different hooks and pick the single sharpest one.

STRICT ACCURACY & VISUAL RULES:
1. Target a **United States audience** (punchy American English, USD $, relatable US context).
2. 100% original commentary — never copy headlines verbatim.
3. **FACT LOCK:** ONLY mention statistics, percentages, dates, version numbers, pricing, or feature details explicitly present in VERIFIED LIVE SOURCES above. Never invent or guess numbers. Always write as an independent commentator.
4. Keep visual queries (`visual_query`) ultra-simple, bright, concrete 2-word phrases that stock video libraries actually have (e.g., "concert crowd", "person laptop", "stock chart", "city night", "recording studio"). Avoid niche names or abstract ideas.
5. Every scene's `narration` MUST be a complete, crisp sentence ending cleanly with punctuation.
6. Return ONLY valid JSON matching this exact schema:
{{
  "title": "string",
  "description": "string",
  "tags": ["string"],
  "hook_candidates": ["string", "string", "string", "string", "string"],
  "selected_hook": "string",
  "self_audit": {{
    "hook_strength": 92,
    "originality_score": 96,
    "fact_confidence": 94,
    "retention_pacing": 94,
    "notes": "string"
  }},
  "scenes": [
    {{
      "scene_number": 1,
      "chapter": "Hook",
      "narration": "Spoken line for this scene.",
      "visual_query": "2 word bright stock video query",
      "mood": "energetic | suspense | inspiring | analytical"
    }}
  ]
}}"""

    draft = _call_gemini_json(client, model_name, draft_prompt, temperature=0.35)
    final_data = audit_script_facts(client, model_name, draft, verified_context)

    desc = (final_data.get("description") or "").strip()
    footer_lines = ["", "Videos by Coverr (https://coverr.co)"]
    if source_urls:
        footer_lines.append("")
        footer_lines.append("Sources:")
        footer_lines.extend(source_urls)
    final_data["description"] = (desc + "\n" + "\n".join(footer_lines)).strip()

    return final_data






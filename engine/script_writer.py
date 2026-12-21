"""Fact-grounded Multi-LLM Smart Router v5.0 (₹0, no credit card required).

Active multi-provider routing:
- Draft generation: Gemini 3.x Flash -> Groq (gpt-oss-120b / qwen) -> OpenRouter (:free) -> Cloudflare Workers AI
- Fact-Auditor pass: prefers a DIFFERENT provider (cross-model verification when 2+ keys exist)
- Adds per-scene `visual_type` hints (`space_nasa`, `real_photo`, `stock_video`, `aesthetic_photo`, `ai_art`)
  so video_renderer.py picks the BEST media website for each individual shot (not just fallbacks).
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

USER_AGENT = "AetherStudioUS/5.0 (https://github.com/IKR2008/Aetherstudio; educational creator tool)"

DEFAULT_BRAIN_RULES = {
    "Tech Briefing": "Fast-paced US tech & AI explainer. Use concrete verified numbers, bold contrasts, no filler intros, American English.",
    "Money, Decoded": "Clear US personal finance & business breakdown. Use USD ($), relatable American examples, high-retention curiosity gap.",
    "Pixel Lore": "Energetic US gaming & pop-culture deep dive. Vivid storytelling, quick scene shifts, engaging payoff.",
    "History, Unpacked": "Mind-blowing US/world facts & real documented history. Open with an unexpected real twist and build to a memorable payoff.",
}

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]

GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]

OPENROUTER_MODELS = [
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3-ultra:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "openrouter/auto",
]


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_json_strict(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.MULTILINE).strip()
    # Extract outermost JSON object if model added brief preamble text
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    data = json.loads(cleaned)
    if not isinstance(data, dict) or not data.get("scenes"):
        raise ValueError("LLM returned empty or invalid scenes JSON.")
    return data


def _fetch_currents_news(topic: str, limit: int = 4) -> tuple[list[str], list[str]]:
    """Optional real-time US/English news headlines via Currents API (250 req/day free)."""
    api_key = os.environ.get("CURRENTS_API_KEY", "").strip()
    if not api_key:
        return [], []
    lines: list[str] = []
    urls: list[str] = []
    try:
        r = requests.get(
            "https://api.currentsapi.services/v1/search",
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT},
            params={"keywords": topic, "language": "en", "page_size": limit},
            timeout=10,
        )
        if r.status_code != 200:
            return [], []
        for item in (r.json().get("news") or [])[:limit]:
            title = _strip_html(item.get("title", ""))
            desc = _strip_html(item.get("description", ""))
            pub = _strip_html(item.get("published", ""))[:16]
            link = (item.get("url") or "").strip()
            if not title:
                continue
            line = f"- [Currents News | {pub}] {title}"
            if desc and desc.lower() != title.lower():
                line += f" — {desc[:240]}"
            lines.append(line)
            if link:
                urls.append(f"Currents source: {link}")
    except Exception as exc:
        print(f"[script_writer] Currents API skipped: {exc}")
    return lines, urls


def _fetch_newsdata_news(topic: str, limit: int = 4) -> tuple[list[str], list[str]]:
    """Optional structured US news backup via NewsData.io (200 credits/day free)."""
    api_key = os.environ.get("NEWSDATA_API_KEY", "").strip()
    if not api_key:
        return [], []
    lines: list[str] = []
    urls: list[str] = []
    try:
        r = requests.get(
            "https://newsdata.io/api/1/latest",
            headers={"X-ACCESS-KEY": api_key, "User-Agent": USER_AGENT},
            params={"q": topic, "country": "us", "language": "en"},
            timeout=10,
        )
        if r.status_code != 200:
            return [], []
        for item in (r.json().get("results") or [])[:limit]:
            title = _strip_html(item.get("title", ""))
            desc = _strip_html(item.get("description", ""))
            src = _strip_html(item.get("source_name") or item.get("source_id") or "NewsData US")
            pub = _strip_html(item.get("pubDate", ""))[:16]
            link = (item.get("link") or "").strip()
            if not title:
                continue
            line = f"- [{src} | {pub}] {title}"
            if desc and desc.lower() != title.lower():
                line += f" — {desc[:240]}"
            lines.append(line)
            if link:
                urls.append(f"{src}: {link}")
    except Exception as exc:
        print(f"[script_writer] NewsData.io skipped: {exc}")
    return lines, urls


def fetch_verified_sources(topic: str, max_news: int = 8) -> tuple[str, list[str]]:
    """Fetches real US news headlines/snippets + Wikipedia intro paragraphs (₹0, no API key)."""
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

    # Enrich/fallback with Currents API (real-time) and NewsData.io (US backup)
    if len(chunks) < 6:
        c_lines, c_urls = _fetch_currents_news(topic, limit=4)
        chunks.extend(c_lines)
        for u in c_urls:
            if len(source_urls) < 8:
                source_urls.append(u)
    if len(chunks) < 6:
        n_lines, n_urls = _fetch_newsdata_news(topic, limit=4)
        chunks.extend(n_lines)
        for u in n_urls:
            if len(source_urls) < 8:
                source_urls.append(u)

    if not chunks:
        return (
            "NO LIVE SOURCES FOUND. Stick strictly to widely established, verifiable facts. Do NOT invent specific percentages, dates, benchmarks, or dollar figures.",
            [],
        )

    return "\n".join(chunks), source_urls


def _call_gemini(prompt: str, temperature: float) -> tuple[dict, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")
    client = genai.Client(api_key=api_key)
    primary = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    models = [primary] + [m for m in GEMINI_MODELS if m != primary]
    last_err = None

    for model_name in models:
        for attempt in range(1, 3):
            try:
                cfg_kwargs = {"response_mime_type": "application/json"}
                if "3.5-flash-lite" not in model_name:
                    cfg_kwargs["temperature"] = temperature
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                return _parse_json_strict(resp.text or ""), f"gemini:{model_name}"
            except Exception as exc:
                last_err = exc
                if "404" in str(exc) or "NOT_FOUND" in str(exc):
                    break
                time.sleep(attempt * 2)
    raise RuntimeError(f"Gemini failed: {last_err}")


def _call_openai_compat(
    base_url: str,
    api_key: str,
    models: list[str],
    prompt: str,
    temperature: float,
    provider_label: str,
    extra_headers: dict | None = None,
) -> tuple[dict, str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    last_err = None

    for model_name in models:
        try:
            payload = {
                "model": model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a precision JSON generator. Respond ONLY with valid JSON matching the requested schema.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": temperature,
            }
            r = requests.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json=payload,
                timeout=45,
            )
            if r.status_code in (400, 404):
                last_err = f"{r.status_code}: {r.text[:160]}"
                continue
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            return _parse_json_strict(content), f"{provider_label}:{model_name}"
        except Exception as exc:
            last_err = exc
            time.sleep(1.5)
    raise RuntimeError(f"{provider_label} failed: {last_err}")


def _call_groq(prompt: str, temperature: float) -> tuple[dict, str]:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not set")
    return _call_openai_compat(
        "https://api.groq.com/openai/v1", api_key, GROQ_MODELS, prompt, temperature, "groq"
    )


def _call_openrouter(prompt: str, temperature: float) -> tuple[dict, str]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")
    return _call_openai_compat(
        "https://openrouter.ai/api/v1",
        api_key,
        OPENROUTER_MODELS,
        prompt,
        temperature,
        "openrouter",
        extra_headers={
            "HTTP-Referer": "https://ikr2008.github.io/Aetherstudio/",
            "X-Title": "AetherStudio US Autopilot",
        },
    )


def _call_cloudflare_llm(prompt: str, temperature: float) -> tuple[dict, str]:
    account_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError("CF_ACCOUNT_ID/CF_API_TOKEN not set")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    r = requests.post(
        url,
        headers=headers,
        json={
            "messages": [
                {"role": "system", "content": "Respond ONLY with valid JSON."},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
        },
        timeout=45,
    )
    r.raise_for_status()
    result_text = (r.json().get("result") or {}).get("response", "")
    return _parse_json_strict(result_text), "cloudflare:llama-3.3-70b"


def _available_providers() -> list[tuple[str, callable]]:
    providers = []
    if os.environ.get("GEMINI_API_KEY", "").strip():
        providers.append(("gemini", _call_gemini))
    if os.environ.get("GROQ_API_KEY", "").strip():
        providers.append(("groq", _call_groq))
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        providers.append(("openrouter", _call_openrouter))
    if os.environ.get("CF_ACCOUNT_ID", "").strip() and os.environ.get("CF_API_TOKEN", "").strip():
        providers.append(("cloudflare", _call_cloudflare_llm))
    return providers


def call_smart_llm(prompt: str, temperature: float, prefer_order: list[str] | None = None) -> tuple[dict, str]:
    """Routes to the best available free LLM API based on task preference order."""
    available = dict(_available_providers())
    if not available:
        raise RuntimeError(
            "No LLM API key found. Add GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY in GitHub Secrets."
        )

    order = [p for p in (prefer_order or []) if p in available]
    for p in available:
        if p not in order:
            order.append(p)

    errors = []
    for name in order:
        try:
            data, used_tag = available[name](prompt, temperature)
            print(f"[script_writer] LLM routed -> {used_tag}")
            return data, used_tag
        except Exception as exc:
            print(f"[script_writer] Provider '{name}' failed: {str(exc)[:140]}")
            errors.append(f"{name}: {str(exc)[:100]}")

    raise RuntimeError("All configured LLM providers failed -> " + " | ".join(errors))


def audit_script_facts(
    draft: dict,
    verified_context: str,
    draft_provider: str,
) -> tuple[dict, str]:
    """Pass 2 (temperature=0.0): prefers a DIFFERENT provider for genuine cross-model fact-checking."""
    draft_root = draft_provider.split(":")[0]
    audit_order = [p for p in ["groq", "openrouter", "gemini", "cloudflare"] if p != draft_root] + [draft_root]

    audit_prompt = f"""You are a strict fact-checker. Audit the draft YouTube script JSON against VERIFIED SOURCES ONLY.

VERIFIED SOURCES:
{verified_context}

DRAFT SCRIPT JSON:
{json.dumps(draft, ensure_ascii=False)}

STRICT AUDIT RULES:
1. Check EVERY number, percentage, date, version number, price, and feature claim in every scene's `narration`, `title`, and `description`.
2. If a specific claim or number is NOT directly supported by VERIFIED SOURCES (or indisputable common knowledge), REMOVE or rewrite it into a safe, accurate, general statement.
3. NEVER allow first-person corporate voice like "our internal benchmarks" or "we launched." Always write as an independent commentator.
4. Make sure every scene's `narration` is a complete, clean sentence ending cleanly — NEVER cut off mid-sentence or repeat the opening hook abruptly.
5. ALWAYS keep exact product names, brand names, company names, and concrete features that appear in VERIFIED SOURCES — never water them down into vague words like "a device" or "the product."
6. Keep the same scene count, `visual_query`, `visual_type`, and exact JSON schema. Return ONLY the audited valid JSON."""

    try:
        return call_smart_llm(audit_prompt, temperature=0.0, prefer_order=audit_order)
    except Exception as exc:
        print(f"[script_writer] Fact-audit pass skipped ({exc}); using guarded draft.")
        return draft, f"skipped({draft_provider})"



def choose_best_brain(topic: str, verified_context: str, channel: str, is_short: bool) -> tuple[list[str], str]:
    """Dynamically inspects EACH video's topic + source depth to pick the best primary AI & 2 backups."""
    blob = f"{topic} {channel}".lower()

    deep_research_kw = {
        "history", "ancient", "century", "war", "apollo", "artemis", "nasa",
        "mission", "mystery", "discovered", "origin", "timeline", "empire",
        "biography", "science", "documentary", "space", "moon", "mars",
    }
    fast_viral_kw = {
        "leak", "leaked", "launch", "launched", "update", "snapdragon", "qualcomm",
        "iphone", "apple", "samsung", "galaxy", "android", "nvidia", "ai", "game",
        "gaming", "gta", "trailer", "breaking", "announced", "vs", "ban", "viral",
    }
    analytical_kw = {
        "money", "stock", "market", "billion", "million", "price", "cost", "tax",
        "economy", "recession", "fed", "bank", "invest", "salary", "debt", "profit",
        "law", "policy", "rule", "secret", "truth", "why", "crash", "inflation",
    }

    deep_score = sum(1 for k in deep_research_kw if k in blob) + (2 if not is_short else 0) + (1 if len(verified_context) > 2200 else 0)
    fast_score = sum(1 for k in fast_viral_kw if k in blob) + (1 if is_short else 0)
    anal_score = sum(1 for k in analytical_kw if k in blob)

    if deep_score >= fast_score and deep_score >= anal_score and deep_score > 0:
        return (
            ["gemini", "groq", "openrouter", "cloudflare"],
            f"Gemini primary (deep research/long-context score={deep_score}); Groq & OpenRouter backups",
        )
    if anal_score > fast_score and anal_score > 0:
        return (
            ["openrouter", "groq", "gemini", "cloudflare"],
            f"OpenRouter primary (analytical/finance reasoning score={anal_score}); Groq & Gemini backups",
        )
    return (
        ["groq", "openrouter", "gemini", "cloudflare"],
        f"Groq primary (fast breaking/viral pacing score={fast_score}); OpenRouter & Gemini backups",
    )


def generate_viral_script(
    topic: str,
    channel: str = "Tech Briefing",
    video_format: str = "shorts_9_16",
    brain_rules: str | None = None,
) -> dict:
    """Generates a cross-verified, high-retention script with smart per-scene visual routing."""
    verified_context, source_urls = fetch_verified_sources(topic)
    print(f"[script_writer] Loaded {verified_context.count(chr(10)) + 1} verified source lines for: {topic}")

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
- BANNED openings: slow poetic intros, biography openings, "Hey guys", "Welcome back", "In today's video".
- Lead with WHY a scrolling American should stop RIGHT NOW (conflict, shocking real number from sources, unexpected twist, or direct impact).
- Brainstorm 5 completely different hooks and pick the single sharpest one.

SMART VISUAL ROUTING (`visual_type` + `visual_query` FOR EVERY SCENE):
Pick the BEST `visual_type` for each individual shot so our renderer uses the strongest website:
- `"space_nasa"`: rockets, planets, galaxies, Mars, Moon, satellites, astronauts, solar flares, weather from space (NASA public domain library).
- `"real_photo"`: specific real brands, chips, phones, people, buildings, cities, historical events (e.g. "Qualcomm Snapdragon", "Traverse City blizzard", "iPhone 17").
- `"stock_video"`: real-world action/motion shots that stock video libraries nail (e.g. "heavy snow storm", "highway traffic night", "person typing laptop", "ocean waves").
- `"aesthetic_photo"`: clean editorial/mood/lifestyle/finance visuals (e.g. "wall street skyscrapers", "minimal desk setup").
- `"ai_art"`: ONLY for abstract/imaginary/conceptual shots that cannot exist in real photos.

STRICT ACCURACY RULES:
1. Target a **United States audience** (punchy American English, USD $, relatable US context).
2. 100% original commentary — never copy headlines verbatim.
3. FACT LOCK: ONLY mention statistics, percentages, dates, version numbers, pricing, or feature details explicitly present in VERIFIED LIVE SOURCES above.
4. Every scene's `narration` MUST be a complete, crisp sentence ending cleanly with punctuation.
5. Return ONLY valid JSON matching this exact schema:
{{
  "title": "string",
  "description": "string",
  "tags": ["string"],
  "hook_candidates": ["string", "string", "string", "string", "string"],
  "selected_hook": "string (ultra-punchy <= 10-word curiosity-gap opening line)",
  "hook_banner": "string (3-5 ALL-CAPS words for 0:00-0:03 top headline card, e.g. NASA'S SECRET MOON KICK)",
  "rehook_banner": "string (2-4 ALL-CAPS words for mid-video twist badge, e.g. THE HIDDEN CATCH)",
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
      "visual_type": "real_photo | space_nasa | stock_video | aesthetic_photo | ai_art",
      "is_rehook": false,
      "visual_query": "short specific search query matching visual_type",
      "mood": "energetic | suspense | inspiring | analytical"
    }}
  ]
}}"""

    draft_order, route_reason = choose_best_brain(topic, verified_context, channel, is_short)
    print(f"[script_writer] Dynamic Brain Choice: {route_reason}")
    draft, draft_provider = call_smart_llm(
        draft_prompt, temperature=0.35, prefer_order=draft_order
    )
    final_data, audit_provider = audit_script_facts(draft, verified_context, draft_provider)

    final_data["topic"] = topic
    final_data["llm_router"] = {
        "draft_provider": draft_provider,
        "audit_provider": audit_provider,
        "route_reason": route_reason,
    }

    desc = (final_data.get("description") or "").strip()
    footer_lines = ["", "Media attributions listed in metadata manifest (NASA, Wikimedia Commons, Coverr, Unsplash, Pixabay, Openverse)."]
    if source_urls:
        footer_lines.append("")
        footer_lines.append("Sources:")
        footer_lines.extend(source_urls)
    final_data["description"] = (desc + "\n" + "\n".join(footer_lines)).strip()

    return final_data

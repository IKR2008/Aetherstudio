"""Original US-audience viral script generator using Gemini Free Tier (google-genai)."""

import json
import os
import re
from google import genai
from google.genai import types

DEFAULT_BRAIN_RULES = {
    "Tech Briefing": "Fast-paced US tech & AI explainer. Use concrete numbers, bold contrasts, no filler intros, American English.",
    "Money, Decoded": "Clear US personal finance & business breakdown. Use USD ($), relatable American examples, high-retention curiosity gap.",
    "Pixel Lore": "Energetic US gaming & pop-culture deep dive. Vivid storytelling, quick scene shifts, engaging cliffhanger.",
    "History, Unpacked": "Mind-blowing US/world facts & hidden history. Open with an unexpected twist and build to a memorable payoff.",
}


def generate_viral_script(
    topic: str,
    channel: str = "Tech Briefing",
    video_format: str = "shorts_9_16",
    brain_rules: str | None = None,
) -> dict:
    """Generates a 100% original, copyright-safe, high-retention script tailored to a US audience."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing. Get a free key at https://aistudio.google.com/apikey")

    client = genai.Client(api_key=api_key)
    rules = brain_rules or DEFAULT_BRAIN_RULES.get(channel, DEFAULT_BRAIN_RULES["Tech Briefing"])
    is_short = video_format == "shorts_9_16"

    format_spec = (
        """FORMAT: YouTube Short (9:16 vertical), target duration 42-52 seconds (115-135 spoken words total).
- Create 10-14 rapid scenes (each 3 to 4.5 seconds) so visuals switch constantly for high retention.
- Make the final sentence seamlessly loop back into the first hook sentence to boost rewatches."""
        if is_short
        else """FORMAT: YouTube Long-Form Video (16:9 horizontal), target duration 3 to 5 minutes (450-700 spoken words total).
- Structure into a punchy Hook + 4 clear Chapters + Outro CTA.
- Create 24-35 visual scenes (each 6 to 9 seconds) with clear chapter titles."""
    )

    prompt = f"""You are an elite US YouTube retention writer for the channel "{channel}".
Channel Brain Rules: {rules}

TOPIC: "{topic}"

{format_spec}

STRICT REQUIREMENTS:
1. Target a **United States audience** (natural American English, USD $, US cultural context).
2. 100% original, transformative commentary and analysis — never copy news articles verbatim.
3. First, brainstorm 5 different 3-second scroll-stopping hooks (curiosity gap, shocking number, bold contrast, instant payoff, pattern interrupt) and pick the strongest one. NEVER start with "Hey guys", "Welcome back", or "In today's video".
4. Every scene MUST include a concrete, copyright-free stock video search query (`visual_query`) of 2-4 words that works well on Pexels/Pixabay (e.g., "stock market chart", "futuristic server room", "person typing laptop", "new york skyline").
5. Provide accurate, non-clickbait YouTube metadata (Title under 68 chars, Description with natural keywords, 8-12 US tags).
6. Return ONLY valid JSON matching this exact schema:
{{
  "title": "string",
  "description": "string",
  "tags": ["string"],
  "hook_candidates": ["string", "string", "string", "string", "string"],
  "selected_hook": "string",
  "self_audit": {{
    "hook_strength": 92,
    "originality_score": 97,
    "fact_confidence": 90,
    "retention_pacing": 94,
    "notes": "string"
  }},
  "scenes": [
    {{
      "scene_number": 1,
      "chapter": "Hook",
      "narration": "Spoken line for this scene.",
      "visual_query": "2-4 word stock video search query",
      "mood": "energetic | suspense | inspiring | analytical"
    }}
  ]
}}"""

    response = client.models.generate_content(
        model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.8,
        ),
    )

    raw_text = (response.text or "").strip()
    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.MULTILINE)
    data = json.loads(raw_text)

    if not data.get("scenes"):
        raise ValueError("Gemini returned an empty scene list.")
    return data

"""Context-aware American English TTS text normalizer (Ultimate v9.0).

Converts Roman numerals, decades, historical/modern years, USD shorthand, units, and
US time zones into natural spoken American English WITHOUT mangling product model
numbers (e.g. 'RTX 2020', 'Model 1900', '$1999', '#1984').
"""
from __future__ import annotations

import re

ROMAN_MAP = {
    "I": "1", "II": "2", "III": "3", "IV": "4", "V": "5",
    "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10",
}

_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_TEENS = [
    "ten", "eleven", "twelve", "thirteen", "fourteen",
    "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

# Prefixes indicating a 4-digit number is a product/model/code/price rather than a calendar year
_MODEL_PREFIXES = (
    "rtx", "gtx", "rx", "model", "series", "type", "class", "code", "error", "port",
    "flight", "route", "highway", "interstate", "unit", "room", "apt", "suite",
    "boeing", "airbus", "cessna", "pixel", "iphone", "galaxy", "ryzen", "core",
    "version", "build", "patch", "no", "number", "num",
)

_DECADE_WORDS = {
    "1920": "nineteen twenties", "1930": "nineteen thirties", "1940": "nineteen forties",
    "1950": "nineteen fifties", "1960": "nineteen sixties", "1970": "nineteen seventies",
    "1980": "nineteen eighties", "1990": "nineteen nineties",
    "2000": "two thousands", "2010": "twenty tens", "2020": "twenty twenties",
}


def _speak_year_digits(year_str: str) -> str:
    y = int(year_str)
    if 2000 <= y <= 2009:
        return f"two thousand {_ONES[y - 2000]}".strip()
    century_prefix = {
        17: "seventeen",
        18: "eighteen",
        19: "nineteen",
        20: "twenty",
    }.get(y // 100)
    if not century_prefix:
        return year_str
    yy = y % 100
    if yy == 0:
        return f"{century_prefix} hundred"
    if yy < 10:
        return f"{century_prefix} oh {_ONES[yy]}"
    if yy < 20:
        return f"{century_prefix} {_TEENS[yy - 10]}"
    t_word = _TENS[yy // 10]
    o_word = _ONES[yy % 10]
    return f"{century_prefix} {t_word} {o_word}".strip()


def _is_model_or_currency_context(full_text: str, start_idx: int) -> bool:
    before = full_text[max(0, start_idx - 20):start_idx]
    if re.search(r"[$€£¥#]\s*$", before):
        return True
    prev_word_m = re.search(r"([A-Za-z]+)\s*[-:]?\s*$", before)
    if prev_word_m and prev_word_m.group(1).lower() in _MODEL_PREFIXES:
        return True
    return False


def clean_tts_text(text: str) -> str:
    """Normalizes narration text for natural American Kokoro-82M & Edge-TTS speech."""
    out = str(text or "")

    # 1. Roman numerals after known mission/series words ("Artemis II" -> "Artemis 2")
    roman_pat = re.compile(
        r"\b(Artemis|Apollo|Gemini|Voyager|Pioneer|World War|Phase|Part|Chapter|Mark|Gen|Tier|Stage|Version|Episode|Season)\s+(I|II|III|IV|V|VI|VII|VIII|IX|X)\b"
    )
    out = roman_pat.sub(lambda m: f"{m.group(1)} {ROMAN_MAP.get(m.group(2), m.group(2))}", out)
    out = re.sub(
        r"\b(and|to|through|vs\.?)\s+(II|III|IV|V|VI|VII|VIII|IX|X)\b",
        lambda m: f"{m.group(1)} {ROMAN_MAP.get(m.group(2), m.group(2))}",
        out,
    )

    # 2. Natural spoken decades (1920s-2020s)
    out = re.sub(
        r"\b(19[2-9]0|20[0-2]0)'?s\b",
        lambda m: _DECADE_WORDS[m.group(1)],
        out,
        flags=re.IGNORECASE,
    )

    # 3. Context-aware calendar years (1700-2029) — skips model numbers, codes & prices
    def _year_repl(m: re.Match) -> str:
        if _is_model_or_currency_context(out, m.start()):
            return m.group(0)
        return _speak_year_digits(m.group(1))

    out = re.sub(r"\b(1[789][0-9]{2}|20[12][0-9])\b", _year_repl, out)

    # 4. Money, percentages, units & US broadcast shorthand
    # Handle written-out "$200 billion" / "$4.5 million" BEFORE shorthand so Kokoro never says "dollar 200 billion"
    _unit_map = {"t": "trillion", "trillion": "trillion", "b": "billion", "billion": "billion",
                 "m": "million", "million": "million", "k": "thousand", "thousand": "thousand"}

    def _speak_money(m: re.Match) -> str:
        num = m.group(1)
        unit = _unit_map[m.group(2).lower()]
        after = out[m.end():m.end() + 24].lstrip()
        # Singular adjective before a noun ("The $200B gaming market" -> "200 billion dollar gaming market")
        # Plural before punctuation, end of sentence, or prepositions/verbs ("surpassed $200 billion in 2025")
        plural_followers = ("in ", "on ", "at ", "by ", "for ", "to ", "from ", "and ", "or ", "but ", "a ", "per ", "each", "last", "next", "this", "every", "with", "since", "over", "under")
        is_adj = bool(after) and after[0].isalpha() and not after.lower().startswith(plural_followers)
        return f"{num} {unit} {'dollar' if is_adj else 'dollars'}"

    out = re.sub(
        r"\$(\d+(?:,\d{3})*(?:\.\d+)?)\s*(trillion|billion|million|thousand|[TtBbMmKk])\b",
        _speak_money,
        out,
    )
    out = re.sub(r"(\d+(?:\.\d+)?)%", r"\1 percent", out)
    out = re.sub(r"(\d+(?:\.\d+)?)\s*°\s*F\b", r"\1 degrees Fahrenheit", out)
    out = re.sub(r"(\d+(?:\.\d+)?)\s*°\s*C\b", r"\1 degrees Celsius", out)
    out = re.sub(r"\bkm/h\b", "kilometers per hour", out, flags=re.IGNORECASE)
    out = re.sub(r"\bmph\b", "miles per hour", out, flags=re.IGNORECASE)
    out = re.sub(r"\bU\.S\.\b", "US", out)
    out = re.sub(r"\bEST\b", "Eastern Time", out)
    out = re.sub(r"\bPST\b", "Pacific Time", out)
    out = re.sub(r"\bCST\b", "Central Time", out)
    out = re.sub(r"\bMST\b", "Mountain Time", out)
    # 5. Sports acronyms & natural spoken ordinals
    out = re.sub(r"\bUEFA\b", "you-ay-fuh", out)
    out = re.sub(r"\bFIFA\b", "fee-fuh", out)
    out = re.sub(r"\bNCAA\b", "N C double A", out)
    out = re.sub(r"\bUConn\b", "You-Conn", out, flags=re.IGNORECASE)
    out = re.sub(r"\bA&M\b", "A and M", out)

    def _speak_hundred_ordinal(m: re.Match) -> str:
        n = int(m.group(1))
        rem = n % 100
        if rem == 0 or n >= 1000:
            return m.group(0)
        hundreds = _ONES[n // 100] + " hundred"
        ord_ones = {
            1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
            6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth",
        }
        ord_teens = {
            10: "tenth", 11: "eleventh", 12: "twelfth", 13: "thirteenth",
            14: "fourteenth", 15: "fifteenth", 16: "sixteenth", 17: "seventeenth",
            18: "eighteenth", 19: "nineteenth",
        }
        if rem in ord_ones:
            tail = ord_ones[rem]
        elif rem in ord_teens:
            tail = ord_teens[rem]
        else:
            t_w = _TENS[rem // 10]
            o_r = rem % 10
            tail = f"{t_w} {ord_ones[o_r]}" if o_r else (t_w[:-1] + "ieth" if t_w.endswith("y") else t_w + "th")
        return f"{hundreds} and {tail}"

    out = re.sub(r"\b([1-9][0-9]{2})(?:st|nd|rd|th)\b", _speak_hundred_ordinal, out)
    return out

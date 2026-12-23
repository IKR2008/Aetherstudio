"""Modular American Neural Voice (Kokoro-82M / Edge-TTS) & Procedural SFX Engine (Ultimate v9.1)."""
from __future__ import annotations

import asyncio
import math
import re
import struct
import wave
from pathlib import Path
from typing import Callable

import edge_tts
from tts_normalizer import clean_tts_text

US_VOICES = {
    "andrew": "en-US-AndrewMultilingualNeural",
    "christopher": "en-US-ChristopherNeural",
    "ava": "en-US-AvaMultilingualNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "jenny": "en-US-JennyNeural",
}

_KOKORO_ENGINE = None
_KOKORO_TRIED = False
_KOKORO_VOICES = {
    "andrew": "am_michael",
    "en-us-andrewnmultilingualneural": "am_michael",
    "en-us-andrewmultilingualneural": "am_michael",
    "christopher": "am_onyx",
    "en-us-christopherneural": "am_onyx",
    "brian": "am_adam",
    "en-us-brianneural": "am_adam",
    "ava": "af_heart",
    "en-us-avaneural": "af_heart",
    "jenny": "af_bella",
    "en-us-jennyneural": "af_bella",
}


def get_kokoro_engine():
    global _KOKORO_ENGINE, _KOKORO_TRIED
    if _KOKORO_TRIED:
        return _KOKORO_ENGINE
    _KOKORO_TRIED = True
    try:
        from kokoro_onnx import Kokoro
        cache_dir = Path.home() / ".cache" / "kokoro"
        model_p = cache_dir / "kokoro-v1.0.onnx"
        voices_p = cache_dir / "voices-v1.0.bin"
        if model_p.exists() and voices_p.exists():
            _KOKORO_ENGINE = Kokoro(str(model_p), str(voices_p))
            print("[audio] Voice engine: Kokoro-82M (Apache 2.0 Commercial)")
    except Exception as exc:
        print(f"[audio] Kokoro-82M unavailable ({exc}); falling back to Edge-TTS")
    return _KOKORO_ENGINE


def map_kokoro_voice(voice_name: str) -> str:
    low = (voice_name or "andrew").strip().lower()
    if low.startswith("kokoro:"):
        low = low[len("kokoro:"):].strip()
    if low.startswith(("am_", "af_", "bm_", "bf_")):
        return low
    for k, v in _KOKORO_VOICES.items():
        if k in low:
            return v
    return "am_michael"


async def synthesize_voice_with_timings(
    text: str,
    active_voice: str,
    out_mp3: Path,
    ffmpeg_runner: Callable[[list[str]], None],
) -> tuple[list[dict], str]:
    """Primary: Kokoro-82M (Apache 2.0 commercial US neural voice). Fallback: Edge-TTS."""
    spoken_text = clean_tts_text(text)

    kokoro = get_kokoro_engine()
    if kokoro is not None:
        k_voice = map_kokoro_voice(active_voice)
        try:
            import soundfile as sf
            samples, sample_rate = kokoro.create(spoken_text, voice=k_voice, speed=1.16, lang="en-us")
            tmp_wav = out_mp3.with_suffix(".kokoro.wav")
            sf.write(str(tmp_wav), samples, sample_rate)
            ffmpeg_runner(["-i", str(tmp_wav), "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3)])
            if out_mp3.exists() and out_mp3.stat().st_size > 1_000:
                return [], f"kokoro:{k_voice}"
        except Exception as exc:
            print(f"[audio] Kokoro line failed ({exc}); using Edge-TTS fallback")

    attempts = [active_voice, active_voice, active_voice, US_VOICES["christopher"], US_VOICES["ava"]]
    last_error: Exception | None = None
    for idx, voice in enumerate(attempts):
        try:
            communicate = edge_tts.Communicate(
                spoken_text, voice=voice, rate="+14%", boundary="WordBoundary"
            )
            word_timings = []
            with open(out_mp3, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        word_timings.append(
                            {
                                "word": chunk["text"],
                                "start": start_s,
                                "end": start_s + max(0.08, dur_s),
                            }
                        )
            if out_mp3.exists() and out_mp3.stat().st_size > 1_000:
                return word_timings, voice
        except Exception as exc:
            last_error = exc
            wait_s = min(6, (idx + 1) * 1.5)
            print(f"[audio] Edge-TTS retry {idx + 1}/{len(attempts)} on {voice} ({exc}); waiting {wait_s:.1f}s...")
            await asyncio.sleep(wait_s)

    raise RuntimeError(f"Edge-TTS failed after retries: {last_error}")


def estimate_word_timings(text: str, duration: float) -> list[dict]:
    words = [w.strip() for w in re.split(r"\s+", text.strip()) if w.strip()]
    if not words:
        return []
    weights = [max(1, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_w = float(sum(weights))
    cursor = 0.0
    timings = []
    for word, weight in zip(words, weights):
        dur = (weight / total_w) * duration
        timings.append({"word": word, "start": cursor, "end": cursor + max(0.08, dur)})
        cursor += dur
    return timings


def generate_ambient_bed_wav(out_wav: Path, duration: float, sample_rate: int = 48000) -> None:
    """Synthesizes a modern 122 BPM cinematic tension pulse bed (energetic, original, 100% copyright-free)."""
    total_samples = max(sample_rate, int(math.ceil((duration + 1.0) * sample_rate)))
    # Punchy dark cinematic D-minor9 + driving 122 BPM eighth-note pulse
    tones = [
        (73.42, 0.28, 0.18),   # D2 sub
        (110.00, 0.22, 0.14),  # A2 fifth
        (146.83, 0.16, 0.22),  # D3 octave
        (174.61, 0.12, 0.16),  # F3 minor 3rd
        (220.00, 0.10, 0.25),  # A3
        (329.63, 0.06, 0.19),  # E4 tension 9th
    ]
    bpm = 122.0
    beat_hz = bpm / 60.0
    fade_samples = int(min(1.0, duration * 0.12) * sample_rate)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        chunk_size = 4800
        for start in range(0, total_samples, chunk_size):
            end = min(total_samples, start + chunk_size)
            frames = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                env = 1.0
                if i < fade_samples:
                    env = i / max(1, fade_samples)
                elif i > total_samples - fade_samples:
                    env = max(0.0, (total_samples - i) / max(1, fade_samples))

                # Rhythmic 122 BPM pumping sub-pulse + soft kick thump on beats
                beat_phase = (t * beat_hz) % 1.0
                eighth_phase = (t * beat_hz * 2.0) % 1.0
                pulse = 0.62 + 0.38 * math.exp(-eighth_phase * 5.0)
                kick = 0.22 * math.exp(-beat_phase * 18.0) * math.sin(2.0 * math.pi * (95.0 * math.exp(-beat_phase * 6.0)) * beat_phase)

                l_val = kick
                r_val = kick
                for idx, (freq, amp, lfo_hz) in enumerate(tones):
                    breath = 0.78 + 0.22 * math.sin(2.0 * math.pi * lfo_hz * t + idx)
                    l_val += math.sin(2.0 * math.pi * freq * t) * amp * breath * pulse
                    r_val += math.sin(2.0 * math.pi * (freq * 1.003) * t + 0.35) * amp * breath * pulse

                scale = 0.115 * env
                il = max(-32767, min(32767, int(l_val * scale * 32767)))
                ir = max(-32767, min(32767, int(r_val * scale * 32767)))
                frames.extend(struct.pack("<hh", il, ir))
            wf.writeframes(bytes(frames))


def generate_retention_sfx_wav(out_wav: Path, duration: float, hit_times: list[float]) -> None:
    """Synthesizes crisp original 48 kHz stereo hook pop + mid-video re-hook riser/impact SFX."""
    sr = 48000
    total_samples = max(sr, int(math.ceil((duration + 0.4) * sr)))
    buf = [0.0] * total_samples

    for idx, t_hit in enumerate(hit_times):
        if t_hit < 0 or t_hit >= duration:
            continue
        center = int(t_hit * sr)
        if idx > 0:
            riser_len = int(0.28 * sr)
            for k in range(riser_len):
                pos = center - riser_len + k
                if 0 <= pos < total_samples:
                    p = k / max(1, riser_len)
                    freq = 220.0 + 950.0 * (p ** 2)
                    buf[pos] += (p ** 2) * 0.08 * math.sin(2.0 * math.pi * freq * (k / sr))
        pop_len = int(0.26 * sr)
        for k in range(pop_len):
            pos = center + k
            if 0 <= pos < total_samples:
                t = k / sr
                env = math.exp(-t * 14.0)
                boost = 1.35 if idx == 0 else 1.0
                sub = 0.24 * boost * env * math.sin(2.0 * math.pi * (135.0 * math.exp(-t * 5.0)) * t)
                click = 0.11 * boost * math.exp(-t * 55.0) * math.sin(2.0 * math.pi * 1200.0 * t)
                buf[pos] += sub + click

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for sample in buf:
            val = int(max(-0.85, min(0.85, sample)) * 32767)
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))

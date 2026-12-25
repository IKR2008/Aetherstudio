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


# Dynamic per-scene vocal prosody: breaks flat single-pitch TTS into energetic YouTube creator delivery
SCENE_PROSODY = {
    "hook":      {"speed": 1.24, "pitch": 1.060, "edge_rate": "+20%", "edge_pitch": "+6Hz", "lead_pad": 0.015, "tail_pad": 0.055},
    "energetic": {"speed": 1.21, "pitch": 1.040, "edge_rate": "+17%", "edge_pitch": "+4Hz", "lead_pad": 0.018, "tail_pad": 0.05},
    "rehook":    {"speed": 1.08, "pitch": 0.955, "edge_rate": "+6%",  "edge_pitch": "-5Hz", "lead_pad": 0.160, "tail_pad": 0.075},
    "cta":       {"speed": 1.16, "pitch": 1.032, "edge_rate": "+13%", "edge_pitch": "+4Hz", "lead_pad": 0.020, "tail_pad": 0.34},
    "body":      {"speed": 1.17, "pitch": 1.012, "edge_rate": "+14%", "edge_pitch": "+1Hz", "lead_pad": 0.018, "tail_pad": 0.05},
}


def build_vocal_prosody_filter(scene_role: str = "body", sample_rate: int = 24000) -> str:
    """Builds FFmpeg broadcast vocal EQ + subtle pitch/tempo prosody shift for energetic creator tone."""
    cfg = SCENE_PROSODY.get(scene_role, SCENE_PROSODY["body"])
    pitch = float(cfg["pitch"])
    sr = max(16000, int(sample_rate))
    shifted_sr = int(round(sr * pitch))
    inv_tempo = max(0.85, min(1.18, 1.0 / pitch))
    # Subtle pitch contour + crisp YouTube creator presence boost (3.2kHz air + 140Hz chest warmth)
    chain = [
        f"asetrate={shifted_sr}",
        f"aresample={sr}",
        f"atempo={inv_tempo:.4f}",
        "highpass=f=85",
        "equalizer=f=140:t=q:w=1.0:g=2.0",
        "equalizer=f=3200:t=q:w=1.2:g=3.2",
        "acompressor=threshold=-18dB:ratio=2.6:attack=8:release=90:makeup=1.5",
    ]
    if scene_role == "rehook":
        # 160ms dramatic silence beat right before the twist so tension snaps!
        chain.insert(0, "adelay=160|160")
    if scene_role == "cta":
        chain.append("apad=pad_dur=0.32")
    return ",".join(chain)


async def synthesize_voice_with_timings(
    text: str,
    active_voice: str,
    out_mp3: Path,
    ffmpeg_runner: Callable[[list[str]], None],
    scene_role: str = "body",
) -> tuple[list[dict], str]:
    """Primary: Kokoro-82M (Apache 2.0 commercial US neural voice). Fallback: Edge-TTS."""
    spoken_text = clean_tts_text(text)
    cfg = SCENE_PROSODY.get(scene_role, SCENE_PROSODY["body"])

    kokoro = get_kokoro_engine()
    if kokoro is not None:
        k_voice = map_kokoro_voice(active_voice)
        try:
            import numpy as np
            import soundfile as sf
            samples, sample_rate = kokoro.create(spoken_text, voice=k_voice, speed=cfg["speed"], lang="en-us")
            arr = np.asarray(samples, dtype=np.float32)
            # Trim dead leading/trailing silence on Kokoro PCM so captions & cuts lock tightly to speech
            if arr.size > int(sample_rate * 0.1):
                active = np.where(np.abs(arr) > 0.012)[0]
                if active.size > 0:
                    lead_pad = int(sample_rate * 0.018)
                    tail_pad = int(sample_rate * float(cfg["tail_pad"]))
                    s0 = max(0, int(active[0]) - lead_pad)
                    s1 = min(arr.size, int(active[-1]) + tail_pad)
                    arr = arr[s0:s1]
            tmp_wav = out_mp3.with_suffix(".kokoro.wav")
            sf.write(str(tmp_wav), arr, sample_rate)
            vf_audio = build_vocal_prosody_filter(scene_role=scene_role, sample_rate=int(sample_rate))
            # Write directly to 48kHz stereo PCM WAV when out_mp3 ends with .wav (zero MP3 encoder padding drift!)
            if out_mp3.suffix.lower() == ".wav":
                ffmpeg_runner(["-i", str(tmp_wav), "-af", vf_audio, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_mp3)])
            else:
                ffmpeg_runner(["-i", str(tmp_wav), "-af", vf_audio, "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3)])
            if out_mp3.exists() and out_mp3.stat().st_size > 1_000:
                return [], f"kokoro:{k_voice}"
        except Exception as exc:
            print(f"[audio] Kokoro line failed ({exc}); using Edge-TTS fallback")

    attempts = [active_voice, active_voice, active_voice, US_VOICES["christopher"], US_VOICES["ava"]]
    last_error: Exception | None = None
    for idx, voice in enumerate(attempts):
        try:
            communicate = edge_tts.Communicate(
                spoken_text, voice=voice, rate=cfg["edge_rate"], pitch=cfg["edge_pitch"], boundary="WordBoundary"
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


def _spoken_word_weight(word: str) -> float:
    """Estimates relative spoken duration using syllable/number expansion + punctuation pauses."""
    clean = re.sub(r"[^A-Za-z0-9&]", "", word)
    if not clean:
        return 1.0
    # Years (2025 -> "twenty twenty five") & big numbers take much longer than 4 letters
    if re.fullmatch(r"(?:1[789]|20)\d{2}", clean):
        base = 11.5
    elif re.fullmatch(r"\d{3,}(?:st|nd|rd|th)?", clean, re.IGNORECASE):
        base = 12.0
    elif clean.isupper() and len(clean) >= 2:
        # Acronyms like SEC, NBA, UEFA are spelled or multi-syllable
        base = max(4.5, len(clean) * 2.4)
    elif "&" in clean:
        base = max(5.5, len(clean) * 2.2)
    else:
        vowels = len(re.findall(r"[aeiouyAEIOUY]+", clean))
        base = max(2.2, vowels * 2.2 + len(clean) * 0.45)
    # Add natural Kokoro breath pauses at punctuation
    trimmed = word.rstrip(")]" + chr(34) + chr(39))
    if trimmed.endswith((".", "!", "?")):
        base += 4.2
    elif trimmed.endswith((",", ";", ":", "—", "–", "-")):
        base += 2.2
    return base


def estimate_word_timings(text: str, duration: float, lead_s: float = 0.02, tail_s: float = 0.05) -> list[dict]:
    words = [w.strip() for w in re.split(r"\s+", text.strip()) if w.strip()]
    if not words:
        return []
    usable = max(0.2, duration - lead_s - tail_s)
    if usable >= duration:
        lead_s, usable = 0.0, max(0.1, duration)
    weights = [_spoken_word_weight(w) for w in words]
    total_w = float(sum(weights))
    cursor = lead_s
    timings = []
    for word, weight in zip(words, weights):
        dur = (weight / total_w) * usable
        timings.append({"word": word, "start": cursor, "end": min(duration, cursor + max(0.08, dur))})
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

                # Thriller tension bed: double-beat heartbeat sub-thump + crisp ticking-clock pulse (builds urgency!)
                beat_phase = (t * beat_hz) % 1.0
                eighth_phase = (t * beat_hz * 2.0) % 1.0
                prog = min(1.0, t / max(1.0, duration))
                tension_lift = 0.85 + 0.35 * prog
                pulse = 0.56 + 0.44 * math.exp(-eighth_phase * 6.0)
                # Lub-dub heartbeat thump
                lub = 0.26 * math.exp(-beat_phase * 20.0) * math.sin(2.0 * math.pi * (88.0 * math.exp(-beat_phase * 6.0)) * beat_phase)
                dub_t = (beat_phase - 0.24) % 1.0
                dub = 0.16 * math.exp(-dub_t * 24.0) * math.sin(2.0 * math.pi * (72.0 * math.exp(-dub_t * 6.0)) * dub_t) if beat_phase >= 0.24 else 0.0
                # Crisp clock tick every half-beat (subtle metallic click)
                tick = 0.075 * tension_lift * math.exp(-eighth_phase * 85.0) * math.sin(2.0 * math.pi * 2400.0 * eighth_phase)

                l_val = (lub + dub) * tension_lift + tick
                r_val = (lub + dub) * tension_lift - tick * 0.6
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
    """Synthesizes clean cinematic low-pass air whoosh + subtle 58 Hz sub-bass thud (zero cartoon bloops)."""
    sr = 48000
    total_samples = max(sr, int(math.ceil((duration + 0.4) * sr)))
    buf = [0.0] * total_samples

    # Deterministic PRNG for clean filtered-noise air whoosh
    seed = 20260904
    def _rand() -> float:
        nonlocal seed
        seed = (1664525 * seed + 1013904223) & 0xFFFFFFFF
        return (seed / 0x80000000) - 1.0

    for idx, t_hit in enumerate(hit_times):
        if t_hit < 0 or t_hit >= duration:
            continue
        center = int(t_hit * sr)
        is_hook = idx == 0
        # 1. Soft filtered air-whoosh swell (160ms before hit -> 90ms after)
        whoosh_pre = int(0.16 * sr)
        whoosh_post = int(0.09 * sr)
        lp = 0.0
        for k in range(-whoosh_pre, whoosh_post):
            pos = center + k
            if 0 <= pos < total_samples:
                if k < 0:
                    p = (k + whoosh_pre) / max(1, whoosh_pre)
                    env = (p ** 2.2)
                    alpha = 0.03 + 0.14 * p
                else:
                    p = 1.0 - (k / max(1, whoosh_post))
                    env = (p ** 1.8)
                    alpha = 0.14 * p + 0.02
                lp += alpha * (_rand() - lp)
                gain = 0.14 if is_hook else 0.095
                buf[pos] += lp * env * gain
        # 2. Deep cinematic 58 Hz sub-bass thud (only on hook + major re-hook, very subtle on cuts)
        thud_len = int(0.22 * sr)
        thud_gain = 0.24 if is_hook else (0.16 if idx == 1 else 0.09)
        for k in range(thud_len):
            pos = center + k
            if 0 <= pos < total_samples:
                t = k / sr
                env = math.exp(-t * 16.0)
                freq = 72.0 * math.exp(-t * 4.5) + 38.0
                buf[pos] += thud_gain * env * math.sin(2.0 * math.pi * freq * t)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for sample in buf:
            val = int(max(-0.85, min(0.85, sample)) * 32767)
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))

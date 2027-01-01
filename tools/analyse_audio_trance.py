r"""Offline Audio-Trance Pre-Analyser for Gwendolyn + Vector Stage (CPU int8, zero GPU).

Transcribes any .mp3 / .m4a / .wav / .flac / .ogg / .opus hypno/ASMR audio track using
local faster-whisper-small.en and writes `<track_stem>.trance.json` into `trance-cache/`
with:
  - timestamped spoken segments
  - extracted trance/hypno trigger keywords for live `/stage` flashes
  - natural silence/pause windows (>= 3.0s) for Silent Conductor voice gating
  - bounded Audio-to-Vector cue hints (act, texture/focus/event)

Usage:
    ANALYSE_AUDIO_TRANCE.cmd "D:\Audio\hypno_track.mp3"
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any
import wave

VO = Path(__file__).resolve().parent
DEFAULT_WHISPER_MODEL = "small.en"
DEFAULT_CACHE_DIR = VO.parent / "trance-cache"
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac", ".wma"}

# Keyword -> (flash_label, act_hint, vector_hint)
TRANCE_KEYWORDS: tuple[tuple[str, str, str, str], ...] = (
    (r"\b(?:deeper|deep|sink(?:ing)?|drop(?:ping)?|down)\b", "DROP DEEPER", "act2", "depth_spread"),
    (r"\b(?:relax(?:ing)?|calm|soft(?:en)?|heavy|warm(?:th)?|melt(?:ing)?)\b", "SINK & MELT", "act1", "smooth"),
    (r"\b(?:listen(?:ing)?|focus|eyes|spiral|watch(?:ing)?|stare)\b", "LISTEN • FOCUS", "act1", "steady"),
    (r"\b(?:obey|submit|surrender|mine|control|good boy|good girl)\b", "OBEY • SURRENDER", "act2", "command"),
    (r"\b(?:edge|edging|brink|close|almost|hold(?:ing)?|wait)\b", "HOLD THE EDGE", "act3", "edge"),
    (r"\b(?:deny|denied|denial|not yet|don't cum|no release)\b", "DENIED", "act3", "denial"),
    (r"\b(?:faster|harder|more|climb|build(?:ing)?|stronger|intense)\b", "CLIMB HIGHER", "act2", "build"),
    (r"\b(?:slower|slow(?:ly)?|gentle|easy|settle|wake|afterglow)\b", "SLOW • SETTLE", "act4", "calm"),
    (r"\b(?:trance|blank|empty|drift(?:ing)?|float(?:ing)?|sleep)\b", "DRIFT DEEPER", "act2", "trance"),
)
_COMPILED_KW = [(re.compile(pat, re.I), label, act, hint) for pat, label, act, hint in TRANCE_KEYWORDS]


def extract_keywords_and_cues(text: str) -> tuple[list[str], str, str]:
    """Return (matched_flash_labels, act_hint, vector_hint) for a spoken segment."""
    labels: list[str] = []
    act_hint = ""
    vec_hint = ""
    for rx, label, act, hint in _COMPILED_KW:
        if rx.search(text or ""):
            if label not in labels:
                labels.append(label)
            if not act_hint:
                act_hint = act
            if not vec_hint:
                vec_hint = hint
    return labels, act_hint, vec_hint


def compute_pauses(segments: list[dict[str, Any]], duration_s: float, *, min_pause_s: float = 3.0) -> list[dict[str, float]]:
    """Find natural silent gaps >= min_pause_s between spoken segments."""
    pauses: list[dict[str, float]] = []
    cursor = 0.0
    for seg in segments:
        st = float(seg["start"])
        en = float(seg["end"])
        if st - cursor >= min_pause_s:
            pauses.append({"start": round(cursor, 2), "end": round(st, 2), "duration": round(st - cursor, 2)})
        cursor = max(cursor, en)
    if duration_s - cursor >= min_pause_s:
        pauses.append({"start": round(cursor, 2), "end": round(duration_s, 2), "duration": round(duration_s - cursor, 2)})
    return pauses


def build_trance_timeline(
    audio_name: str,
    raw_segments: list[tuple[float, float, str]],
    duration_s: float,
) -> dict[str, Any]:
    """Build the structured .trance.json document from timestamped (start, end, text) tuples."""
    segments: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
    for st, en, txt in raw_segments:
        clean = " ".join(str(txt or "").split()).strip()
        if not clean:
            continue
        labels, act_hint, vec_hint = extract_keywords_and_cues(clean)
        seg_obj = {
            "start": round(float(st), 2),
            "end": round(float(en), 2),
            "text": clean,
            "keywords": labels,
        }
        segments.append(seg_obj)
        if labels:
            cues.append({
                "at": round(float(st), 2),
                "flash": labels[0],
                "act": act_hint or "act2",
                "vector_hint": vec_hint or "steady",
                "text": clean,
            })
    pauses = compute_pauses(segments, duration_s)
    return {
        "schema_version": 1,
        "audio_name": audio_name,
        "duration_seconds": round(float(duration_s), 2),
        "created": datetime.now().isoformat(timespec="seconds"),
        "segment_count": len(segments),
        "cue_count": len(cues),
        "segments": segments,
        "cues": cues,
        "pauses": pauses,
    }


def _extract_wav(audio_path: Path, wav_out: Path) -> float:
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-i", str(audio_path),
        "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", str(wav_out),
    ]
    subprocess.run(cmd, check=True)
    probe_cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path),
    ]
    dur = float(subprocess.check_output(probe_cmd, text=True).strip())
    return dur


ACT_WAVE_PROFILES: dict[str, tuple[float, float]] = {
    # act -> (frequency_hz, half_amplitude_0_to_50) — full 0..100 travel with slow hypnotic tempo shifts
    "act1": (0.12, 46.0),  # ~8.3s slow full-sweep hypnotic wave (4..96)
    "act2": (0.22, 48.0),  # ~4.5s fuller sweep (2..98)
    "act3": (0.34, 49.0),  # ~2.9s intense full-range edge wave (1..99)
    "act4": (0.10, 44.0),  # ~10.0s gentle full-sweep afterglow (6..94)
}


def _voice_energy_envelope(wav_path: Path, step_s: float = 0.25) -> list[float]:
    """Compute a smooth 0.0..1.0 voice-cadence RMS envelope from a 16kHz mono WAV."""
    import array
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    samples = array.array("h")
    samples.frombytes(raw)
    win = max(1, int(sr * step_s))
    rms_vals: list[float] = []
    for i in range(0, len(samples), win):
        chunk = samples[i:i + win]
        if not chunk:
            continue
        acc = sum(x * x for x in chunk)
        rms_vals.append(math.sqrt(acc / len(chunk)))
    if not rms_vals:
        return [0.5]
    # Normalize against 90th percentile so occasional loud pops don't crush the curve
    sorted_r = sorted(rms_vals)
    ref = max(1.0, sorted_r[int(0.90 * (len(sorted_r) - 1))])
    norm = [min(1.0, r / ref) for r in rms_vals]
    # 2.5-second moving average (~10 bins at 4 Hz) for silky hypnotic smoothness
    k = max(1, int(round(2.5 / step_s)))
    smooth: list[float] = []
    running = 0.0
    for idx, val in enumerate(norm):
        running += val
        if idx >= k:
            running -= norm[idx - k]
        smooth.append(running / min(idx + 1, k))
    return smooth


def synthesize_trance_funscript(
    doc: dict[str, Any],
    energy_env: list[float] | None = None,
    *,
    step_s: float = 0.25,
) -> dict[str, Any]:
    """Synthesize a smooth, voice-cadence-coupled hypnotic L0 .funscript from trance cues + voice energy."""
    duration_s = max(1.0, float(doc.get("duration_seconds") or 0.0))
    cues = list(doc.get("cues") or ())
    env = energy_env if energy_env else [0.6]

    actions: list[dict[str, int]] = []
    phase = 0.0
    cur_freq, cur_amp = ACT_WAVE_PROFILES["act1"]
    cue_idx = 0
    active_act = "act1"

    n_steps = int(duration_s / step_s) + 1
    for i in range(n_steps):
        t = i * step_s
        while cue_idx < len(cues) and float(cues[cue_idx].get("at", 0.0)) <= t:
            act = str(cues[cue_idx].get("act") or "act1")
            if act in ACT_WAVE_PROFILES:
                active_act = act
            cue_idx += 1

        tgt_freq, tgt_amp = ACT_WAVE_PROFILES.get(active_act, ACT_WAVE_PROFILES["act1"])
        # Smoothly glide frequency and amplitude over ~5 seconds
        alpha = min(1.0, step_s / 5.0)
        cur_freq += (tgt_freq - cur_freq) * alpha
        cur_amp += (tgt_amp - cur_amp) * alpha

        env_val = env[min(i, len(env) - 1)]
        # Modulate amplitude gently with speaker's voice cadence (82%..100% of full sweep)
        eff_amp = cur_amp * (0.82 + 0.18 * env_val)
        phase += 2.0 * math.pi * cur_freq * step_s
        pos = int(round(max(1.0, min(99.0, 50.0 + eff_amp * math.sin(phase)))))

        if not actions or actions[-1]["pos"] != pos or (i % 4 == 0):
            actions.append({"at": int(round(t * 1000)), "pos": pos})

    return {
        "version": "1.0",
        "inverted": False,
        "range": 90,
        "metadata": {
            "generator": "Gwendolyn Audio-Trance Cadence Synthesizer",
            "audio_name": doc.get("audio_name", ""),
        },
        "actions": actions,
    }


def analyse_audio_file(
    audio_path: Path,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    whisper_model: str | Path = DEFAULT_WHISPER_MODEL,
    *,
    generate_funscript: bool = True,
    force_funscript: bool = False,
) -> Path:
    from faster_whisper import WhisperModel

    cache_dir.mkdir(parents=True, exist_ok=True)
    out_file = cache_dir / f"{audio_path.stem}.trance.json"
    mp = Path(str(whisper_model))
    if mp.is_dir():
        print(f"[trance] Loading local faster-whisper from {mp} (CPU int8)...")
        model = WhisperModel(str(mp), device="cpu", compute_type="int8", local_files_only=True)
    else:
        model_id = str(whisper_model or "small.en")
        print(f"[trance] Loading faster-whisper '{model_id}' (CPU int8)...")
        model = WhisperModel(model_id, device="cpu", compute_type="int8")

    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "track.wav"
        print(f"[trance] Decoding {audio_path.name}...")
        duration = _extract_wav(audio_path, wav_path)
        env = _voice_energy_envelope(wav_path, step_s=0.25) if generate_funscript else None
        print(f"[trance] Transcribing {duration:.1f}s of audio...")
        seg_iter, _info = model.transcribe(
            str(wav_path),
            language="en",
            beam_size=2,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
        )
        raw_segments = [(s.start, s.end, s.text) for s in seg_iter if s.text and s.text.strip()]

    doc = build_trance_timeline(audio_path.name, raw_segments, duration)
    out_file.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[trance] Saved {doc['segment_count']} segments, {doc['cue_count']} cues, {len(doc['pauses'])} pauses -> {out_file}")

    if generate_funscript:
        fs_doc = synthesize_trance_funscript(doc, env, step_s=0.25)
        cache_fs = cache_dir / f"{audio_path.stem}.funscript"
        cache_fs.write_text(json.dumps(fs_doc, separators=(",", ":")), encoding="utf-8")
        sidecar_fs = audio_path.with_suffix(".funscript")
        if force_funscript or not sidecar_fs.exists():
            sidecar_fs.write_text(json.dumps(fs_doc, separators=(",", ":")), encoding="utf-8")
            print(f"[trance] Auto-generated cadence funscript ({len(fs_doc['actions'])} actions) -> {sidecar_fs}")
        else:
            print(f"[trance] Existing funscript kept untouched; generated copy saved -> {cache_fs}")
    return out_file


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pre-analyse hypno/ASMR audio tracks into trance-cache/")
    ap.add_argument("target", help="Path to an audio file (.mp3/.m4a/.wav/etc.) or folder")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    ap.add_argument("--model", default=str(DEFAULT_WHISPER_MODEL))
    args = ap.parse_args(argv)

    target = Path(args.target)
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(p for p in target.rglob("*") if p.suffix.lower() in AUDIO_EXTS)
    else:
        print(f"Target not found: {target}", file=sys.stderr)
        return 1

    for af in files:
        analyse_audio_file(af, cache_dir=Path(args.cache_dir), whisper_model=args.model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

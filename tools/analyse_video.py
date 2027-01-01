"""Offline Video Pre-Analyser for Gwendolyn Direct (Zero Live VRAM Overhead).

Scans one or more video files in 4-second windows using ffmpeg + any local
OpenAI-compatible multimodal llama-server (e.g. Qwen-VL or Gemma 4 with --mmproj)
and writes `<video_name>.vision.json` into `vision-cache/` so Gwendolyn can weave
live on-screen visuals into her narration during MPC-HC playback.

Usage:
    python tools/analyse_video.py "D:\\Videos\\example.mp4"
    python tools/analyse_video.py "D:\\Videos" --endpoint http://127.0.0.1:8091/v1
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm", ".wmv"}
DEFAULT_PROMPT = (
    "Describe what is visually happening in this video frame in 1-2 concise, concrete sentences "
    "(who is on screen, clothing/setting, pose/action, and any readable on-screen caption text). "
    "Be direct and factual; no meta commentary."
)


def probe_duration(video_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video_path),
    ]
    out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT).strip()
    return max(0.0, float(out))


def extract_frame_jpeg(video_path: Path, timestamp_s: float, out_jpg: Path, max_width: int = 640) -> bool:
    cmd = [
        "ffmpeg", "-y", "-ss", f"{timestamp_s:.2f}", "-i", str(video_path),
        "-frames:v", "1", "-vf", f"scale='min({max_width},iw)':-2",
        "-q:v", "4", str(out_jpg),
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return res.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 0


def describe_frame(jpg_path: Path, endpoint: str, model: str, prompt: str, timeout: float = 45.0) -> str:
    b64 = base64.b64encode(jpg_path.read_bytes()).decode("ascii")
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 110,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
    }
    url = endpoint.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def analyse_video(
    video_path: Path,
    cache_dir: Path,
    *,
    endpoint: str,
    model: str,
    window_s: float = 4.0,
    max_width: int = 640,
) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_file = cache_dir / f"{video_path.stem}.vision.json"

    existing: dict[float, dict] = {}
    if out_file.is_file():
        try:
            prev = json.loads(out_file.read_text(encoding="utf-8-sig"))
            for w in (prev.get("windows") or []):
                existing[float(w["start"])] = w
        except Exception:
            pass

    duration = probe_duration(video_path)
    starts = []
    t = 0.0
    while t < duration - 0.5:
        starts.append(round(t, 2))
        t += window_s

    print(f"[analyse] {video_path.name} ({duration:.1f}s -> {len(starts)} windows)")
    windows = list(existing.values())
    with tempfile.TemporaryDirectory() as td:
        tmp_jpg = Path(td) / "frame.jpg"
        for i, st in enumerate(starts, 1):
            if st in existing:
                continue
            en = round(min(duration, st + window_s), 2)
            mid = st + min(window_s * 0.5, max(0.2, (en - st) * 0.5))
            if not extract_frame_jpeg(video_path, mid, tmp_jpg, max_width=max_width):
                continue
            try:
                text = describe_frame(tmp_jpg, endpoint, model, DEFAULT_PROMPT)
            except Exception as exc:
                print(f"  ! window {st:.0f}s failed: {exc}")
                continue
            if text:
                entry = {"start": st, "end": en, "text": text, "modalities": ["visual"]}
                existing[st] = entry
                windows = sorted(existing.values(), key=lambda x: float(x["start"]))
                out_file.write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "video_name": video_path.name,
                            "duration_seconds": duration,
                            "window_seconds": window_s,
                            "updated": datetime.now().isoformat(timespec="seconds"),
                            "windows": windows,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ) + "\n",
                    encoding="utf-8",
                )
            if i % 10 == 0 or i == len(starts):
                print(f"  progress: {i}/{len(starts)} windows saved -> {out_file.name}")
    return out_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-analyse videos into Gwendolyn's vision-cache/")
    parser.add_argument("target", help="Path to a video file or folder of videos")
    parser.add_argument("--cache-dir", default=str(Path(__file__).resolve().parent.parent / "vision-cache"))
    parser.add_argument("--endpoint", default="http://127.0.0.1:8091/v1", help="OpenAI-compatible vision llama-server URL")
    parser.add_argument("--model", default="vision", help="Model name passed to /v1/chat/completions")
    parser.add_argument("--window", type=float, default=4.0, help="Window length in seconds (default: 4.0)")
    parser.add_argument("--max-width", type=int, default=640, help="Max frame width in pixels (default: 640)")
    args = parser.parse_args()

    target = Path(args.target)
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(p for p in target.rglob("*") if p.suffix.lower() in VIDEO_EXTS)
    else:
        print(f"Target not found: {target}", file=sys.stderr)
        return 1

    if not files:
        print("No supported video files found.", file=sys.stderr)
        return 1

    cache_dir = Path(args.cache_dir)
    for vf in files:
        analyse_video(vf, cache_dir, endpoint=args.endpoint, model=args.model, window_s=args.window, max_width=args.max_width)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

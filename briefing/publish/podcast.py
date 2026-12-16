"""Text-to-speech with Kokoro (open-weight, runs on CPU), encoded to MP3 with ffmpeg.

Episodes are hosted as GitHub Release assets (tag <edition>-YYYY-MM-DD); the workflow uploads
out/audio/*.mp3. Without a repo configured, the site serves the MP3 itself.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..common import OUT, log

SAMPLE_RATE = 24000


def episode_name(eid: str, day: str) -> str:
    return f"{eid}-{day}"  # also the release tag


def episode_url(cfg: dict[str, Any], eid: str, day: str) -> str:
    repo = cfg["podcast"].get("repo") or os.environ.get("GITHUB_REPOSITORY", "")
    name = episode_name(eid, day)
    if repo:
        return f"https://github.com/{repo}/releases/download/{name}/{name}.mp3"
    return f"{cfg['site']['base_url']}/audio/{name}.mp3"


# System espeak-ng installs (Homebrew on macOS, apt on Ubuntu). The copy bundled with
# Kokoro's dependencies looks for its data in the folder it was built in, so prefer these.
SYSTEM_ESPEAK = [
    ("/opt/homebrew/lib/libespeak-ng.dylib", "/opt/homebrew/share/espeak-ng-data"),
    ("/usr/local/lib/libespeak-ng.dylib", "/usr/local/share/espeak-ng-data"),
    ("/usr/lib/x86_64-linux-gnu/libespeak-ng.so.1", "/usr/lib/x86_64-linux-gnu/espeak-ng-data"),
    ("/usr/lib/aarch64-linux-gnu/libespeak-ng.so.1", "/usr/lib/aarch64-linux-gnu/espeak-ng-data"),
]


def _use_system_espeak() -> None:
    import misaki.espeak  # noqa: F401  (sets the bundled paths on import; we override them after)
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    for lib, data in SYSTEM_ESPEAK:
        if Path(lib).exists() and Path(data).exists():
            EspeakWrapper.set_library(lib)
            EspeakWrapper.set_data_path(data)
            return
    log.warning("No system espeak-ng found; using the bundled copy")


SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘])")


def _synthesise(text: str, voice: str, wav_path: Path) -> tuple[float, list[dict[str, Any]]]:
    """Read the script sentence by sentence. Returns the length in seconds and a timed segment per
    sentence ({p: paragraph index, start, end, text}), used for chapters and the synced transcript."""
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    _use_system_espeak()

    pipeline = KPipeline(lang_code=voice[0])  # 'a' = American English, 'b' = British English
    chunks: list[Any] = []
    segments: list[dict[str, Any]] = []
    pos = 0  # samples written so far

    def silence(sec: float) -> None:
        nonlocal pos
        chunks.append(np.zeros(int(SAMPLE_RATE * sec), dtype=np.float32))
        pos += len(chunks[-1])

    for p, paragraph in enumerate(x for x in text.split("\n") if x.strip()):
        for sentence in SENTENCE.split(paragraph.strip()):
            start = pos
            for _, _, audio in pipeline(sentence, voice=voice, speed=1.0, split_pattern=None):
                if audio is not None:
                    chunks.append(np.asarray(audio, dtype=np.float32))
                    pos += len(chunks[-1])
            if pos > start:
                segments.append({"p": p, "start": round(start / SAMPLE_RATE, 2),
                                 "end": round(pos / SAMPLE_RATE, 2), "text": sentence})
            silence(0.12)  # between sentences
        silence(0.35)  # breath between paragraphs
    samples = np.concatenate(chunks)
    sf.write(wav_path, samples, SAMPLE_RATE)
    return len(samples) / SAMPLE_RATE, segments


def make_episode(cfg: dict[str, Any], ed: dict[str, Any], day: str, script: str) -> dict[str, Any]:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found (needed to encode MP3)")
    out_dir = OUT / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    mp3 = out_dir / f"{episode_name(ed['id'], day)}.mp3"
    script = re.sub(r"\n{2,}", "\n", script.strip())

    log.info("Synthesising audio (%d words)", len(script.split()))
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "episode.wav"
        seconds, segments = _synthesise(script, ed["podcast"]["voice"], wav)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1",
                        "-codec:a", "libmp3lame", "-b:a", "64k",
                        "-metadata", f"title={ed['podcast']['title']} {day}", str(mp3)], check=True)
    words = len(script.split())
    log.info("Episode: %s, %d words, %.1f min (%.0f words per minute)", mp3.name, words, seconds / 60, words / (seconds / 60))
    return {
        "file": mp3.name,
        "url": episode_url(cfg, ed["id"], day),
        "bytes": mp3.stat().st_size,
        "duration_seconds": round(seconds),
        "words": words,
        "segments": segments,
    }

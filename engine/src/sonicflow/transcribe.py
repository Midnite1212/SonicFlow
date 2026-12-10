import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from sonicflow import SAMPLE_RATE
from sonicflow.backends.registry import create_asr
from sonicflow.config import Settings
from sonicflow.models import ModelNotDownloaded

WINDOW_S = 30.0
SEARCH_S = 5.0
FRAME_S = 0.02


def decode(path: Path) -> np.ndarray:
    """Any file Core Audio reads (WAV, AIFF, CAF, FLAC, MP3, M4A, a video's soundtrack) as mono
    16 kHz float32."""
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "audio.wav"
        command = ["/usr/bin/afconvert", "-f", "WAVE", "-d", f"LEI16@{SAMPLE_RATE}", "-c", "1"]
        result = subprocess.run([*command, str(path), str(wav)], capture_output=True, text=True)
        if result.returncode != 0:
            reason = (result.stderr.strip().splitlines() or ["unsupported file"])[-1]
            raise ValueError(f"could not read {path}: {reason}")
        audio, _ = sf.read(wav, dtype="float32")
    return audio


def split(audio: np.ndarray, window_s: float = WINDOW_S, search_s: float = SEARCH_S) -> list:
    """Pieces of at most `window_s`, each cut at the quietest moment of its last `search_s`, so
    no word is cut in half and no model sees more audio than it was trained on."""
    window, search, frame = (round(s * SAMPLE_RATE) for s in (window_s, search_s, FRAME_S))
    pieces = []
    start = 0
    while len(audio) - start > window:
        tail = audio[start + window - search : start + window]
        loudness = np.abs(tail[: len(tail) // frame * frame].reshape(-1, frame)).mean(axis=1)
        cut = start + window - search + int(loudness.argmin()) * frame + frame // 2
        pieces.append(audio[start:cut])
        start = cut
    pieces.append(audio[start:])
    return pieces


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sonicflow-transcribe", description="Print a recording's transcript"
    )
    parser.add_argument("file", type=Path)
    parser.add_argument("--asr", help="default: saved choice, else parakeet-v2")
    args = parser.parse_args()
    try:
        audio = decode(args.file)
        asr = create_asr(args.asr or Settings.from_env().asr or "parakeet-v2")
        asr.load()
    except (ValueError, ModelNotDownloaded) as error:
        sys.exit(str(error))
    for piece in split(audio):
        if text := asr.transcribe(piece):
            print(text, flush=True)

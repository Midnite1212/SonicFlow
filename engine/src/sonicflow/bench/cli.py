import argparse
import json
import platform
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import jiwer
import numpy as np
import soundfile as sf

from sonicflow import SAMPLE_RATE, residency, rolling
from sonicflow.backends.base import ASRBackend, CleanupBackend, CleanupContext
from sonicflow.backends.registry import create_asr, create_cleanup

REPO_ROOT = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class CorpusItem:
    id: str
    kind: str
    spoken: str
    clean: str
    audio_path: Path


@dataclass(frozen=True)
class ItemResult:
    id: str
    kind: str
    audio_s: float
    feed_ms: float
    finalize_ms: float
    cleanup_ms: float
    raw: str
    text: str


# fmt: off
ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen",
]
# fmt: on
TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
COMPOUNDS = {"stand up": "standup"}


def number_words(n: int) -> str:
    if n < 20:
        return ONES[n]
    tens, ones = divmod(n, 10)
    return TENS[tens - 2] + (f" {ONES[ones]}" if ones else "")


def normalize(text: str) -> str:
    """Lowercases and strips punctuation, and spells formatting variants one way so WER counts
    recognition errors only: digits under 100 as words, camelCase as separate words."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).lower()
    text = re.sub(r"\b\d{1,2}\b", lambda m: number_words(int(m.group())), text.replace(":", " "))
    text = " ".join(re.sub(r"[^\w\s']", " ", text).split())
    for spaced, joined in COMPOUNDS.items():
        text = re.sub(rf"\b{spaced}\b", joined, text)
    return text


def load_corpus(corpus_dir: Path) -> list[CorpusItem]:
    items = []
    for line in (corpus_dir / "manifest.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        items.append(
            CorpusItem(
                id=entry["id"],
                kind=entry["kind"],
                spoken=entry["spoken"],
                clean=entry["clean"],
                audio_path=corpus_dir / "audio" / f"{entry['id']}.wav",
            )
        )
    missing = [item.id for item in items if not item.audio_path.exists()]
    if missing:
        sys.exit(f"missing audio for {missing}; run bench/corpus/make_corpus.sh")
    return items


def read_audio(path: Path) -> np.ndarray:
    audio, sample_rate = sf.read(path, dtype="float32")
    if sample_rate != SAMPLE_RATE or audio.ndim != 1:
        sys.exit(f"{path} must be mono {SAMPLE_RATE} Hz, got {sample_rate} Hz / {audio.ndim}D")
    return audio


def run_item(
    item: CorpusItem,
    asr: ASRBackend,
    cleanup: CleanupBackend,
    chunk_samples: int,
    realtime: bool,
    inference: ThreadPoolExecutor,
    pause_s: float = 0.0,
    use_rolling: bool = False,
    partials: bool = False,
    dictionary: tuple[str, ...] = (),
) -> ItemResult:
    """Runs one utterance the way the server does: every model call on the one `inference`
    thread, and with `use_rolling` the pause work queued there while audio keeps arriving."""
    audio = read_audio(item.audio_path)
    # The user still holding the hotkey after the last word.
    audio = np.concatenate([audio, np.zeros(round(pause_s * SAMPLE_RATE), dtype=np.float32)])
    context = CleanupContext(dictionary=dictionary)
    stream = inference.submit(asr.stream, dictionary).result()
    speech = (
        rolling.Rolling(
            asr,
            cleanup,
            context,
            lambda text: text,
            inference.submit,
            (lambda utterance, text: None) if partials else None,
        )
        if use_rolling
        else None
    )
    feed_s = 0.0
    for offset in range(0, len(audio), chunk_samples):
        chunk = audio[offset : offset + chunk_samples]
        started = time.perf_counter()
        if speech is not None:
            speech.add(chunk)
        else:
            inference.submit(stream.feed, chunk).result()
        feed_s += time.perf_counter() - started
        if realtime:
            time.sleep(max(0.0, len(chunk) / SAMPLE_RATE - (time.perf_counter() - started)))

    finalize_start = time.perf_counter()
    if speech is not None:
        speech.release()
        raw = inference.submit(speech.transcript).result()
    else:
        raw = inference.submit(stream.finalize).result()
    cleanup_start = time.perf_counter()
    text = inference.submit(cleanup.clean, raw, context).result()
    done = time.perf_counter()

    return ItemResult(
        id=item.id,
        kind=item.kind,
        audio_s=round(len(audio) / SAMPLE_RATE, 2),
        feed_ms=round(feed_s * 1000, 1),
        finalize_ms=round((cleanup_start - finalize_start) * 1000, 1),
        cleanup_ms=round((done - cleanup_start) * 1000, 1),
        raw=raw,
        text=text,
    )


def percentiles(values: list[float]) -> dict[str, float]:
    return {
        "p50": round(float(np.percentile(values, 50)), 1),
        "p95": round(float(np.percentile(values, 95)), 1),
    }


def corpus_wer(references: list[str], hypotheses: list[str]) -> float:
    return round(
        jiwer.wer(
            [normalize(r) for r in references], [normalize(h) or "<empty>" for h in hypotheses]
        ),
        4,
    )


def machine_name() -> str:
    try:
        return subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return platform.processor() or platform.machine()


def summarize(items: list[CorpusItem], results: list[ItemResult], load_ms: float) -> dict:
    total_audio_s = sum(r.audio_s for r in results)
    total_compute_s = sum(r.feed_ms + r.finalize_ms for r in results) / 1000
    return {
        "load_ms": load_ms,
        "finalize_ms": percentiles([r.finalize_ms for r in results]),
        "cleanup_ms": percentiles([r.cleanup_ms for r in results]),
        "release_to_text_ms": percentiles([r.finalize_ms + r.cleanup_ms for r in results]),
        "rtf": round(total_compute_s / total_audio_s, 4),
        "wer_raw_vs_spoken": corpus_wer([i.spoken for i in items], [r.raw for r in results]),
        "wer_text_vs_clean": corpus_wer([i.clean for i in items], [r.text for r in results]),
    }


def compare_to_baseline(summary: dict, baseline_path: Path, max_regression: float) -> bool:
    baseline = json.loads(baseline_path.read_text())["summary"]
    before = baseline["release_to_text_ms"]["p50"]
    after = summary["release_to_text_ms"]["p50"]
    change = (after - before) / before if before else 0.0
    print(f"release→text p50: {before} ms → {after} ms ({change:+.1%})")
    return change <= max_regression


def main() -> None:
    parser = argparse.ArgumentParser(description="Latency and accuracy benchmark for SonicFlow")
    parser.add_argument("--asr", required=True)
    parser.add_argument("--cleanup", default="none")
    parser.add_argument("--corpus", type=Path, default=REPO_ROOT / "bench" / "corpus")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "bench" / "results")
    parser.add_argument("--chunk-ms", type=int, default=100)
    parser.add_argument("--realtime", action="store_true", help="pace audio feed at speaking speed")
    parser.add_argument(
        "--pause-ms",
        type=int,
        default=0,
        help="silence after the last word before release, as when the hotkey is held a moment",
    )
    parser.add_argument(
        "--partials", action="store_true", help="show the transcript while speaking, like the app"
    )
    parser.add_argument(
        "--dictionary", default="", help="comma-separated terms sent with every utterance"
    )
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--max-regression", type=float, default=0.10)
    args = parser.parse_args()

    items = load_corpus(args.corpus)
    asr = create_asr(args.asr)
    cleanup = create_cleanup(args.cleanup)

    # MLX models run on the thread that loaded them, so as in the server everything runs on one.
    with ThreadPoolExecutor(max_workers=1) as inference:
        inference.submit(residency.limit_cache).result()
        load_start = time.perf_counter()
        inference.submit(asr.load).result()
        inference.submit(cleanup.load).result()
        load_ms = round((time.perf_counter() - load_start) * 1000, 1)

        chunk_samples = SAMPLE_RATE * args.chunk_ms // 1000
        dictionary = tuple(term.strip() for term in args.dictionary.split(",") if term.strip())
        run_item(items[0], asr, cleanup, chunk_samples, False, inference)
        # Rolling work happens during speech, so it only means something when audio arrives in time.
        uses_rolling = args.realtime and asr.rolling and rolling.enabled()
        results = [
            run_item(
                item,
                asr,
                cleanup,
                chunk_samples,
                args.realtime,
                inference,
                args.pause_ms / 1000,
                uses_rolling,
                args.partials,
                dictionary,
            )
            for item in items
        ]
    summary = summarize(items, results, load_ms)

    for result in results:
        print(
            f"{result.id:<16} {result.finalize_ms:>8} ms  {result.cleanup_ms:>8} ms  {result.text}"
        )
    print(json.dumps(summary, indent=2))

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%dT%H%M%S")
    out_path = args.out / f"{stamp}-{args.asr}-{args.cleanup}.json"
    out_path.write_text(
        json.dumps(
            {
                "asr": args.asr,
                "cleanup": args.cleanup,
                "machine": machine_name(),
                "realtime": args.realtime,
                "partials": args.partials,
                "dictionary_terms": len(dictionary),
                "rolling": uses_rolling,
                "pause_ms": args.pause_ms,
                "chunk_ms": args.chunk_ms,
                "summary": summary,
                "items": [asdict(r) for r in results],
            },
            indent=2,
        )
    )
    print(f"wrote {out_path}")

    if args.baseline and not compare_to_baseline(summary, args.baseline, args.max_regression):
        sys.exit(f"latency regression beyond {args.max_regression:.0%}")

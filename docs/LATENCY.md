# Latency Budget

Measured from hotkey release to final text available to the client.

| Path | p50 | p95 |
|---|---|---|
| Raw transcript (no cleanup) | < 150 ms | < 300 ms |
| With LLM cleanup | < 500 ms | < 900 ms |

Accuracy floor: corpus WER (raw vs spoken) ≤ 5% on the synthetic corpus; re-baseline once personal recordings exist.

## How it's measured

`sonicflow-bench` feeds each corpus file through `ASRStream` in 100 ms chunks and times `finalize()` + `clean()` — the same calls the server makes after `stop`. Use `--realtime` for streaming backends so they get the same head start they would have live. Every run writes `bench/results/<timestamp>-<asr>-<cleanup>.json` with the machine name.

| Metric | Meaning |
|---|---|
| `release_to_text_ms` | `finalize` + `cleanup`; the number the budget applies to |
| `finalize_ms` | ASR work left after release |
| `cleanup_ms` | LLM work left after release |
| `rtf` | Total ASR compute ÷ audio duration (lower is better) |
| `load_ms` | Startup cost; doesn't count against the budget |
| `wer_raw_vs_spoken` | ASR accuracy |
| `wer_text_vs_clean` | End-to-end output vs the ideal cleaned text |

## Results

Current matrix (21-item corpus; M3 Pro one run each, M4 Max two). WER spells numbers under 100 as words, splits camelCase and joins known compounds on both sides, so formatting differences ("10:30" vs "ten thirty") no longer count as errors (#6):

| Date | Machine | ASR | Cleanup | release→text p50 | WER raw | WER clean |
|---|---|---|---|---|---|---|
| 2026-10-27 | Apple M3 Pro | parakeet-v2 | none | 106 ms | 1.3% | 15.4% |
| 2026-10-27 | Apple M3 Pro | parakeet-v3 | none | 115 ms | 1.6% | 16.2% |
| 2026-10-27 | Apple M3 Pro | whisper-turbo | none | 644 ms | 1.3% | 15.0% |
| 2026-10-27 | Apple M3 Pro | parakeet-v2 | rules | 113 ms | 1.3% | 13.2% |
| 2026-10-27 | Apple M3 Pro | parakeet-v2 | qwen3-1.7b | 234 ms | 1.3% | 2.3% |
| 2026-10-27 | Apple M3 Pro | parakeet-v2 | qwen3-4b | 378 ms | 1.3% | 0.8% |
| 2026-10-29 | Apple M4 Max | parakeet-v2 | none | 41 ms | 1.3% | 15.4% |
| 2026-10-29 | Apple M4 Max | parakeet-v3 | none | 43–44 ms | 1.6% | 16.2% |
| 2026-10-29 | Apple M4 Max | whisper-turbo | none | 211 ms | 1.3% | 15.0% |
| 2026-10-29 | Apple M4 Max | parakeet-v2 | rules | 40–41 ms | 1.3% | 13.2% |
| 2026-10-29 | Apple M4 Max | parakeet-v2 | qwen3-1.7b | 91 ms | 1.3% | 2.3% |
| 2026-10-29 | Apple M4 Max | parakeet-v2 | qwen3-4b | 133 ms | 1.3% | 0.8% |

The M4 Max is 2.6–3× faster at every combination with the same WER, and runs v2 + qwen3-4b inside the raw-transcript budget (p95 164–165 ms). Both machines used the same corpus audio: `say` voices differ between macOS releases, and macOS 27's Samantha reads several items as run-on sentences that cost qwen3-1.7b 9 points of clean WER, so compare WER across machines only on identical WAVs.

MLX cache limit, parakeet-v2 + qwen3-4b, `--realtime`, M3 Pro, 2026-11-05 (median of 3–4 interleaved runs; run-to-run p50 noise ~8%). 256 MB is the default: it frees up to 768 MB of engine memory for ~8 ms of finalize.

| Cache limit | release→text p50 | finalize p50 | WER clean |
|---|---|---|---|
| 1024 MB | 382 ms | 134 ms | 0.8% |
| 512 MB | 410 ms | 142 ms | 0.8% |
| 256 MB | 400 ms | 142 ms | 0.8% |

Parakeet quantized to 8 bits at load (ADR 0009), same setup with a 256 MB cache, 2–4 runs each:

| ASR | Weights | release→text p50 | finalize p50 | WER raw |
|---|---|---|---|---|
| parakeet-v2 bf16 | 1,178 MB | 400 ms | 142 ms | 1.3% |
| parakeet-v2 int8 | 700 MB | 330 ms | 95 ms | 1.3% |
| parakeet-v3 bf16 | — | 381 ms | 142 ms | 1.6% |
| parakeet-v3 int8 | — | 347 ms | 95 ms | 1.6% |

Dictionary terms as Whisper's prompt (#104), whisper-turbo, no cleanup, M3 Pro, 2026-12-10, `--dictionary` with 20 terms; parakeet-v2 ignores the terms and ran at 68 ms p50:

| Terms | release→text p50 | p95 | WER raw |
|---|---|---|---|
| none (2 runs) | 625–626 ms | 984–1,091 ms | 1.3% |
| 20 (4 runs) | 553–627 ms | 719–936 ms | 1.0% |

Qwen3-ASR (#105), M3 Pro, 2026-12-10, two runs each. The 30-language model is about four times faster than whisper-turbo at the same WER, and it re-transcribes at pauses like Parakeet, so a release 500 ms after the last word reuses the transcript:

| ASR | Cleanup | Mode | release→text p50 | p95 | WER raw | WER clean |
|---|---|---|---|---|---|---|
| qwen3-asr-0.6b | none | — | 161–167 ms | 500–501 ms | 1.3% | — |
| qwen3-asr-0.6b | qwen3-4b | — | 389 ms | 542 ms | 1.3% | 0.8% |
| qwen3-asr-0.6b | none | `--realtime --pause-ms 500`, rolling off | 182–191 ms | 530–532 ms | 1.6% | — |
| qwen3-asr-0.6b | none | `--realtime --pause-ms 500` | 0.3–0.4 ms | 127–134 ms | 1.6% | — |

Nemotron 3.5 streaming (#106), 8-bit, M3 Pro, 2026-12-10. It transcribes while audio arrives, so release only finishes the last look-ahead window; the look-ahead (`SONICFLOW_NEMOTRON_DELAY_MS`, default 1120) trades accuracy for how soon words appear, not for release latency:

| Look-ahead | release→text p50 | p95 | RTF | WER raw |
|---|---|---|---|---|
| 80 ms | 30 ms | 48 ms | 0.34 | 3.9% |
| 320 ms | 29 ms | 38 ms | 0.08 | 3.3% |
| 560 ms (2 runs) | 32 ms | 39–41 ms | 0.06–0.07 | 2.0% |
| 1120 ms (default) | 37 ms | 47 ms | 0.05 | 1.6% |
| parakeet-v2, for comparison | 68 ms | 219 ms | 0.02 | 1.3% |

With qwen3-4b cleanup, `--realtime`: rolling Parakeet prepares rewrites at pauses, which a streaming model's stream does not, so Parakeet stays the default.

| ASR | Pause before release | release→text p50 | p95 | finalize p50 | cleanup p50 | WER raw |
|---|---|---|---|---|---|---|
| nemotron-3.5 (2 runs) | 0 | 334–352 ms | 458–476 ms | 51 ms | 286–288 ms | 1.6% |
| parakeet-v2 (2 runs) | 0 | 307–310 ms | 465–473 ms | 78–80 ms | 249–256 ms | 1.3% |
| nemotron-3.5 | 500 ms | 320 ms | 522 ms | 58 ms | 270 ms | 1.6% |
| parakeet-v2 | 500 ms | 0.2 ms | 69 ms | 0.1 ms | 0.1 ms | 1.0% |

History (WER before normalisation):

| Date | Machine | ASR | Cleanup | release→text p50 / p95 | WER raw | WER clean |
|---|---|---|---|---|---|---|
| 2026-10-26 | Apple M3 Pro | parakeet-v2 | none | 115–138 / 394–550 ms | 4.9% | 17.6% |
| 2026-10-26 | Apple M3 Pro | parakeet-v3 | none | 115–141 / 329–404 ms | 4.9% | 17.6% |
| 2026-10-26 | Apple M3 Pro | whisper-turbo | none | 588–592 / 783–788 ms | 5.9% | 16.0% |
| 2026-10-26 | Apple M3 Pro | parakeet-v2 | rules | 112–115 / 295–417 ms | 4.9% | 15.3% |
| 2026-10-26 | Apple M3 Pro | parakeet-v2 | qwen3-1.7b | 229–232 / 291–317 ms | 4.9% | 4.2% |
| 2026-10-26 | Apple M3 Pro | parakeet-v2 | qwen3-4b | 362–367 / 472–498 ms | 4.9% | 2.7% |
| 2026-10-23 | Apple M3 Pro | parakeet-v2 | none | 110–111 / 181–213 ms | 7.1% | — |
| 2026-10-23 | Apple M3 Pro | parakeet-v3 | none | 115–125 / 195–217 ms | 8.2% | — |
| 2026-10-23 | Apple M3 Pro | whisper-turbo | none | 595–602 / 712–721 ms | 8.8% | — |
| 2026-10-23 | Apple M3 Pro | parakeet-v2 | none | (same runs as above) | 7.1% | 15.8% |
| 2026-10-23 | Apple M3 Pro | parakeet-v2 | rules | 107–115 / 182–186 ms | 7.1% | 12.0% |
| 2026-10-23 | Apple M3 Pro | parakeet-v2 | qwen3-1.7b | 112–114 / 275–303 ms | 7.1% | 5.7% |
| 2026-10-23 | Apple M3 Pro | parakeet-v2 | qwen3-4b | 127–128 / 459–469 ms | 7.1% | 5.1% |
| 2026-10-24 | Apple M3 Pro | parakeet-v2 | qwen3-1.7b (prompt v2, 20 items) | 20 items, 60% routed to LLM: cleanup p50/p95 131 / 167 ms | — | 5.3% (was 7.7%) |
| 2026-10-24 | Apple M3 Pro | parakeet-v2 | qwen3-4b (prompt v2, 20 items) | 372 / 473 ms | — | 3.4% (was 3.8%) |

Ranges span two runs with warm models; load is ~1.2 s once cached. The v2/v3 gap is real ("write path" → "right path" in both, extra misses in v3). Whisper pads every input to a 30 s window, so its cost is ~580 ms even for a 2 s clip; it drops some fillers on its own and formats identifiers and sentences better, but misses the raw budget.

LLM cleanup only runs on the 4 items `needs_llm()` flags, so its cost shows at p95: per rewrite, qwen3-1.7b takes 129–173 ms and qwen3-4b 230–353 ms on top of ASR. Both resolve all three self-corrections; only 4B also drops the ambiguous "like". Both drop a leading "Let's" in "Let's ship it on Friday, no wait, Thursday".

### Rolling cleanup

Transcription and LLM rewrites run during pauses in speech (ADR 0003). Measured on the M3 Pro with parakeet-v2 + qwen3-4b, audio fed at speaking speed (`--realtime`), two runs each. The second row adds half a second of silence before release (`--pause-ms 500`), as when the hotkey is held a moment after the last word:

| Release | Rolling off p50 / p95 | Rolling on p50 / p95 | WER clean |
|---|---|---|---|
| Right after the last word | 429–480 / 758–1,033 ms | 362–391 / 618–625 ms | 0.8% both |
| 500 ms after the last word | 394–464 / 616–805 ms | 29–51 / 191–226 ms | 0.8% both |

No item was slower with rolling in both runs. Released right after the last word, only items with a pause inside them gain. With the pause, `long-02` is the slowest, at 280–586 ms, because its correction is still being rewritten when the hotkey comes up. Two items punctuate differently because the reused transcript ends with less silence. `SONICFLOW_ROLLING=0` turns it off.

### Engine on another Mac

The laptop (M3 Pro) dictating to the Mac Studio (M4 Max) over home Wi-Fi with pinned TLS (ADR 0007), parakeet-v2 + qwen3-4b with rolling cleanup on both. The same 21 corpus WAVs were streamed at speaking speed over the dictation WebSocket, timed from `stop` to `final`, on one connection after a warm-up item:

| Engine | Released right after the last word p50 / p95 | 500 ms after p50 / p95 |
|---|---|---|
| Laptop, its own engine | 423 / 625 ms | 7 / 158 ms |
| Studio, from the laptop over Wi-Fi (2 runs) | 163–169 / 204–233 ms | 8–11 / 12–40 ms |
| Studio, from itself | 165 / 217 ms | 2.5 / 3.0 ms |

Wi-Fi adds about 5 ms at p50 and up to ~40 ms at p95 (ping 6–110 ms), so the Studio over Wi-Fi is about 2.5× faster than the laptop's own engine.

### Idle penalty

After ~30 s without dictation the first utterance used to cost 360–873 ms end to end (parakeet-v2 + qwen3-1.7b, live WebSocket, 4 idle cycles) against ~260–290 ms back to back. The engine now runs a short ASR and LLM warm-up on `start`, while the user is still speaking; after-idle latency is 257–375 ms, back-to-back unchanged (#14).

### Background service overhead

The same deployed engine answers ~20–30 ms slower on short clips under launchd (140–169 ms) than started from a terminal (118–137 ms); LLM-routed clips are within noise. Raising the inference and event-loop threads to user-interactive QoS made no measurable difference, so it was not kept (#17).

### Cleanup prompt v2

The 20-item corpus adds corrections with leading words and literal uses of "like" / "you know". Before the prompt change, qwen3-1.7b answered a dictated question ("Do you know when the release is planned?" → "The release is planned for next week."). Prompt v2 says the text is never addressed to the model and keeps every word outside the retracted span, and `accept_rewrite` rejects rewrites with more than ~20% words that were never spoken. With it, qwen3-4b gets every item right; qwen3-1.7b still keeps a retracted name ("Please call Sam") and a filler "like", so 4B is the default (#23).

### Sentence-level cleanup

Only sentences `needs_llm()` flags go to the LLM (a correction travels with the sentence it retracts, and a bare "Scratch that." also takes the next one). On the 21-item corpus with qwen3-4b the output is identical to whole-text cleanup (2.67% clean WER) while a 330-character passage with one correction drops from 1,702 ms to 297 ms of cleanup (#36).

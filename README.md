# SonicFlow

Local, blazing-fast voice dictation for macOS. Hold a hotkey, speak, release, and clean text lands in whatever app you're in. Everything runs on your machine.

Status: **v0 groundwork.** The engine skeleton, wire protocol and benchmark harness exist. No ASR backend is wired in yet; candidates are being benchmarked one by one (see [docs/ROADMAP.md](docs/ROADMAP.md)).

## Layout

| Path | What |
|---|---|
| `engine/` | Python engine: FastAPI WebSocket server, pluggable ASR and cleanup backends, bench CLI |
| `bench/corpus/` | Benchmark manifest plus TTS generator; audio is generated locally |
| `bench/results/` | Bench output JSON (gitignored) |
| `docs/` | Architecture, protocol, latency budget, roadmap, ADRs |
| `client/macos/` | Swift menu-bar app: hotkey, mic capture, pill, paste |

## Install

```sh
scripts/install.sh
```

Needs an Apple Silicon Mac with `uv` (`brew install uv`) and the Swift toolchain (`xcode-select --install`). It installs the engine's dependencies, downloads the models, starts the background engine, and builds, signs, installs and launches the menu-bar app. Rerun it after pulling changes; it keeps the models chosen in Settings (`SONICFLOW_ASR` / `SONICFLOW_CLEANUP` override them).

## Development

```sh
bench/corpus/make_corpus.sh          # synthesize test audio (macOS `say`)
cd engine
uv sync
uv run pytest
uv run sonicflow-bench --asr <backend>
SONICFLOW_ASR=<backend> uv run sonicflow   # ws://127.0.0.1:8765/v1/dictate
```

Current best on M3 Pro: `uv sync --all-extras`, then `SONICFLOW_ASR=parakeet-v2 SONICFLOW_CLEANUP=qwen3-4b uv run sonicflow` (`qwen3-1.7b` is ~130 ms faster per correction but less accurate).

## Run the engine in the background

```sh
cd engine
uv run sonicflow-service install      # copies the engine to ~/Library/Application Support/SonicFlow and starts it at login
uv run sonicflow-service status
uv run sonicflow-service restart
uv run sonicflow-service uninstall
```

`install --asr <name> --cleanup <name>` picks backends (default: the saved choice, else `parakeet-v2` + `qwen3-4b`); the app can also switch them at runtime (`POST /v1/config`). The engine locks the active models' weights in RAM so macOS can't page them out under memory pressure (about 4.7 GB for the defaults); set `SONICFLOW_LOCK_MODELS=0` in its environment to turn that off. Ollama cleanup models are reached at `SONICFLOW_OLLAMA_URL` (default `http://127.0.0.1:11434`, also any Ollama-compatible proxy), with a bearer token read from the first line of the file at `SONICFLOW_OLLAMA_TOKEN_FILE` when set; a failed cleanup request leaves the dictated text as spoken. Rerun `install` after pulling engine changes. Models must already be in the Hugging Face cache (run the bench or the engine once), since the service runs offline. Logs: `~/Library/Logs/SonicFlow/engine.log`. While the service runs, `uv run sonicflow` can't bind port 8765.

## Menu-bar app

```sh
client/macos/scripts/install.sh   # build, sign, install to ~/Applications, launch
client/macos/scripts/test.sh      # Swift unit tests
```

Hold **Option** anywhere to dictate (add **Shift** with text selected to edit it by voice: "make it shorter", "turn this into bullet points"); a pill with a live waveform appears at the bottom of the screen, with the words heard so far above it at each pause, and the cleaned text is pasted into the focused app on release while the pill briefly shows what cleanup removed (**Show what you say** in Settings turns this off). **⌃⌘V** (or **Paste Last Dictation** in the menu bar menu) pastes the newest dictation again. The app talks to the background engine, so install that first. On first launch it asks for Microphone, Input Monitoring and Accessibility. The microphone runs only while you dictate; the start sound plays once it is live. **Keep microphone ready** in Settings keeps it running with a 200 ms in-memory pre-roll instead, which catches the moment before the key press at the cost of a constant mic indicator; nothing is sent outside a dictation. The first launch walks through permissions, the engine check and the hotkey. The app window (menu bar → **Open SonicFlow**, or launch the app again) has **Home** (words, speaking speed, latency, streak), **History** (search, copy, delete; what was heard before cleanup is shown under each dictation it changed; kept in memory unless you turn on saving, with 1/7/30-day or no expiry), **Dictionary** (words to always spell your way, plus what the model mishears them as; fix a misheard name right after pasting and it is learned), **Learning** (each fix it noticed: undo what was learned, and add or dismiss the ones it held back for you to check), **Snippets** (say a trigger phrase, get stored text), **Styles** (standard, casual or lowercase per app or website; chat apps and terminals default to casual), **Models** (Recommended benchmarked models; Browse a catalog or search Hugging Face and download with one click; My Models for a model folder on your Mac, any MLX repo, or a model pulled in Ollama; benchmark any installed model on your Mac from its ⋯ menu) and **Settings** (⌘,: hotkey, hold vs. tap-to-toggle mode, microphone, models, launch at login). Builds are signed with a local self-signed "SonicFlow Dev" identity (created on first build in its own keychain) so those grants survive rebuilds.

## Dictate from the terminal

With the engine running (background service or `uv run sonicflow`):

```sh
cd engine
uv run sonicflow-mic          # hold Option, speak, release → pasted into the focused app
uv run sonicflow-mic --no-paste
```

The terminal app needs Microphone, Accessibility and Input Monitoring permission (System Settings → Privacy & Security). Tapping Option or using it as a modifier (Option+arrow) cancels instead of dictating. The previous clipboard text is restored after pasting.

## Transcribe a recording

```sh
cd engine
uv run sonicflow-transcribe meeting.m4a            # prints the transcript
uv run sonicflow-transcribe --asr whisper-turbo talk.mov
```

Reads anything Core Audio can (WAV, AIFF, CAF, FLAC, MP3, M4A, and the soundtrack of an MP4 or MOV) with the saved speech model, whether or not the engine is running.

## Search your dictations from an assistant

`sonicflow-mcp` is a read-only [MCP](https://modelcontextprotocol.io) server over the history the app saves, with two tools: `search_history` and `recent_dictations`. It serves nothing unless **Save history** is on, and the client you add it to receives the dictated text (ADR 0010).

```json
{
  "mcpServers": {
    "sonicflow": { "command": "/Users/you/Library/Application Support/SonicFlow/venv/bin/sonicflow-mcp" }
  }
}
```

From a checkout, use `uv run --project engine sonicflow-mcp` instead.

## Model credits

- [Parakeet TDT 0.6B](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA, CC-BY-4.0, run via [parakeet-mlx](https://github.com/senstella/parakeet-mlx)
- [Qwen3](https://huggingface.co/Qwen) 1.7B and 4B Instruct 2507 by Alibaba Qwen, Apache-2.0, run via [mlx-lm](https://github.com/ml-explore/mlx-lm)
- [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) by Alibaba Qwen, Apache-2.0, run via [mlx-audio](https://github.com/Blaizzy/mlx-audio)
- [Nemotron 3.5 ASR streaming](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) by NVIDIA, under the license on its model card, run via [mlx-audio](https://github.com/Blaizzy/mlx-audio)
- [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) by OpenAI, MIT, run via [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper)

## Benchmark this Mac

```sh
scripts/bench-machine.sh
```

Runs the standard backend matrix twice and prints rows for `docs/LATENCY.md`.

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Wire protocol](docs/PROTOCOL.md)
- [Latency budget](docs/LATENCY.md)
- [Roadmap](docs/ROADMAP.md)
- [Decision records](docs/adr/)

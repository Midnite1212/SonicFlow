import os

import mlx.core as mx
import numpy as np
from mlx.utils import tree_flatten
from mlx_audio.stt import load

from sonicflow.backends.base import ASRBackend, ASRStream
from sonicflow.models import local_path

# How far the model looks ahead before committing a word; one of its trained 80/320/560/1120.
DELAY_MS = int(os.environ.get("SONICFLOW_NEMOTRON_DELAY_MS", "1120"))
# Each step decodes everything already encoded rather than a few tokens.
_NO_BUDGET = 1_000_000


class NemotronStream(ASRStream):
    """Transcribes while audio arrives, so release only finishes the last fraction of a second."""

    def __init__(self, backend: "NemotronASR") -> None:
        self._session = backend.model.create_streaming_session(transcription_delay_ms=DELAY_MS)
        self._chunk_samples = backend.sample_rate * DELAY_MS // 1000
        self._text = ""

    def feed(self, chunk: np.ndarray) -> str | None:
        self._session.feed(chunk)
        heard = ""
        # A step takes in at most one look-ahead window of audio.
        for _ in range(1 + len(chunk) // self._chunk_samples):
            heard += "".join(self._session.step(max_decode_tokens=_NO_BUDGET))
        self._text += heard
        return self._text.strip() if heard else None

    def finalize(self) -> str:
        self._session.close()
        while not self._session.done:
            self._text += "".join(self._session.step(max_decode_tokens=_NO_BUDGET))
        return self._text.strip()


class NemotronASR(ASRBackend):
    def __init__(self, name: str, repo_id: str) -> None:
        self.name = name
        self.repo_id = repo_id
        self.model = None

    def load(self) -> None:
        self.model = load(local_path(self.repo_id))
        stream = self.stream()
        stream.feed(np.zeros(self.sample_rate, dtype=np.float32))
        stream.finalize()

    def warm(self) -> None:
        """Nothing to do: every chunk of audio already runs the model."""

    def unload(self) -> None:
        self.model = None
        mx.clear_cache()

    def arrays(self) -> list:
        return [] if self.model is None else [a for _, a in tree_flatten(self.model.parameters())]

    def transcribe(self, audio: np.ndarray, terms: tuple[str, ...] = ()) -> str:
        assert self.model is not None, "load() must run before transcribe()"
        return self.model.generate(audio).text.strip()

    def stream(self, terms: tuple[str, ...] = ()) -> ASRStream:
        return NemotronStream(self)

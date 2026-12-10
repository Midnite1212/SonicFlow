import mlx.core as mx
import numpy as np
from mlx.utils import tree_flatten
from mlx_audio.stt import load

from sonicflow.backends.base import ASRBackend
from sonicflow.models import local_path

# shortcut: each hotword adds ~1.4 ms on an M3 Pro, so only the first few are sent; rank them
# when dictionaries outgrow this.
MAX_HOTWORDS = 20


class Qwen3ASR(ASRBackend):
    rolling = True

    def __init__(self, name: str, repo_id: str) -> None:
        self.name = name
        self.repo_id = repo_id
        self._model = None

    def load(self) -> None:
        self._model = load(local_path(self.repo_id))
        self.transcribe(np.zeros(self.sample_rate, dtype=np.float32))

    def unload(self) -> None:
        self._model = None
        mx.clear_cache()

    def arrays(self) -> list:
        return [] if self._model is None else [a for _, a in tree_flatten(self._model.parameters())]

    def transcribe(self, audio: np.ndarray, terms: tuple[str, ...] = ()) -> str:
        assert self._model is not None, "load() must run before transcribe()"
        # No language given: the model detects it, which is what a multilingual speaker needs.
        hotwords = list(terms[:MAX_HOTWORDS]) or None
        return self._model.generate(audio, hotwords=hotwords).text.strip()

from types import SimpleNamespace

import numpy as np

from sonicflow.backends.qwen3_asr import MAX_HOTWORDS, Qwen3ASR


class RecordingModel:
    def generate(self, audio: np.ndarray, hotwords: list[str] | None) -> SimpleNamespace:
        self.hotwords = hotwords
        return SimpleNamespace(text=" Ship it. ")


def test_hotwords_are_capped_and_omitted_when_there_are_none():
    asr = Qwen3ASR("qwen3-asr-0.6b", "repo")
    asr._model = RecordingModel()
    audio = np.zeros(1600, dtype=np.float32)
    assert asr.transcribe(audio) == "Ship it."
    assert asr._model.hotwords is None
    asr.transcribe(audio, tuple(f"term{i}" for i in range(MAX_HOTWORDS + 5)))
    assert asr._model.hotwords == [f"term{i}" for i in range(MAX_HOTWORDS)]

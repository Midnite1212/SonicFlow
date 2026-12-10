import numpy as np
import pytest

from sonicflow.backends.base import ASRBackend


class FakeASR(ASRBackend):
    name = "fake"

    def __init__(self) -> None:
        self.loaded = False
        self.warm_count = 0
        self.transcribed_samples = 0
        self.terms: tuple[str, ...] = ()

    def load(self) -> None:
        self.loaded = True

    def warm(self) -> None:
        self.warm_count += 1

    def transcribe(self, audio: np.ndarray, terms: tuple[str, ...] = ()) -> str:
        self.transcribed_samples = len(audio)
        self.terms = terms
        return f"heard {len(audio)} samples"


@pytest.fixture
def fake_asr() -> FakeASR:
    return FakeASR()

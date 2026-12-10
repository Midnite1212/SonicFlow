import numpy as np

from sonicflow import SAMPLE_RATE
from sonicflow.backends.nemotron import DELAY_MS, NemotronStream


class ScriptedSession:
    """Yields one piece of text per step once its audio has arrived, the rest at close."""

    def __init__(self, pieces: list[str]) -> None:
        self.pieces = pieces
        self.steps = 0
        self.closed = False

    @property
    def done(self) -> bool:
        return self.closed and not self.pieces

    def feed(self, samples: np.ndarray) -> None:
        self.heard = len(samples) > 0 and bool(samples.any())

    def close(self) -> None:
        self.closed = True

    def step(self, max_decode_tokens: int) -> list[str]:
        self.steps += 1
        if self.pieces and (self.closed or self.heard):
            return [self.pieces.pop(0)]
        return []


class ScriptedBackend:
    sample_rate = SAMPLE_RATE

    def __init__(self, pieces: list[str]) -> None:
        self.session = ScriptedSession(pieces)
        self.model = self

    def create_streaming_session(self, transcription_delay_ms: int) -> ScriptedSession:
        return self.session


def test_feed_returns_the_transcript_so_far_only_when_it_grows():
    stream = NemotronStream(ScriptedBackend([" Ship", " it", " Thursday."]))
    speech = np.ones(1600, dtype=np.float32)
    assert stream.feed(np.zeros(1600, dtype=np.float32)) is None
    assert stream.feed(speech) == "Ship"
    assert stream.feed(speech) == "Ship it"


def test_finalize_drains_what_is_left():
    stream = NemotronStream(ScriptedBackend([" Ship", " it", " Thursday."]))
    stream.feed(np.ones(1600, dtype=np.float32))
    assert stream.finalize() == "Ship it Thursday."


def test_a_long_chunk_gets_a_step_per_lookahead_window():
    backend = ScriptedBackend([])
    stream = NemotronStream(backend)
    stream.feed(np.zeros(SAMPLE_RATE * DELAY_MS // 1000 * 3, dtype=np.float32))
    assert backend.session.steps == 4

import numpy as np
import pytest
import soundfile as sf

from sonicflow import SAMPLE_RATE
from sonicflow.transcribe import decode, split


def test_decode_resamples_to_mono_16k(tmp_path):
    stereo = np.full((44_100, 2), 0.25, dtype=np.float32)
    path = tmp_path / "clip.flac"
    sf.write(path, stereo, 44_100)
    audio = decode(path)
    assert audio.ndim == 1 and audio.dtype == np.float32
    assert len(audio) == pytest.approx(SAMPLE_RATE, abs=SAMPLE_RATE // 100)


def test_decode_reports_unreadable_files(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("not audio")
    with pytest.raises(ValueError, match="could not read"):
        decode(path)


def test_split_cuts_long_audio_in_the_quiet_part():
    audio = np.ones(SAMPLE_RATE * 70, dtype=np.float32)
    audio[SAMPLE_RATE * 27 : SAMPLE_RATE * 28] = 0
    pieces = split(audio)
    assert SAMPLE_RATE * 27 < len(pieces[0]) < SAMPLE_RATE * 28
    assert all(len(piece) <= SAMPLE_RATE * 30 for piece in pieces)
    assert np.array_equal(np.concatenate(pieces), audio)


def test_split_leaves_short_audio_whole():
    audio = np.ones(SAMPLE_RATE * 5, dtype=np.float32)
    assert len(split(audio)) == 1

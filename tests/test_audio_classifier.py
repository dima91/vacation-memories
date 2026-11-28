"""The audio classifier: the converted YAMNet agrees with Google's, windows map to time, clips are decoded."""

from pathlib import Path

import numpy as np
import pytest

from tests.render_fakes import RUNNER, solid_clip, sound_clip
from vacation_memories.analysis.audio_classifier import (
    CLASS_MAP_FILE,
    INTERESTING_CLASSES,
    SAMPLE_RATE,
    AudioClassifier,
    AudioModelError,
    decode_audio,
    models_dir,
    span_score,
)

FIXTURES = Path(__file__).parent / "fixtures"


def tone(seconds: float) -> np.ndarray:
    """The waveform `scripts/convert_yamnet.py` used for the reference scores (no random generator)."""
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (0.3 * np.sin(2 * np.pi * 440 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
            + 0.1 * np.sin(2 * np.pi * 3000 * t)).astype(np.float32)


@pytest.fixture(scope="module")
def classifier() -> AudioClassifier:
    return AudioClassifier()


def interesting_indices() -> list[int]:
    names = [line.split(",", 2)[2].strip().strip('"') for line in (models_dir() / CLASS_MAP_FILE).read_text().splitlines()[1:]]
    return [names.index(name) for name in INTERESTING_CLASSES]


class TestAgreementWithTheOfficialModel:
    def test_scores_of_a_tone_match_the_reference_made_with_googles_code(self, classifier):
        """The reference is the official waveform-to-scores model run at build time: this checks our NumPy features."""
        reference = np.load(FIXTURES / "yamnet_tone_reference.npy")
        scores = classifier.window_scores(tone(3.0))
        assert scores.shape == (len(reference),) == (6,)
        assert np.abs(scores - reference[:, interesting_indices()].max(axis=1)).max() < 1e-3

    def test_a_short_clip_still_gets_a_window(self, classifier):
        assert classifier.window_scores(tone(0.3)).shape == (1,)

    def test_silence_is_not_interesting(self, classifier):
        assert classifier.window_scores(np.zeros(5 * SAMPLE_RATE, dtype=np.float32)).max() < 0.2

    def test_a_long_input_is_scored_in_batches(self, classifier):
        scores = classifier.window_scores(np.tile(tone(3.0), 30))  # 90 s: more than one batch of windows
        assert len(scores) == 187
        assert np.allclose(scores[:5], classifier.window_scores(tone(3.0))[:5], atol=1e-3)

    def test_the_check_callback_can_stop_the_analysis(self, classifier):
        def stop():
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            classifier.window_scores(tone(3.0), check=stop)


class TestFiles:
    def test_a_missing_model_is_reported(self, tmp_path):
        with pytest.raises(AudioModelError, match="missing"):
            AudioClassifier(tmp_path)

    def test_a_class_map_without_the_interesting_classes_is_refused(self, tmp_path):
        (tmp_path / "yamnet.onnx").write_bytes((models_dir() / "yamnet.onnx").read_bytes())
        (tmp_path / CLASS_MAP_FILE).write_text("index,mid,display_name\n0,/m/x,Nothing\n")
        with pytest.raises(AudioModelError, match="no class named Speech"):
            AudioClassifier(tmp_path)

    def test_a_file_that_is_not_a_model_is_refused(self, tmp_path):
        (tmp_path / "yamnet.onnx").write_bytes(b"not a model")
        (tmp_path / CLASS_MAP_FILE).write_bytes((models_dir() / CLASS_MAP_FILE).read_bytes())
        with pytest.raises(AudioModelError, match="cannot load"):
            AudioClassifier(tmp_path)


class TestDecoding:
    def test_the_audio_of_a_clip_comes_as_16_khz_mono(self, tmp_path):
        clip = tmp_path / "with_sound.mp4"
        sound_clip(clip, "0xff0000", 2.0)
        samples = decode_audio(clip, RUNNER)
        assert samples is not None and abs(len(samples) - 2 * SAMPLE_RATE) < 0.1 * SAMPLE_RATE

    def test_a_silent_clip_has_no_audio(self, tmp_path):
        assert decode_audio(solid_clip(tmp_path / "mute.mp4", "0x00ff00", 1.0), RUNNER) is None

    def test_a_file_that_is_not_media_has_no_audio(self, tmp_path):
        (tmp_path / "broken.mp4").write_bytes(b"x" * 100)
        assert decode_audio(tmp_path / "broken.mp4", RUNNER) is None


class TestSpanScore:
    SCORES = np.array([0.1, 0.9, 0.2, 0.3, 0.2], dtype=np.float32)  # windows start at 0, .48, .96, 1.44, 1.92 s

    def test_the_first_window_alone_covers_the_start_of_a_clip(self):
        assert span_score(self.SCORES, 0.0, 0.4) == pytest.approx(0.1)

    def test_a_span_after_a_loud_window_does_not_see_it(self):
        assert span_score(self.SCORES, 1.5, 2.0) == pytest.approx(0.3)

    def test_a_span_past_the_end_scores_zero(self):
        assert span_score(self.SCORES, 10.0, 12.0) == 0.0

    def test_windows_overlapping_only_in_part_count(self):
        assert span_score(self.SCORES, 1.40, 1.45) == pytest.approx(0.9)


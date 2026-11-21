"""How interesting the sound of a clip is: YAMNet, run through onnxruntime (SPEC.md, section 5b).

YAMNet gives, for every 0.96 s of mono 16 kHz audio (a new window every 0.48 s), the probability of each of the 521
AudioSet classes. The classes of speech, laughter and cheering, and live music and singing count as interesting; the
score of a window is the highest of their probabilities. Wind, engines, crowd babble and silence score low.

The model is Google's, converted to ONNX at image build time (`scripts/convert_yamnet.py`). It takes the magnitude
spectrogram, cut in patches of 96 frames x 257 bins; the mel projection, the logarithm and the network are inside it.
The framing, the Hann window and the FFT, which follow the official `features.py`, are here, in NumPy.
"""

import logging
import math
import os
from collections.abc import Callable
from pathlib import Path

import numpy as np

from vacation_memories.core.process import ToolError, ToolRunner

logger = logging.getLogger(__name__)

MODEL_FILE = "yamnet.onnx"
CLASS_MAP_FILE = "yamnet_class_map.csv"
MODELS_ENV = "VACATION_MEMORIES_MODELS"
DEFAULT_MODELS_DIR = Path("/opt/models")

SAMPLE_RATE = 16_000
WINDOW_SECONDS = 0.96  # what one score covers
HOP_SECONDS = 0.48  # between two scores
AUDIO_VERSION = "yamnet-1"  # part of the analysis cache key: change it when the classes or the scoring change

_STFT_WINDOW, _STFT_HOP, _FFT_LENGTH = 400, 160, 512  # 25 ms, 10 ms
_PATCH_FRAMES, _PATCH_HOP_FRAMES = 96, 48
_MIN_SAMPLES = 15_600  # one patch plus the end of its last STFT window
_HOP_SAMPLES = int(HOP_SECONDS * SAMPLE_RATE)
_BATCH = 64  # patches per model call: about 6 MB of input
_DECODE_TIMEOUT_SECONDS = 1800

# Display names of the AudioSet classes (yamnet_class_map.csv) that make the sound worth keeping.
INTERESTING_CLASSES = (
    "Speech", "Child speech, kid speaking", "Conversation", "Narration, monologue",
    "Laughter", "Baby laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle",
    "Cheering", "Applause", "Shout", "Yell", "Whoop",
    "Singing", "Choir", "Chant", "Musical instrument", "Guitar", "Piano", "Drum kit",
)


class AudioModelError(Exception):
    """The classifier cannot be used: its files are missing or do not match."""


def models_dir() -> Path:
    return Path(os.environ.get(MODELS_ENV) or DEFAULT_MODELS_DIR)


class AudioClassifier:
    """Scores audio windows. Loading takes a moment, so one instance serves a whole analysis."""

    def __init__(self, directory: Path | None = None):
        directory = Path(directory) if directory else models_dir()
        model, class_map = directory / MODEL_FILE, directory / CLASS_MAP_FILE
        for path in (model, class_map):
            if not path.is_file():
                raise AudioModelError(f"the audio classifier file {path} is missing (see `doctor`)")
        import onnxruntime  # imported here: it is only needed when the audio is analyzed

        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        try:
            self._session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        except Exception as error:  # onnxruntime raises its own, many kinds of exception
            raise AudioModelError(f"cannot load the audio classifier {model}: {error}") from error
        names = [line.split(",", 2)[2].strip().strip('"') for line in class_map.read_text("utf-8").splitlines()[1:]]
        missing = [name for name in INTERESTING_CLASSES if name not in names]
        if missing:
            raise AudioModelError(f"{class_map} has no class named {', '.join(missing)}")
        self._interesting = [names.index(name) for name in INTERESTING_CLASSES]
        self._input = self._session.get_inputs()[0].name

    def window_scores(self, samples: np.ndarray, check: Callable[[], None] | None = None) -> np.ndarray:
        """Interest, 0-1, of each window: window `i` covers `[i * HOP_SECONDS, i * HOP_SECONDS + WINDOW_SECONDS)`."""
        spectrum = _magnitude(_padded(samples))
        patches = (len(spectrum) - _PATCH_FRAMES) // _PATCH_HOP_FRAMES + 1
        scores = []
        for first in range(0, patches, _BATCH):
            if check:
                check()
            count = min(_BATCH, patches - first)
            frames = spectrum[first * _PATCH_HOP_FRAMES:(first + count - 1) * _PATCH_HOP_FRAMES + _PATCH_FRAMES]
            batch = np.lib.stride_tricks.sliding_window_view(frames, _PATCH_FRAMES, axis=0)[::_PATCH_HOP_FRAMES]
            probabilities = self._session.run(None, {self._input: np.ascontiguousarray(batch.transpose(0, 2, 1))})[0]
            scores.append(probabilities[:, self._interesting].max(axis=1))
        return np.concatenate(scores).astype(np.float32)


def decode_audio(path: Path, runner: ToolRunner) -> np.ndarray | None:
    """The audio of `path` as mono 16 kHz floats, or None when it has none (or cannot be decoded)."""
    try:
        result = runner.ffmpeg(["-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
                               timeout=_DECODE_TIMEOUT_SECONDS)
    except ToolError as error:
        logger.debug("no audio decoded from %s: %s", path, error)
        return None
    samples = np.frombuffer(result.stdout[: len(result.stdout) // 4 * 4], dtype="<f4")
    return samples if samples.size else None


def span_score(scores: np.ndarray, start: float, end: float) -> float:
    """The highest score among the windows that overlap `[start, end)`; 0 when none does."""
    first = max(0, math.floor((start - WINDOW_SECONDS) / HOP_SECONDS) + 1)
    last = min(len(scores) - 1, math.ceil(end / HOP_SECONDS) - 1)
    return float(scores[first:last + 1].max()) if last >= first else 0.0


def _padded(samples: np.ndarray) -> np.ndarray:
    """The official `pad_waveform`: silence added so that the last window is complete and a whole hop ends the file."""
    padding = max(0, _MIN_SAMPLES - len(samples))
    after_first_patch = max(len(samples), _MIN_SAMPLES) - _MIN_SAMPLES
    padding += _HOP_SAMPLES * math.ceil(after_first_patch / _HOP_SAMPLES) - after_first_patch
    return np.pad(samples.astype(np.float32, copy=False), (0, padding))


def _magnitude(samples: np.ndarray) -> np.ndarray:
    """|STFT|, shape (frames, 257): periodic Hann window of 400 samples, hop of 160, FFT of 512 (zero padded)."""
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(_STFT_WINDOW) / _STFT_WINDOW)).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(samples, _STFT_WINDOW)[::_STFT_HOP]
    magnitude = np.empty((len(frames), _FFT_LENGTH // 2 + 1), dtype=np.float32)
    for first in range(0, len(frames), 4096):  # bounded memory on long clips
        magnitude[first:first + 4096] = np.abs(np.fft.rfft(frames[first:first + 4096] * window, _FFT_LENGTH))
    return magnitude

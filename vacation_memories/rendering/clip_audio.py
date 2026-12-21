"""The original sound of the clips: the stretch each clip carries in its `audio` (section 8).

A clip is heard from the matching point of its source, wherever the final layout has it, with the
envelope of its picture (crossfaded across a dissolve, faded where the clip fades) and with its own
volume and fades. The segments stay silent: the sound is one separate track, mixed in the last pass,
with a curve that lowers the music under it.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vacation_memories.analysis.media_probe import ProbeError, probe
from vacation_memories.core.process import ToolError, ToolRunner
from vacation_memories.planning.edit_plan import DIP, FADE_IN, PlanElement
from vacation_memories.planning.transitions import Layout
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import ClipFade

DUCK_RATE = 1000  # samples per second of the ducking curve
_TOLERANCE = 1e-6
_DECODE_TIMEOUT_SECONDS = 600


@dataclass(frozen=True)
class Piece:
    """One stretch of one clip that is heard."""

    clip: int  # index in the layout
    source: str  # relative to the input folder
    source_start: float  # seconds in the source of the first sample
    start: int  # timeline sample of the first sample
    gain: np.ndarray  # float32, one value per sample: envelope of the picture and of the sound, volume included
    volume: float  # of the clip


def plan_pieces(
    elements: list[PlanElement],
    layout: Layout,
    fades: list[tuple[ClipFade, ...]],
    *,
    rate: int,
    edge: float,
) -> list[Piece]:
    """What is heard, in timeline order. `elements` and `fades` are those of the clips of the layout.

    The stretch of a clip stays at the same seconds from the clip's start, wherever the layout has it. One
    that reaches the end of the clip reaches the end of what is shown, which the frame rate may move a
    little; one that goes beyond the clip (a plan edited by hand) is cut at its edges. Each end of a
    stretch fades for at least `edge` seconds, so it never starts or stops with a click.
    """

    def sample(frame: int) -> int:
        return round(frame * rate / layout.fps)

    pieces = []
    for index, (element, placement) in enumerate(zip(elements, layout.placements)):
        sound = element.audio
        if sound is None or sound.volume <= 0:
            continue
        first, last = sample(placement.start_frame), sample(placement.end_frame)
        shown = float(placement.start_frame / layout.fps)
        begin = max(first, round((shown + sound.start - element.start) * rate))
        end = last
        if sound.end < element.end - _TOLERANCE:
            end = min(last, round((shown + sound.end - element.start) * rate))
        if end <= begin:
            continue
        gain = _picture_envelope(layout, index, fades[index], sample)[begin - first : end - first] * sound.volume
        position = np.arange(end - begin)
        shape = np.ones(end - begin)
        for seconds, distance in ((sound.fade_in, position), (sound.fade_out, end - begin - position)):
            ramp = max(round(seconds * rate), min(round(edge * rate), (end - begin) // 2))
            if ramp:
                shape = np.minimum(shape, distance / ramp)
        gain = gain * shape
        if not gain.any():
            continue
        source_start = element.start + (begin - first) / rate
        pieces.append(Piece(index, element.source, source_start, begin, gain.astype(np.float32), sound.volume))
    return pieces


def _picture_envelope(layout: Layout, index: int, fades: tuple[ClipFade, ...], sample) -> np.ndarray:
    """How much of clip `index` is on screen, per sample: the dissolves at its edges and its fades."""
    placement = layout.placements[index]
    first = sample(placement.start_frame)
    envelope = np.ones(sample(placement.end_frame) - first)

    def at(frame: int) -> int:
        return sample(placement.start_frame + frame) - first

    incoming = at(placement.dissolve_frames)
    envelope[:incoming] *= _rising(incoming)
    if index + 1 < len(layout.placements):
        outgoing = at(placement.frames - layout.placements[index + 1].dissolve_frames)
        envelope[outgoing:] *= 1 - _rising(len(envelope) - outgoing)
    # Like FFmpeg's `fade`: everything before a fade in, and after a fade out, is black.
    for fade in fades:
        start, end = at(fade.start), at(fade.start + fade.frames)
        if fade.kind == DIP:
            bottom = at(fade.start + fade.frames // 2)
            envelope[start:bottom] *= 1 - _rising(bottom - start)
            envelope[bottom:end] *= _rising(end - bottom)
        elif fade.kind == FADE_IN:
            envelope[:start] = 0
            envelope[start:end] *= _rising(end - start)
        else:
            envelope[start:end] *= 1 - _rising(end - start)
            envelope[end:] = 0
    return envelope


def _rising(length: int) -> np.ndarray:
    return np.arange(length) / max(length, 1)


def ducking_gain(pieces: list[Piece], total: int, *, rate: int, level: float, ramp: float) -> np.ndarray:
    """The gain of the music, `DUCK_RATE` values per second, over a video of `total` samples at `rate`.

    Under a piece the gain goes down to `level` at volume 1 or more, less for a lower volume. The ramp
    ends where the sound starts and begins again where it stops; where ramps overlap, the lower gain wins.
    """
    length = math.ceil(total * DUCK_RATE / rate)
    curve = np.ones(length, dtype=np.float32)
    reach = round(ramp * DUCK_RATE)
    for piece in pieces:
        start = round(piece.start * DUCK_RATE / rate)
        end = round((piece.start + len(piece.gain)) * DUCK_RATE / rate)
        depth = (1 - level) * min(piece.volume, 1)
        low, high = max(0, start - reach), min(length, end + reach)
        position = np.arange(low, high)
        distance = np.maximum(np.maximum(start - position, position - end), 0)
        trapezoid = 1 - depth * np.clip(1 - distance / max(reach, 1), 0, 1)
        curve[low:high] = np.minimum(curve[low:high], trapezoid)
    return curve


@dataclass(frozen=True)
class ClipTrack:
    """The files the last pass mixes: the sound of the clips and the gain of the music under it."""

    track: Path  # raw 32-bit float, stereo, at the sample rate of the output
    gain: Path  # raw 32-bit float, mono, `DUCK_RATE`
    heard: list[Piece]
    failed: list[str]  # sources whose sound could not be read


def build_clip_track(
    pieces: list[Piece],
    *,
    input_dir: Path,
    folder: Path,
    total: int,
    rate: int,
    config: RenderConfig,
    runner: ToolRunner,
    warn: Callable[[str], None],
) -> ClipTrack | None:
    """Decode the pieces and add them into one track of `total` samples in `folder`. None when nothing is heard.

    A source without an audio stream is silent; one that cannot be read is silent too, with a warning.
    The track is a file mapped in memory: a long video does not have to fit in RAM.
    """
    path = folder / "clips.f32"
    track = np.memmap(path, dtype="<f4", mode="w+", shape=(total, 2)) if pieces else None
    streams: dict[str, bool] = {}  # whether each source has sound
    heard: list[Piece] = []
    failed: list[str] = []
    for piece in pieces:
        source = input_dir / piece.source
        if piece.source in failed:
            continue
        try:
            if piece.source not in streams:
                streams[piece.source] = probe(source, runner).audio is not None
            if not streams[piece.source]:
                continue
            samples = _decode(source, piece.source_start, len(piece.gain), rate, runner)
        except (ProbeError, ToolError):
            failed.append(piece.source)
            warn(f"{piece.source}: the sound of the clip could not be read, it stays silent")
            continue
        end = min(piece.start + len(samples), total)
        if end <= piece.start:  # the sound of the source is over before the piece starts
            continue
        count = end - piece.start
        track[piece.start : end] += samples[:count] * piece.gain[:count, None]
        heard.append(piece)
    if track is not None:
        track.flush()
        del track
    if not heard and not failed:
        return None
    gain = folder / "duck.f32"
    ducking_gain(
        heard, total, rate=rate, level=config.clip_audio_duck_level, ramp=config.clip_audio_duck_ramp_seconds,
    ).tofile(gain)
    return ClipTrack(path, gain, heard, failed)


def _decode(source: Path, start: float, length: int, rate: int, runner: ToolRunner) -> np.ndarray:
    """Up to `length` stereo samples of `source` from `start` seconds; fewer when its sound ends earlier.

    Seeking before the input keeps the timestamps relative to `start`, so `first_pts=0` puts silence in
    front of an audio stream that starts later than its video.
    """
    result = runner.ffmpeg(
        [
            "-ss", f"{start:.6f}", "-t", f"{length / rate:.6f}", "-i", str(source), "-vn", "-sn", "-dn",
            "-af", f"aresample={rate}:async=1:first_pts=0", "-ac", "2", "-f", "f32le", "-",
        ],
        timeout=_DECODE_TIMEOUT_SECONDS,
    )
    samples = np.frombuffer(result.stdout[: len(result.stdout) // 8 * 8], dtype="<f4").reshape(-1, 2)
    return samples[:length]

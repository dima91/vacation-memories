"""The original sound of the clips, in the ranges of the plan's `audio` block (section 8).

The ranges are stretches of the video's timeline. The final layout says which clips are on screen
there, and each one is heard from the matching point of its source, with the envelope of its picture:
crossfaded across a dissolve, faded where the clip fades. The segments stay silent: the sound is one
separate track, mixed in the last pass, with a curve that lowers the music under it.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from vacation_memories.analysis.media_probe import ProbeError, probe
from vacation_memories.core.process import ToolError, ToolRunner
from vacation_memories.planning.edit_plan import DIP, FADE_IN, VIDEO, AudioRange, PlanElement
from vacation_memories.planning.transitions import Layout
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import ClipFade

DUCK_RATE = 1000  # samples per second of the ducking curve
_TOLERANCE = 1e-6
_MIN_OVERLAP_SECONDS = 1e-3  # less than this is the rounding of the plan's seconds, not a range on a clip
_DECODE_TIMEOUT_SECONDS = 600


@dataclass(frozen=True)
class Piece:
    """One stretch of one clip that is heard."""

    clip: int  # index in the layout
    source: str  # relative to the input folder
    source_start: float  # seconds in the source of the first sample
    start: int  # timeline sample of the first sample
    gain: np.ndarray  # float32, one value per sample: envelope of the picture and of the range, volume included
    volume: float  # of the range


def clip_ranges(ranges: tuple[AudioRange, ...], duration: float) -> tuple[tuple[AudioRange, ...], list[str]]:
    """The ranges brought inside a video of `duration` seconds, with a note for each one that changed."""
    kept, notes = [], []
    for audio_range in ranges:
        name = f"the sound range {audio_range.start:g}-{audio_range.end:g} s"
        if audio_range.start >= duration - _TOLERANCE:
            notes.append(f"{name} starts after the end of the video ({duration:g} s): left out")
        elif audio_range.end > duration + _TOLERANCE:
            kept.append(replace(audio_range, end=duration))
            notes.append(f"{name} ends after the video ({duration:g} s): cut there")
        else:
            kept.append(audio_range)
    return tuple(kept), notes


def plan_pieces(
    elements: list[PlanElement],
    layout: Layout,
    fades: list[tuple[ClipFade, ...]],
    ranges: tuple[AudioRange, ...],
    *,
    rate: int,
    edge: float,
    planned: list[tuple[float, float]] | None = None,
) -> list[Piece]:
    """What is heard, in timeline order. `elements` and `fades` are those of the clips of the layout.

    With `planned`, the seconds each clip has in the plan's timeline, the ranges are positions of that
    timeline and each one stays on the clips it was planned on, wherever they are in the layout: a
    skipped clip, or the frame rate of the preview, moves them.
    """

    def sample(frame: int) -> int:
        return round(frame * rate / layout.fps)

    pieces = []
    for index, (element, placement) in enumerate(zip(elements, layout.placements)):
        if element.kind != VIDEO:
            continue
        first, last = sample(placement.start_frame), sample(placement.end_frame)
        picture = None
        for audio_range in ranges:
            start_seconds, end_seconds = audio_range.start, audio_range.end
            if planned is not None:
                shown = (float(placement.start_frame / layout.fps), float(placement.end_frame / layout.fps))
                moved = _on_clip(audio_range, planned[index], shown)
                if moved is None:
                    continue
                start_seconds, end_seconds = moved
            begin, end = round(start_seconds * rate), round(end_seconds * rate)
            low, high = max(first, begin), min(last, end)
            if high <= low or audio_range.volume <= 0:
                continue
            if picture is None:
                picture = _picture_envelope(layout, index, fades[index], sample)
            gain = picture[low - first : high - first] * audio_range.volume
            ramp = min(round(edge * rate), (end - begin) // 2)
            if ramp:
                position = np.arange(low - begin, high - begin)
                gain = gain * np.clip(np.minimum(position, end - begin - position) / ramp, 0, 1)
            if not gain.any():
                continue
            source_start = (element.start or 0.0) + (low - first) / rate
            pieces.append(Piece(index, element.source, source_start, low, gain.astype(np.float32), audio_range.volume))
    return pieces


def _on_clip(
    audio_range: AudioRange, planned: tuple[float, float], shown: tuple[float, float]
) -> tuple[float, float] | None:
    """The range as it falls on one clip, moved with the clip from its planned seconds to the shown ones.

    None when the plan does not put the range on this clip. The ends beyond the clip stay as far from
    its edges as they were, so a range over several clips fades only at its own two ends.
    """
    if min(audio_range.end, planned[1]) - max(audio_range.start, planned[0]) < _MIN_OVERLAP_SECONDS:
        return None
    start = shown[0] + (audio_range.start - planned[0])
    if audio_range.end >= planned[1] - _MIN_OVERLAP_SECONDS:
        return start, shown[1] + (audio_range.end - planned[1])
    return start, shown[0] + (audio_range.end - planned[0])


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

"""The timeline layout: the clips one after the other, in whole frames.

`layout_timeline` is the single function that turns clip lengths into destination timestamps and the
total duration. The planner (to write the plan), the editor's rules and the renderer (to build the
video) all call it, so plan and video cannot drift apart.

Transitions (`fade_in`, `fade_out`, `dip`) stay inside their clip: they never overlap a neighbour and
never change where a clip starts or how long the video is.
"""

from dataclasses import dataclass
from fractions import Fraction

PLANNER = "planner"  # who wrote an effect: the planner (or a migrated plan), or the user in the editor
USER = "user"
ORIGINS = (PLANNER, USER)

DEFAULT_TRANSITION_SECONDS = 0.8
MIN_TRANSITION_SECONDS = 0.2


@dataclass(frozen=True)
class TransitionRules:
    """Default length and shortest length of a fade or a dip."""

    default_seconds: float = DEFAULT_TRANSITION_SECONDS
    min_seconds: float = MIN_TRANSITION_SECONDS


@dataclass(frozen=True)
class Placement:
    """One clip on the timeline."""

    index: int
    start_frame: int
    frames: int

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True)
class Layout:
    fps: Fraction
    placements: list[Placement]

    @property
    def total_frames(self) -> int:
        return self.placements[-1].end_frame if self.placements else 0

    @property
    def duration(self) -> float:
        return float(self.total_frames / self.fps)

    def seconds(self, frames: int) -> float:
        return float(frames / self.fps)


def seconds_to_frames(seconds: float, fps: Fraction) -> int:
    """Nearest whole number of frames."""
    return round(seconds * fps)


def layout_timeline(clip_frames: list[int], fps: Fraction) -> Layout:
    """Place the clips on the timeline, each one where the previous one ends."""
    placements: list[Placement] = []
    start = 0
    for index, frames in enumerate(clip_frames):
        if frames < 1:
            raise ValueError(f"clip {index} has no frames")
        placements.append(Placement(index, start, frames))
        start += frames
    return Layout(fps, placements)


def split_blocks(count: int, block_size: int) -> list[range]:
    """Group `count` consecutive clips into blocks of at most `block_size`."""
    if block_size < 1:
        raise ValueError("block_size must be at least 1")
    return [range(first, min(first + block_size, count)) for first in range(0, count, block_size)]

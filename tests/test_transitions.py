from fractions import Fraction

import pytest

from vacation_memories.planning.transitions import (
    PLANNER,
    ORIGINS,
    TransitionRules,
    layout_timeline,
    seconds_to_frames,
    split_blocks,
)

FPS = Fraction(30)


def test_layout_duration_is_the_sum_of_the_clips():
    layout = layout_timeline([120, 120, 60], FPS)
    assert layout.total_frames == 300
    assert layout.duration == pytest.approx(10.0)


def test_layout_gives_the_destination_timestamps_one_clip_after_the_other():
    layout = layout_timeline([120, 120, 60], FPS)
    assert [p.start_frame for p in layout.placements] == [0, 120, 240]
    assert [p.end_frame for p in layout.placements] == [120, 240, 300]
    assert [layout.seconds(p.start_frame) for p in layout.placements] == pytest.approx([0, 4, 8])


def test_layout_is_exact_for_fractional_frame_rates():
    fps = Fraction(30000, 1001)
    layout = layout_timeline([60, 60], fps)
    assert layout.total_frames == 120
    assert layout.duration == pytest.approx(120 * 1001 / 30000)


def test_empty_and_invalid_inputs():
    assert layout_timeline([], FPS).total_frames == 0
    with pytest.raises(ValueError):
        layout_timeline([0], FPS)


def test_seconds_round_to_the_nearest_frame():
    assert seconds_to_frames(0.8, Fraction(24)) == 19  # 19.2 frames
    assert seconds_to_frames(1.0, FPS) == 30


def test_the_rules_default_to_a_fade_of_0_8_s_and_a_minimum_of_0_2_s():
    rules = TransitionRules()
    assert (rules.default_seconds, rules.min_seconds) == (0.8, 0.2)
    assert PLANNER == "planner" and ORIGINS == ("planner", "user")


def test_blocks_hold_at_most_the_block_size_and_cover_every_clip_once():
    blocks = split_blocks(40, block_size=7)
    assert [index for block in blocks for index in block] == list(range(40))
    assert all(len(block) <= 7 for block in blocks) and len(blocks) == 6


def test_everything_in_one_block_when_it_fits():
    assert split_blocks(4, block_size=20) == [range(0, 4)]
    assert split_blocks(0, block_size=20) == []


def test_block_size_must_be_positive():
    with pytest.raises(ValueError):
        split_blocks(1, 0)

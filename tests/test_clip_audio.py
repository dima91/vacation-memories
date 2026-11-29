"""The sound of the clips: where each source is heard on the timeline, and how the music ducks."""

from fractions import Fraction

import numpy as np
import pytest

from tests.render_fakes import (
    BLUE, BT709_FILTER, GREEN, RED, RUNNER, X264, ffmpeg, photo_element, probe_file, solid_clip, sound_clip, tone_level,
    video_element,
)
from vacation_memories.planning.edit_plan import DIP, FADE_IN, AudioRange
from vacation_memories.planning.transitions import TransitionRules, layout_timeline
from vacation_memories.rendering.clip_audio import (
    DUCK_RATE, Piece, build_clip_track, clip_ranges, ducking_gain, plan_pieces,
)
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import ClipFade

FPS = Fraction(10)
RATE = 1000  # one sample per millisecond: easy to count


def layout_of(elements):
    frames = [round(element.duration * 10) for element in elements]
    return layout_timeline(frames, [element.transition_in for element in elements], FPS, TransitionRules())


def pieces_of(elements, *ranges, fades=None, edge=0.0):
    layout = layout_of(elements)
    fades = fades or [()] * len(elements)
    return plan_pieces(elements, layout, fades, ranges, rate=RATE, edge=edge)


def two_clips(**second):
    return [video_element("a.mp4", 0, 2), video_element("b.mp4", 5, 7, **second)]


def at(pieces, source, seconds):
    """The gain of `source` at `seconds` of the timeline."""
    sample = round(seconds * RATE)
    for piece in pieces:
        if piece.source == source and piece.start <= sample < piece.start + len(piece.gain):
            return float(piece.gain[sample - piece.start])
    return 0.0


def test_a_range_inside_one_clip_gives_one_piece_at_the_matching_source_time():
    (piece,) = pieces_of(two_clips(), AudioRange(2.5, 3.5))
    assert (piece.clip, piece.source) == (1, "b.mp4")
    assert piece.source_start == pytest.approx(5.5) and piece.start == 2500
    assert len(piece.gain) == 1000 and piece.gain[500] == 1 and piece.volume == 1


def test_the_edges_of_a_range_fade_in_and_out():
    (piece,) = pieces_of(two_clips(), AudioRange(2.5, 3.5), edge=0.1)
    assert piece.gain[0] == 0 and piece.gain[50] == pytest.approx(0.5, abs=0.01)
    assert np.all(piece.gain[100:900] == 1)
    assert piece.gain[-1] == pytest.approx(0, abs=0.01 + 1e-6)


def test_a_dissolve_crossfades_the_two_clips():
    pieces = pieces_of(two_clips(dissolve=0.5), AudioRange(0, 3.5))
    assert len(pieces) == 2
    out, in_ = at(pieces, "a.mp4", 1.75), at(pieces, "b.mp4", 1.75)
    assert out == pytest.approx(0.5, abs=0.02) and in_ == pytest.approx(0.5, abs=0.02)
    assert out + in_ == pytest.approx(1)


def test_clip_fades_and_dips_shape_the_sound():
    fades = [(ClipFade(FADE_IN, 0, 10), ClipFade(DIP, 15, 10))]
    pieces = pieces_of([video_element("a.mp4", 0, 3)], AudioRange(0, 3), fades=fades)
    assert at(pieces, "a.mp4", 0) == 0
    assert at(pieces, "a.mp4", 1.2) == pytest.approx(1)
    assert at(pieces, "a.mp4", 2.0) == pytest.approx(0)
    assert at(pieces, "a.mp4", 2.6) == pytest.approx(1)


def test_photos_give_no_piece():
    assert pieces_of([photo_element("p.jpg", 2)], AudioRange(0, 2)) == []


def test_volume_scales_the_gain_and_zero_gives_no_piece():
    (piece,) = pieces_of(two_clips(), AudioRange(2.5, 3.5, volume=1.5))
    assert piece.gain.max() == pytest.approx(1.5) and piece.volume == 1.5
    assert pieces_of(two_clips(), AudioRange(2.5, 3.5, volume=0)) == []


def test_a_range_across_two_clips_gives_one_piece_per_clip():
    first, second = pieces_of(two_clips(), AudioRange(1, 3))
    assert (first.source, first.start, len(first.gain), first.source_start) == ("a.mp4", 1000, 1000, 1.0)
    assert (second.source, second.start, len(second.gain), second.source_start) == ("b.mp4", 2000, 1000, 5.0)


def duck(pieces, seconds):
    curve = ducking_gain(pieces, 8 * RATE, rate=RATE, level=0.25, ramp=0.5)
    assert curve.dtype == np.float32 and len(curve) == 8 * DUCK_RATE
    return [float(curve[round(second * DUCK_RATE)]) for second in seconds]


def long_clip(*ranges):
    return pieces_of([video_element("a.mp4", 0, 8)], *ranges)


def test_ducking_ends_its_ramp_where_the_sound_starts():
    values = duck(long_clip(AudioRange(2, 3)), [1.4, 1.75, 2.0, 2.5, 2.999, 3.25, 3.6])
    assert values == pytest.approx([1, 0.625, 0.25, 0.25, 0.25, 0.625, 1], abs=0.01)


def test_ducking_follows_the_volume_and_the_lower_gain_wins():
    assert duck(long_clip(AudioRange(2, 3, volume=0.5)), [2.5]) == pytest.approx([0.625])
    assert duck(long_clip(AudioRange(2, 3, volume=1.5)), [2.5]) == pytest.approx([0.25])
    # 0.6 s apart: the two ramps overlap, and the lower gain of the two is kept.
    values = duck(long_clip(AudioRange(1, 2), AudioRange(2.6, 3)), [2.2, 2.3, 2.4])
    assert values == pytest.approx([0.55, 0.7, 0.55], abs=0.01)


def test_ranges_past_the_end_are_cut_with_a_warning():
    ranges, warnings = clip_ranges((AudioRange(1, 4), AudioRange(5, 6)), 3.0)
    assert ranges == (AudioRange(1, 3),) and len(warnings) == 2
    assert clip_ranges((AudioRange(1, 3),), 3.0) == ((AudioRange(1, 3),), [])


# --- decoding into one track (real FFmpeg) -----------------------------------------------------

HZ = 48000


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sources")
    sound_clip(folder / "low.mp4", RED, 3, audio="sine=frequency=440")
    sound_clip(folder / "high.mp4", GREEN, 3, audio="sine=frequency=880")
    solid_clip(folder / "mute.mp4", BLUE, 3)
    # The audio stream starts 0.5 s after the video, as in some phone clips.
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=3", "-itsoffset", "0.5",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=2.5",
           "-vf", BT709_FILTER, *X264, "-c:a", "aac", str(folder / "late.mp4"))
    (folder / "broken.mp4").write_bytes(b"not a video")
    return folder


def piece(source, start, seconds, *, source_start=0.0, clip=0):
    return Piece(clip, source, source_start, round(start * HZ), np.ones(round(seconds * HZ), dtype=np.float32), 1.0)


def build(sources, tmp_path, pieces, *, seconds=4.0):
    warnings = []
    track = build_clip_track(pieces, input_dir=sources, folder=tmp_path, total=round(seconds * HZ), rate=HZ,
                             config=RenderConfig(), runner=RUNNER, warn=warnings.append)
    return track, warnings


def stereo(track):
    return np.fromfile(track.track, dtype="<f4").reshape(-1, 2)


def level_at(samples, second, frequency, length=0.4):
    return tone_level(samples[round(second * HZ) : round((second + length) * HZ), 0], frequency)


def test_the_track_holds_each_tone_at_its_place(sources, tmp_path):
    track, warnings = build(sources, tmp_path, [piece("low.mp4", 0, 1), piece("high.mp4", 2, 1, clip=1)])
    samples = stereo(track)
    assert len(samples) == 4 * HZ and warnings == [] and track.failed == [] and len(track.heard) == 2
    assert level_at(samples, 0.3, 440) > 0.05 and level_at(samples, 0.3, 880) < 0.005
    assert level_at(samples, 2.3, 880) > 0.05 and level_at(samples, 2.3, 440) < 0.005
    assert np.abs(samples[round(1.1 * HZ) : round(1.9 * HZ)]).max() < 1e-4
    assert np.abs(samples[round(3.1 * HZ) :]).max() < 1e-4


def test_a_source_without_audio_is_silent_and_left_out(sources, tmp_path):
    assert build(sources, tmp_path, [piece("mute.mp4", 0, 1)]) == (None, [])


def test_an_unreadable_audio_stream_is_silent_with_a_warning(sources, tmp_path):
    pieces = [piece("broken.mp4", 0, 1), piece("broken.mp4", 1, 1), piece("low.mp4", 2, 1, clip=1)]
    track, warnings = build(sources, tmp_path, pieces)
    assert track.failed == ["broken.mp4"] and len(warnings) == 1 and "broken.mp4" in warnings[0]
    assert [heard.source for heard in track.heard] == ["low.mp4"]
    assert level_at(stereo(track), 2.3, 440) > 0.05


def test_sound_past_the_end_of_its_source_is_silent_without_a_warning(sources, tmp_path):
    track, warnings = build(sources, tmp_path, [piece("low.mp4", 0, 3, source_start=2.0)])
    assert warnings == [] and track.failed == []
    assert level_at(stereo(track), 0.3, 440) > 0.05 and level_at(stereo(track), 1.5, 440) < 0.005


def test_late_audio_stays_in_sync(sources, tmp_path):
    track, _ = build(sources, tmp_path, [piece("late.mp4", 0, 2)])
    samples = stereo(track)
    assert np.abs(samples[: round(0.4 * HZ)]).max() < 1e-3
    assert level_at(samples, 0.6, 440) > 0.05


def test_mono_44k_source_is_stereo_48k(sources, tmp_path):
    assert probe_file(sources / "low.mp4").audio.channels == 1
    track, _ = build(sources, tmp_path, [piece("low.mp4", 1, 1)], seconds=3)
    samples = stereo(track)
    assert samples.shape == (3 * HZ, 2)
    window = samples[round(1.3 * HZ) : round(1.7 * HZ)]
    assert tone_level(window[:, 0], 440) > 0.05 and np.array_equal(window[:, 0], window[:, 1])


def test_the_gain_file_is_the_ducking_curve(sources, tmp_path):
    track, _ = build(sources, tmp_path, [piece("low.mp4", 1, 1), piece("mute.mp4", 3, 0.5, clip=1)])
    expected = ducking_gain(track.heard, 4 * HZ, rate=HZ, level=0.25, ramp=0.5)
    assert np.array_equal(np.fromfile(track.gain, dtype="<f4"), expected)
    assert expected[3250] == 1  # the clip without audio does not lower the music


def test_a_range_follows_the_clips_it_was_planned_on():
    elements = [video_element("a.mp4", 0, 2), video_element("c.mp4", 0, 2)]
    # The plan had a third clip between them, 2-4 s, which was not rendered.
    planned = [(0.0, 2.0), (4.0, 6.0)]
    first, second = plan_pieces(elements, layout_of(elements), [(), ()], (AudioRange(1, 5),), rate=RATE, edge=0.1,
                                planned=planned)
    assert (first.source, first.start, len(first.gain)) == ("a.mp4", 1000, 1000)
    assert (second.source, second.start, len(second.gain), second.source_start) == ("c.mp4", 2000, 1000, 0.0)
    # Only the real edges of the range fade: not the points where it was split between the clips.
    assert first.gain[-1] == 1 and second.gain[0] == 1 and first.gain[0] == 0

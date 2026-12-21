"""The sound of the clips: where each source is heard on the timeline, and how the music ducks."""

from fractions import Fraction

import numpy as np
import pytest

from tests.render_fakes import (
    BLUE, BT709_FILTER, GREEN, RED, RUNNER, X264, ffmpeg, photo_element, probe_file, solid_clip, sound_clip, tone_level,
    video_element,
)
from vacation_memories.planning.edit_plan import DIP, FADE_IN, ClipAudio
from vacation_memories.planning.transitions import TransitionRules, layout_timeline
from vacation_memories.rendering.clip_audio import (
    DUCK_RATE, Piece, build_clip_track, ducking_gain, plan_pieces,
)
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import ClipFade

FPS = Fraction(10)
RATE = 1000  # one sample per millisecond: easy to count


def layout_of(elements):
    frames = [round(element.duration * 10) for element in elements]
    return layout_timeline(frames, [element.transition_in for element in elements], FPS, TransitionRules())


def pieces_of(elements, *, fades=None, edge=0.0):
    layout = layout_of(elements)
    fades = fades or [()] * len(elements)
    return plan_pieces(elements, layout, fades, rate=RATE, edge=edge)


def clip(source, start, end, sound=None, **extra):
    return video_element(source, start, end, audio=sound, **extra)


def two_clips(first=None, second=None, dissolve=0.0):
    """a.mp4 0-2 s of its source, then b.mp4 5-7 s: on the timeline 0-2 and 2-4 (less the dissolve)."""
    return [clip("a.mp4", 0, 2, first), clip("b.mp4", 5, 7, second, dissolve=dissolve)]


def at(pieces, source, seconds):
    """The gain of `source` at `seconds` of the timeline."""
    sample = round(seconds * RATE)
    for piece in pieces:
        if piece.source == source and piece.start <= sample < piece.start + len(piece.gain):
            return float(piece.gain[sample - piece.start])
    return 0.0


def test_a_stretch_inside_a_clip_gives_one_piece_at_the_matching_source_time():
    (piece,) = pieces_of(two_clips(second=ClipAudio(5.5, 6.5)))
    assert (piece.clip, piece.source) == (1, "b.mp4")
    assert piece.source_start == pytest.approx(5.5) and piece.start == 2500
    assert len(piece.gain) == 1000 and piece.gain[500] == 1 and piece.volume == 1


def test_the_edges_of_a_stretch_fade_in_and_out():
    (piece,) = pieces_of(two_clips(second=ClipAudio(5.5, 6.5)), edge=0.1)
    assert piece.gain[0] == 0 and piece.gain[50] == pytest.approx(0.5, abs=0.01)
    assert np.all(piece.gain[100:900] == 1)
    assert piece.gain[-1] == pytest.approx(0, abs=0.01 + 1e-6)


def test_the_user_fades_shape_the_gain():
    (piece,) = pieces_of([clip("a.mp4", 0, 4, ClipAudio(0, 4, fade_in=1.0, fade_out=0.5))], edge=0.1)
    assert piece.gain[RATE // 2] == pytest.approx(0.5, abs=0.01)  # halfway through the fade-in
    assert piece.gain[2 * RATE] == pytest.approx(1.0)
    assert piece.gain[int(3.75 * RATE)] == pytest.approx(0.5, abs=0.01)  # halfway through the fade-out


def test_a_fade_shorter_than_the_edge_uses_the_edge():
    (piece,) = pieces_of([clip("a.mp4", 0, 4, ClipAudio(0, 4, fade_in=0.02))], edge=0.1)
    assert piece.gain[0] == 0 and piece.gain[50] == pytest.approx(0.5, abs=0.01)
    assert piece.gain[100] == pytest.approx(1.0, abs=0.01)


def test_where_a_fade_and_the_edge_meet_the_lower_of_the_two_wins():
    # The fade-in lasts the whole sound: the fade at the end is the 0.1 s of the edge, inside it.
    (piece,) = pieces_of([clip("a.mp4", 0, 1, ClipAudio(0, 1, fade_in=1.0))], edge=0.1)
    assert piece.gain[950] == pytest.approx(0.5, abs=0.01)  # the lower of 0.95 and 0.5, not their product


def test_a_dissolve_crossfades_the_two_clips():
    pieces = pieces_of(two_clips(ClipAudio(0, 2), ClipAudio(5, 7), dissolve=0.5))
    assert len(pieces) == 2
    out, in_ = at(pieces, "a.mp4", 1.75), at(pieces, "b.mp4", 1.75)
    assert out == pytest.approx(0.5, abs=0.02) and in_ == pytest.approx(0.5, abs=0.02)
    assert out + in_ == pytest.approx(1)


def test_two_clips_across_a_dissolve_keep_their_own_volume():
    elements = two_clips(ClipAudio(0, 2, volume=0.5), ClipAudio(5, 7), dissolve=0.5)
    first, second = pieces_of(elements)
    assert first.volume == 0.5 and second.volume == 1.0
    assert at([first, second], "a.mp4", 1.0) == pytest.approx(0.5)
    assert at([first, second], "b.mp4", 3.0) == pytest.approx(1.0)


def test_clip_fades_and_dips_shape_the_sound():
    fades = [(ClipFade(FADE_IN, 0, 10), ClipFade(DIP, 15, 10))]
    pieces = pieces_of([clip("a.mp4", 0, 3, ClipAudio(0, 3))], fades=fades)
    assert at(pieces, "a.mp4", 0) == 0
    assert at(pieces, "a.mp4", 1.2) == pytest.approx(1)
    assert at(pieces, "a.mp4", 2.0) == pytest.approx(0)
    assert at(pieces, "a.mp4", 2.6) == pytest.approx(1)


def test_photos_and_silent_clips_give_no_piece():
    assert pieces_of([photo_element("p.jpg", 2), clip("a.mp4", 0, 2)]) == []


def test_volume_scales_the_gain_and_zero_gives_no_piece():
    (piece,) = pieces_of(two_clips(second=ClipAudio(5.5, 6.5, volume=1.5)))
    assert piece.gain.max() == pytest.approx(1.5) and piece.volume == 1.5
    assert pieces_of(two_clips(second=ClipAudio(5.5, 6.5, volume=0))) == []


def test_a_stretch_beyond_its_clip_is_heard_only_on_it():
    (piece,) = pieces_of(two_clips(first=ClipAudio(1, 9)), edge=0.1)
    assert (piece.source, piece.start, len(piece.gain), piece.source_start) == ("a.mp4", 1000, 1000, 1.0)
    assert piece.gain[-1] == pytest.approx(0, abs=0.01 + 1e-6)  # it still fades out where it is cut


def test_a_stretch_to_the_end_of_a_clip_reaches_the_end_of_what_is_shown():
    # 32 frames at 30 fps become 26 frames at 24 fps: the clip shown is longer than its extent.
    elements = [clip("a.mp4", 0, 32 / 30, ClipAudio(0, 32 / 30))]
    layout = layout_timeline([26], [elements[0].transition_in], Fraction(24), TransitionRules())
    (piece,) = plan_pieces(elements, layout, [()], rate=RATE, edge=0.0)
    assert len(piece.gain) == round(26 * RATE / 24)


def duck(pieces, seconds):
    curve = ducking_gain(pieces, 8 * RATE, rate=RATE, level=0.25, ramp=0.5)
    assert curve.dtype == np.float32 and len(curve) == 8 * DUCK_RATE
    return [float(curve[round(second * DUCK_RATE)]) for second in seconds]


def long_clip(*stretches):
    """Eight seconds of one source, as clips cut where each stretch ends: every stretch is heard where it says."""
    elements, begin = [], 0
    for sound in stretches:
        elements.append(clip("a.mp4", begin, sound.end, sound))
        begin = sound.end
    elements.append(clip("a.mp4", begin, 8))
    return pieces_of(elements)


def test_ducking_ends_its_ramp_where_the_sound_starts():
    values = duck(long_clip(ClipAudio(2, 3)), [1.4, 1.75, 2.0, 2.5, 2.999, 3.25, 3.6])
    assert values == pytest.approx([1, 0.625, 0.25, 0.25, 0.25, 0.625, 1], abs=0.01)


def test_ducking_follows_the_volume_and_the_lower_gain_wins():
    assert duck(long_clip(ClipAudio(2, 3, volume=0.5)), [2.5]) == pytest.approx([0.625])
    assert duck(long_clip(ClipAudio(2, 3, volume=1.5)), [2.5]) == pytest.approx([0.25])
    # 0.6 s apart: the two ramps overlap, and the lower gain of the two is kept.
    values = duck(long_clip(ClipAudio(1, 2), ClipAudio(2.6, 3)), [2.2, 2.3, 2.4])
    assert values == pytest.approx([0.55, 0.7, 0.55], abs=0.01)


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

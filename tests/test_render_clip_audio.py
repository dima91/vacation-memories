"""Whole renders with the sound of the clips: every clip has its own color and tone, so what is heard can be
checked against what is on screen."""

import pytest

from tests.render_fakes import (
    BLUE, GREEN, RED, audio_samples, close, color_at, halves_photo, make_plan, music_file, photo_element, solid_clip,
    sound_clip, tone_level, video_element,
)
from vacation_memories.core.process import ToolRunner
from vacation_memories.core.workdir import StatusWriter
from vacation_memories.planning.edit_plan import AudioPlan, AudioRange
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.renderer import RenderOptions, render_plan

NO_FADES = RenderConfig(fade_in_seconds=0, fade_out_seconds=0)
LOW, MIDDLE, HIGH, MUSIC = 440, 660, 880, 220
TONES = (LOW, MIDDLE, HIGH)
HEARD = 0.03  # the tones are generated with an amplitude of 0.125
SILENT = 0.003


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    for name, color, frequency in (("low.mp4", RED, LOW), ("middle.mp4", GREEN, MIDDLE), ("high.mp4", BLUE, HIGH)):
        sound_clip(root / name, color, 2.0, audio=f"sine=frequency={frequency}")
    sound_clip(root / "loud.mp4", RED, 2.0, audio="aevalsrc=0.9*sin(2*PI*440*t)")
    solid_clip(root / "mute.mp4", GREEN, 2.0)
    halves_photo(root / "photo.jpg", (255, 0, 0), (0, 0, 255))
    music_file(root / "music.wav", 20.0, frequency=MUSIC)
    return root


def three_clips(**dissolves):
    return [
        video_element("low.mp4", 0, 2),
        video_element("middle.mp4", 0, 2, dissolve=dissolves.get("second", 0.0)),
        video_element("high.mp4", 0, 2, dissolve=dissolves.get("third", 0.0)),
    ]


def sound(*ranges) -> dict:
    return {"audio": AudioPlan(tuple(ranges))}


def render(plan, media, tmp_path, *, music=False, preview=False, name="out.mp4", status=None, **options):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    opts = RenderOptions(config=NO_FADES, music=media / "music.wav" if music else None, preview=preview, **options)
    result = render_plan(plan, input_dir=media, workdir=work, output=tmp_path / name, options=opts, status=status)
    assert result.ok, result.report["checks"]
    return result


def level(path, second, frequency, length=0.4):
    """The level of `frequency` in the `length` seconds centered on `second`."""
    return tone_level(audio_samples(path, second - length / 2, length), frequency)


def heard(path, second, length=0.4) -> set[int]:
    return {frequency for frequency in TONES if level(path, second, frequency, length) > HEARD}


@pytest.fixture
def commands(monkeypatch):
    """Every FFmpeg command of the render."""
    recorded = []
    run = ToolRunner.ffmpeg

    def record(self, arguments, **kwargs):
        recorded.append(arguments)
        return run(self, arguments, **kwargs)

    monkeypatch.setattr(ToolRunner, "ffmpeg", record)
    return recorded


def test_each_tone_is_heard_in_its_range_and_nowhere_else(media, tmp_path):
    result = render(make_plan(three_clips(), **sound(AudioRange(2.2, 3.8))), media, tmp_path)
    assert heard(result.output, 2.6) == {MIDDLE} and heard(result.output, 3.4) == {MIDDLE}
    for second in (1.0, 1.9, 4.4, 5.0):
        assert all(level(result.output, second, tone, 0.2) < SILENT for tone in TONES), second
    assert result.report["clip_audio"] == {"ranges": 1, "heard_seconds": 1.6, "failed": []}


def test_music_is_ducked_inside_a_range_and_back_outside(media, tmp_path):
    result = render(make_plan(three_clips(), **sound(AudioRange(2, 4))), media, tmp_path, music=True)
    before, inside, after = (level(result.output, second, MUSIC) for second in (0.8, 3.0, 5.2))
    assert inside / before == pytest.approx(0.25, abs=0.03) and after == pytest.approx(before, rel=0.05)
    assert heard(result.output, 3.0) == {MIDDLE}


def test_volume_zero_leaves_the_music_alone(media, tmp_path, commands):
    result = render(make_plan(three_clips(), **sound(AudioRange(2, 4, volume=0))), media, tmp_path, music=True)
    assert heard(result.output, 3.0) == set()
    assert level(result.output, 3.0, MUSIC) == pytest.approx(level(result.output, 0.8, MUSIC), rel=0.05)
    assert result.report["clip_audio"] == {"ranges": 1, "heard_seconds": 0.0, "failed": []}
    assert "f32le" not in commands[-1]


def test_a_volume_of_one_and_a_half_is_held_by_the_limiter(media, tmp_path):
    plan = make_plan([video_element("loud.mp4", 0, 2)], **sound(AudioRange(0, 2, volume=1.5)))
    result = render(plan, media, tmp_path, music=True)
    samples = audio_samples(result.output)
    assert 0.8 < abs(samples).max() <= 0.99  # 1.35 without the limiter


def test_a_photo_or_a_clip_without_audio_is_silent_and_does_not_duck(media, tmp_path):
    elements = [video_element("low.mp4", 0, 2), photo_element("photo.jpg", 2), video_element("mute.mp4", 0, 2)]
    result = render(make_plan(elements, **sound(AudioRange(2.2, 5.8))), media, tmp_path, music=True)
    reference = level(result.output, 0.8, MUSIC)
    for second in (3.0, 5.0):
        assert heard(result.output, second) == set()
        assert level(result.output, second, MUSIC) == pytest.approx(reference, rel=0.05)
    assert result.report["clip_audio"]["heard_seconds"] == 0.0


def test_without_music_the_clips_are_still_heard(media, tmp_path):
    result = render(make_plan(three_clips(), **sound(AudioRange(0, 6))), media, tmp_path)
    assert [heard(result.output, second) for second in (1.0, 3.0, 5.0)] == [{LOW}, {MIDDLE}, {HIGH}]


def test_a_range_past_the_end_is_cut_with_a_warning(media, tmp_path):
    result = render(make_plan(three_clips(), **sound(AudioRange(4, 10))), media, tmp_path)
    assert any("ends after the video" in warning for warning in result.report["warnings"])
    assert result.report["clip_audio"]["heard_seconds"] == pytest.approx(2.0)
    assert heard(result.output, 5.0) == {HIGH}


@pytest.mark.parametrize("extra", [{}, {"audio": AudioPlan(())}], ids=["no block", "no ranges"])
def test_a_plan_without_ranges_runs_the_same_final_command(media, tmp_path, commands, extra):
    result = render(make_plan(three_clips(), **extra), media, tmp_path, music=True)
    final = commands[-1]
    graph = final[final.index("-filter_complex") + 1]
    assert result.report["clip_audio"] is None
    assert "f32le" not in final and "amultiply" not in graph and graph.endswith("[aout]")


def test_a_skipped_clip_moves_the_sound_with_the_picture(media, tmp_path):
    elements = [video_element("low.mp4", 0, 2), video_element("gone.mp4", 0, 2), video_element("high.mp4", 0, 2)]
    result = render(make_plan(elements, **sound(AudioRange(0, 6))), media, tmp_path)
    assert close(color_at(result.output, 3.0), (0, 0, 255))
    assert heard(result.output, 3.0) == {HIGH} and heard(result.output, 1.0) == {LOW}


def test_a_dissolve_across_blocks_crossfades_the_sound(media, tmp_path):
    plan = make_plan(three_clips(second=0.5, third=0.5), **sound(AudioRange(0, 5)))
    result = render(plan, media, tmp_path, block_size=2)
    assert result.report["blocks"] == [2, 1] and result.report["transitions"]["dissolves"] == 2
    assert heard(result.output, 3.25, 0.2) == {MIDDLE, HIGH}
    assert heard(result.output, 2.5) == {MIDDLE} and heard(result.output, 4.2) == {HIGH}


def test_the_preview_has_the_sound_at_the_same_seconds(media, tmp_path):
    plan = make_plan(three_clips(), **sound(AudioRange(2.2, 3.8)))
    result = render(plan, media, tmp_path, preview=True)
    assert [heard(result.output, second) for second in (1.0, 3.0, 5.0)] == [set(), {MIDDLE}, set()]


def test_the_sound_of_the_clips_is_a_phase_of_its_own_and_leaves_no_temporary_files(media, tmp_path, monkeypatch):
    phases = []
    update = StatusWriter.update

    def record(self, **fields):
        if fields.get("phase") and (not phases or phases[-1] != fields["phase"]):
            phases.append(fields["phase"])
        return update(self, **fields)

    monkeypatch.setattr(StatusWriter, "update", record)
    status = StatusWriter(tmp_path / "status.json")
    status.start()
    render(make_plan(three_clips(), **sound(AudioRange(0, 6))), media, tmp_path, status=status)
    assert phases == [
        "normalizing segments", "preparing the sound of the clips", "encoding the video", "verifying the file",
    ]
    assert list((tmp_path / "work" / "tmp").iterdir()) == []


def test_after_a_skipped_clip_a_range_stays_on_the_clip_it_was_planned_on(media, tmp_path):
    elements = [video_element("low.mp4", 0, 2), video_element("gone.mp4", 0, 2), video_element("high.mp4", 0, 2)]
    result = render(make_plan(elements, **sound(AudioRange(4.2, 5.8))), media, tmp_path)
    # The third clip plays from 2 s on in the video: its range moves with it.
    assert heard(result.output, 3.0) == {HIGH} and heard(result.output, 1.0) == set()
    assert result.report["clip_audio"] == {"ranges": 1, "heard_seconds": 1.6, "failed": []}
    assert not any("sound range" in warning for warning in result.report["warnings"])


def test_a_range_on_a_skipped_clip_is_not_heard_on_its_neighbors(media, tmp_path):
    elements = [video_element("low.mp4", 0, 2), video_element("gone.mp4", 0, 2), video_element("high.mp4", 0, 2)]
    result = render(make_plan(elements, **sound(AudioRange(2, 4))), media, tmp_path)
    assert result.report["clip_audio"]["heard_seconds"] == 0.0


def test_in_the_preview_a_range_on_one_clip_does_not_reach_the_next(media, tmp_path):
    # 32 frames at 30 fps become 26 at 24 fps: by the sixth clip the preview is 0.083 s behind the plan.
    length = 32 / 30
    names = ["low.mp4", "high.mp4"] * 4
    elements = [video_element(name, 0, length) for name in names]
    result = render(make_plan(elements, **sound(AudioRange(5 * length, 6 * length))), media, tmp_path, preview=True)
    shown = 26 / 24
    assert result.report["clip_audio"]["heard_seconds"] == pytest.approx(shown, abs=0.002)
    assert level(result.output, 5 * shown - 0.045, LOW, 0.07) < SILENT  # the fifth clip is not in the range
    assert level(result.output, 5.5 * shown, HIGH) > HEARD
    assert not any("sound range" in warning for warning in result.report["warnings"])

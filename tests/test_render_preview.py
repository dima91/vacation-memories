"""The preview joins the cached pieces without encoding the video again, and falls back to the whole encode."""

import subprocess

import pytest
from render_fakes import (
    BLUE,
    GREEN,
    RED,
    RUNNER,
    close,
    frame_at,
    halves_photo,
    make_plan,
    photo_element,
    solid_clip,
    video_element,
)

from vacation_memories.analysis.media_probe import video_packet_times
from vacation_memories.core.process import ToolError, ToolRunner
from vacation_memories.planning.edit_plan import DIP, FADE_IN, FADE_OUT, Effect
from vacation_memories.rendering import renderer, segments
from vacation_memories.rendering.assembly import Assembler
from vacation_memories.rendering.render_checks import Check
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.renderer import RenderOptions, render_plan

NO_FADES = RenderConfig(fade_in_seconds=0, fade_out_seconds=0)
PURE_RED, PURE_BLUE, PURE_GREEN = (255, 0, 0), (0, 0, 255), (0, 255, 0)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    solid_clip(root / "red4.mp4", RED, 4.0)
    solid_clip(root / "blue4.mp4", BLUE, 4.0)
    solid_clip(root / "green4.mp4", GREEN, 4.0)
    halves_photo(root / "photo.jpg", (255, 0, 0), (0, 0, 255))
    return root


def clip(source: str, *effects: Effect):
    return video_element(source, 0, 4, effects=effects)


def faded_plan(dip_color: str = "black"):
    return make_plan([
        clip("red4.mp4", Effect("out", FADE_OUT, 3.0, 1.0)),
        clip("blue4.mp4", Effect("dip", DIP, 1.5, 1.0, color=dip_color)),
        clip("green4.mp4", Effect("in", FADE_IN, 0.0, 1.0)),
    ])


def preview(plan, media, tmp_path, *, name="out.mp4"):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return render_plan(plan, input_dir=media, workdir=work, output=tmp_path / name,
                       options=RenderOptions(config=NO_FADES, preview=True))


def frames(path) -> int:
    return len(video_packet_times(path, RUNNER, seconds=None))


def decode_errors(path) -> str:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"]
    return subprocess.run(command, capture_output=True, text=True, check=True).stderr


@pytest.fixture
def encodes(monkeypatch):
    """The outputs of the FFmpeg commands that encode video, as they run."""
    seen = []
    original = ToolRunner.run

    def run(self, command, **kwargs):
        if command[0] == "ffmpeg" and "libx264" in command:
            seen.append(command[-1])
        return original(self, command, **kwargs)

    monkeypatch.setattr(ToolRunner, "run", run)
    return seen


def color_at(path, seconds: float) -> tuple[int, int, int]:
    image = frame_at(path, seconds, fps=24)
    return image.getpixel((image.width // 2, image.height // 2))


def dark(path, seconds: float) -> bool:
    return sum(color_at(path, seconds)) < 60


def assert_faded_picture(path):
    assert frames(path) == 288  # 12 s at 24 fps
    assert dark(path, 3.97) and dark(path, 6.0) and dark(path, 8.0)
    assert close(color_at(path, 4.4), PURE_BLUE) and close(color_at(path, 10.0), PURE_GREEN)
    assert close(color_at(path, 2.0), PURE_RED)


def test_a_preview_joins_the_pieces_with_their_effects_without_a_last_encode(media, tmp_path, encodes):
    result = preview(faded_plan(), media, tmp_path)
    assert result.ok
    assert result.report["encoder"]["name"] == "copy" and result.report["blocks"] == []
    assert_faded_picture(result.output)
    assert decode_errors(result.output) == ""
    assert len(encodes) == 6  # three segments and their three faded pieces, never the whole video
    assert list((tmp_path / "work" / "tmp").iterdir()) == []


def test_only_what_changed_is_encoded_again(media, tmp_path, encodes):
    preview(faded_plan(), media, tmp_path)
    encodes.clear()
    assert preview(faded_plan(), media, tmp_path).ok and encodes == []
    result = preview(faded_plan(dip_color="white"), media, tmp_path)
    assert result.ok and len(encodes) == 1
    assert sum(color_at(result.output, 6.0)) > 700  # the dip is white now


def fail(self, *args, **kwargs):
    raise ToolError(["ffmpeg"], 1, "joined nothing")


def join_only_the_first_piece(original):
    def join(self, pieces, frames, target, *args, **kwargs):
        original(self, pieces[:1], frames, target, *args, **kwargs)

    return join


@pytest.mark.parametrize("broken", ["command", "checks"])
def test_a_preview_that_cannot_be_joined_is_encoded_whole(media, tmp_path, monkeypatch, broken):
    replacement = fail if broken == "command" else join_only_the_first_piece(Assembler.join)
    monkeypatch.setattr(Assembler, "join", replacement)
    result = preview(faded_plan(), media, tmp_path)
    assert result.ok and result.report["encoder"]["name"] == "libx264" and result.report["blocks"] == [3]
    assert_faded_picture(result.output)
    assert any("encoding it whole" in warning for warning in result.report["warnings"])


def test_a_segment_made_with_the_conservative_parameters_joins_the_others(media, tmp_path, monkeypatch):
    original = segments.check_segment
    failures = [True]

    def check(path, *args, **kwargs):
        if failures and path.suffixes[-2:] == [".tmp", ".mp4"]:
            failures.pop()
            return [Check("frame-rate", False, "forced")]
        return original(path, *args, **kwargs)

    monkeypatch.setattr(segments, "check_segment", check)
    plan = make_plan([clip("red4.mp4"), photo_element("photo.jpg", 2.0), clip("blue4.mp4")])
    result = preview(plan, media, tmp_path)
    assert result.ok and result.report["segments"]["regenerated"] == ["red4.mp4"]
    assert result.report["encoder"]["name"] == "copy"
    assert frames(result.output) == 240 and decode_errors(result.output) == ""


def test_pieces_that_are_not_whole_milliseconds_long_stay_on_the_frame_grid(media, tmp_path):
    # 26 frames at 24 fps are 1.083333 s, which the container of a segment rounds to 1.084.
    result = preview(make_plan([video_element("red4.mp4", 0, 32 / 30) for _ in range(8)]), media, tmp_path)
    assert result.ok and result.report["encoder"]["name"] == "copy"
    times = sorted(pts for pts, _ in video_packet_times(result.output, RUNNER, seconds=None))
    assert len(times) == 208
    assert [round((b - a) * 24, 3) for a, b in zip(times, times[1:])] == [1.0] * 207


@pytest.mark.parametrize("path", ["joined", "encoded whole", "export"])
def test_only_the_preview_uses_the_fast_aac_coder(media, tmp_path, monkeypatch, path):
    finals = []
    original = ToolRunner.run

    def run(self, command, **kwargs):
        if command[0] == "ffmpeg" and "aac" in command:
            finals.append(command)
        return original(self, command, **kwargs)

    monkeypatch.setattr(ToolRunner, "run", run)
    if path == "encoded whole":
        monkeypatch.setattr(Assembler, "join", fail)
    result = render_plan(make_plan([clip("red4.mp4")]), input_dir=media, workdir=tmp_path, output=tmp_path / "o.mp4",
                         options=RenderOptions(config=NO_FADES, preview=path != "export"))
    assert result.ok
    (final,) = finals
    coder = final[final.index("-aac_coder") + 1] if "-aac_coder" in final else None
    assert coder == (None if path == "export" else "fast")


def export(plan, media, tmp_path):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return render_plan(plan, input_dir=media, workdir=work, output=tmp_path / "final.mp4",
                       options=RenderOptions(config=NO_FADES))


def cached(tmp_path) -> set[str]:
    return {path.name for path in (tmp_path / "work" / "segments").iterdir()}


def test_an_export_keeps_only_its_segments_and_those_of_the_preview(media, tmp_path, encodes):
    export(make_plan([video_element("blue4.mp4", 0, 2)]), media, tmp_path)
    superseded = cached(tmp_path)
    preview(faded_plan(), media, tmp_path)
    of_the_preview = cached(tmp_path) - superseded
    assert superseded <= cached(tmp_path)  # a preview deletes nothing

    assert export(make_plan([clip("red4.mp4")]), media, tmp_path).ok
    assert len(superseded) == 2 and not superseded & cached(tmp_path)  # the segment and its notes
    assert of_the_preview <= cached(tmp_path)
    assert len(cached(tmp_path) - of_the_preview) == 2  # the segment of the export and its notes

    encodes.clear()
    assert preview(faded_plan(), media, tmp_path).ok and encodes == []


def test_a_failed_export_deletes_no_segment(media, tmp_path, monkeypatch):
    export(make_plan([clip("red4.mp4")]), media, tmp_path)
    before = cached(tmp_path)
    monkeypatch.setattr(renderer, "check_final", lambda *args, **kwargs: [Check("duration", False, "forced")])
    assert not export(make_plan([clip("blue4.mp4")]), media, tmp_path).ok
    assert before <= cached(tmp_path)


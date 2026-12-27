"""Thumbnails, waveforms and per-clip previews of the editor: caches that follow their source. Synthetic media only."""

import json
import os
import threading
import time
import wave

import numpy as np
import pytest
from editor_fakes import make_media

from tests.render_fakes import (
    BLUE, BT709_FILTER, RED, X264, audio_samples, ffmpeg, probe_file, solid_clip, sound_clip, tone_level,
)

from vacation_memories.core.process import ToolRunner
from vacation_memories.editor import media
from vacation_memories.editor.errors import ApiError
from vacation_memories.planning.edit_plan import ClipAudio, OutputSpec, PlanElement

OUTPUT = OutputSpec(1920, 1080, 30.0)


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media-tests"))


@pytest.fixture
def workdir(tmp_path):
    return tmp_path / "project"


def first(root, pattern):
    return next(root.rglob(pattern))


def test_the_thumbnail_of_a_photo_is_a_small_jpeg_in_the_cache(library, workdir):
    photo = first(library / "trip", "*.jpg")
    path = media.thumbnail(workdir, photo, "photo", ToolRunner())
    assert path.parent == workdir / "ui" / "thumbs" and path.read_bytes()[:2] == b"\xff\xd8"
    from PIL import Image

    with Image.open(path) as image:
        assert max(image.size) <= media.THUMB_LONG_SIDE


def test_the_thumbnail_is_made_once_and_again_when_the_photo_changes(library, workdir, tmp_path):
    photo = tmp_path / "p.jpg"
    photo.write_bytes(first(library / "trip", "*.jpg").read_bytes())
    path = media.thumbnail(workdir, photo, "photo", ToolRunner())
    stamp = path.stat().st_mtime_ns
    assert media.thumbnail(workdir, photo, "photo", ToolRunner()).stat().st_mtime_ns == stamp
    time.sleep(0.05)  # file times are coarse: the rewritten thumbnail must not share the first one's
    later = time.time() + 10
    os.utime(photo, (later, later))
    assert media.thumbnail(workdir, photo, "photo", ToolRunner()).stat().st_mtime_ns != stamp


def test_the_thumbnail_of_a_video_is_a_frame_at_the_time_asked(library, workdir):
    video = first(library / "trip", "*.mp4")
    early = media.thumbnail(workdir, video, "video", ToolRunner(), 0.5)
    late = media.thumbnail(workdir, video, "video", ToolRunner(), 4.5)
    assert early != late and early.read_bytes()[:2] == b"\xff\xd8" and early.read_bytes() != late.read_bytes()


def test_a_time_past_the_end_of_the_video_is_an_error_not_an_empty_file(library, workdir):
    with pytest.raises(ApiError) as error:
        media.thumbnail(workdir, first(library / "trip", "*.mp4"), "video", ToolRunner(), 500)
    assert error.value.status == 422
    assert not list((workdir / "ui" / "thumbs").glob("*.tmp"))


def test_an_unreadable_photo_is_a_422(workdir, tmp_path):
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not a photo")
    with pytest.raises(ApiError) as error:
        media.thumbnail(workdir, broken, "photo", ToolRunner())
    assert error.value.status == 422 and not list((workdir / "ui" / "thumbs").glob(".*"))


def write_wave(path, samples, rate=8000):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"".join(int(value).to_bytes(2, "little", signed=True) for value in samples))


def test_the_waveform_has_the_peaks_and_the_length(workdir, tmp_path):
    track = tmp_path / "quiet-then-loud.wav"
    write_wave(track, [1000] * 8000 + [20000] * 8000)  # 1 s quiet, 1 s loud
    path = media.waveform(workdir, track, ToolRunner(), buckets=10)
    data = json.loads(path.read_text())
    assert data["duration"] == pytest.approx(2.0, abs=0.05) and len(data["peaks"]) == 10
    assert max(data["peaks"][:4]) < 0.05 and min(data["peaks"][6:]) > 0.55


def test_the_waveform_is_cached_until_the_track_changes(workdir, tmp_path):
    track = tmp_path / "t.wav"
    write_wave(track, [5000] * 8000)
    path = media.waveform(workdir, track, ToolRunner())
    stamp = path.stat().st_mtime_ns
    assert media.waveform(workdir, track, ToolRunner()).stat().st_mtime_ns == stamp
    write_wave(track, [9000] * 16000)
    assert json.loads(media.waveform(workdir, track, ToolRunner()).read_text())["duration"] == pytest.approx(2.0, abs=0.05)


def test_a_track_that_is_not_audio_is_a_422(workdir, tmp_path):
    track = tmp_path / "t.wav"
    track.write_bytes(b"not audio")
    with pytest.raises(ApiError) as error:
        media.waveform(workdir, track, ToolRunner())
    assert error.value.status == 422


def test_the_clip_frame_follows_the_plans_proportions():
    assert media.clip_size(OutputSpec(1920, 1080, 30)) == (640, 360)
    assert media.clip_size(OutputSpec(1080, 1920, 30)) == (360, 640)
    assert media.clip_size(OutputSpec(1080, 1080, 30)) == (360, 360)


def probe_size(path):
    import subprocess

    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,duration", "-of", "json", str(path)], capture_output=True, text=True,
                         check=True).stdout
    stream = json.loads(out)["streams"][0]
    return stream["width"], stream["height"], float(stream["duration"])


def test_the_preview_of_a_photo_lasts_as_long_as_the_photo(library, workdir):
    source = first(library / "trip", "*.jpg")
    element = PlanElement(source.relative_to(library / "trip").as_posix(), "photo", 2.0, id="p")
    path = media.clip_preview(workdir, library / "trip", element, OUTPUT, ToolRunner())
    width, height, duration = probe_size(path)
    assert (width, height) == (640, 360) and duration == pytest.approx(2.0, abs=0.2)
    assert path.parent == workdir / "ui" / "clips" and not list(path.parent.glob(".*"))


def test_the_preview_of_a_moment_is_that_stretch_and_a_trim_replaces_the_old_preview(library, workdir):
    source = first(library / "trip", "*.mp4").relative_to(library / "trip").as_posix()
    full = PlanElement(source, "video", 4.0, start=1.0, end=5.0, id="m")
    path = media.clip_preview(workdir, library / "trip", full, OUTPUT, ToolRunner())
    assert probe_size(path)[2] == pytest.approx(4.0, abs=0.3)
    assert media.clip_preview(workdir, library / "trip", full, OUTPUT, ToolRunner()) == path  # cached
    trimmed = PlanElement(source, "video", 2.0, start=1.0, end=3.0, id="m")  # the same element, trimmed
    again = media.clip_preview(workdir, library / "trip", trimmed, OUTPUT, ToolRunner())
    assert again != path and probe_size(again)[2] == pytest.approx(2.0, abs=0.3)
    assert not path.exists() and len(list(again.parent.glob("*.mp4"))) == 1


def test_the_preview_of_a_clip_whose_file_is_gone_is_a_404(workdir, tmp_path):
    with pytest.raises(ApiError) as error:
        media.clip_preview(workdir, tmp_path, PlanElement("gone.jpg", "photo", 2.0), OUTPUT, ToolRunner())
    assert error.value.status == 404


class HeldRunner(ToolRunner):
    """An FFmpeg that works until the test lets it finish."""

    def __init__(self):
        super().__init__()
        self.started, self.release = threading.Event(), threading.Event()

    def ffmpeg(self, args, *, timeout=None):
        self.started.set()
        assert self.release.wait(30)
        with open(args[-1], "wb") as output:
            output.write(b"made")


def test_the_preview_of_a_long_moment_does_not_hold_the_others(workdir, tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"a video")
    held, quick = HeldRunner(), HeldRunner()
    quick.release.set()

    def make(seconds, runner):
        element = PlanElement("a.mp4", "video", seconds, start=0.0, end=seconds, id=f"m{seconds}")
        thread = threading.Thread(target=media.clip_preview, args=(workdir, tmp_path, element, OUTPUT, runner))
        thread.start()
        return thread

    threads = [make(600.0, held)]
    try:
        assert held.started.wait(10)
        threads.append(make(6.0, quick))
        assert quick.started.wait(5), "the short preview waits for the long one"
    finally:
        held.release.set()
        for thread in threads:
            thread.join(10)


# --- the sound of the videos --------------------------------------------------------------------------------------------


def sound_of(workdir, source, **options):
    path = media.waveform(workdir, source, ToolRunner(), per_second=media.SOUND_PEAKS_PER_SECOND, **options)
    return json.loads(path.read_text())


def test_the_sound_of_a_long_video_is_capped_and_a_short_clip_still_has_bars(workdir, tmp_path):
    long = tmp_path / "long.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=64x36:r=1:d=1500", "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=8000:duration=1500", "-vf", BT709_FILTER, *X264, "-c:a", "aac", str(long))
    data = sound_of(workdir, long)
    assert data["duration"] == pytest.approx(1500, abs=1)
    assert len(data["peaks"]) == media.SOUND_MAX_BUCKETS == 12000
    assert len(data["peaks"]) * 4 / data["duration"] >= 10  # the bars of a 4 s clip of it


def test_the_sound_of_a_short_video_has_ten_peaks_a_second(workdir, tmp_path):
    clip = sound_clip(tmp_path / "a.mp4", RED, 3)
    data = sound_of(workdir, clip)
    assert len(data["peaks"]) == pytest.approx(30, abs=2) and max(data["peaks"]) > 0.05


def test_the_sound_that_starts_late_is_drawn_late(workdir, tmp_path):
    late = tmp_path / "late.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=3", "-itsoffset", "1.0", "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=44100:duration=2", "-vf", BT709_FILTER, *X264, "-c:a", "aac", str(late))
    peaks = sound_of(workdir, late)["peaks"]
    assert max(peaks[:8]) < 0.01 and max(peaks[12:]) > 0.05


def test_the_waveform_of_a_track_and_the_sound_of_a_video_do_not_share_a_cache(workdir, tmp_path):
    clip = sound_clip(tmp_path / "a.mp4", RED, 3)
    assert len(sound_of(workdir, clip)["peaks"]) < 40
    assert len(json.loads(media.waveform(workdir, clip, ToolRunner()).read_text())["peaks"]) == media.WAVEFORM_BUCKETS


@pytest.mark.parametrize("name, code", [("mute.mp4", "no_sound"), ("broken.mp4", "unreadable_media")])
def test_a_video_with_no_sound_to_draw_is_a_422_with_its_code(workdir, tmp_path, name, code):
    source = tmp_path / name
    if name == "mute.mp4":
        solid_clip(source, BLUE, 1)
    else:
        source.write_bytes(b"not a video")
    with pytest.raises(ApiError) as error:
        sound_of(workdir, source)
    assert (error.value.status, error.value.code) == (422, code)


def preview(workdir, root, element):
    return media.clip_preview(workdir, root, element, OUTPUT, ToolRunner())


def heard_level(path, second, length=0.2):
    return tone_level(audio_samples(path, second - length / 2, length), 440)


def clip_with_sound(source, **sound):
    """Seconds 1-5 of `source`; its sound, if any, is given in seconds of the source."""
    return PlanElement(source, "video", 4.0, start=1.0, end=5.0, id="m",
                       audio=ClipAudio(**sound) if sound else None)


def test_the_preview_of_a_clip_plays_its_sound_with_volume_and_fades(workdir, tmp_path):
    sound_clip(tmp_path / "a.mp4", RED, 5)
    # The whole sound at full volume, as the reference: the mono source becomes stereo as in the render.
    full = heard_level(preview(workdir, tmp_path, clip_with_sound("a.mp4", start=1.0, end=5.0)), 2.2, 0.6)
    assert full > 0.05
    path = preview(workdir, tmp_path, clip_with_sound("a.mp4", start=2.0, end=4.0, volume=0.5, fade_in=0.5))
    # In the preview, which starts at second 1 of the source, the sound goes from 1 to 3 s.
    assert heard_level(path, 0.5, 0.6) < 0.003 and heard_level(path, 3.5, 0.6) < 0.003
    assert heard_level(path, 1.25) / full == pytest.approx(0.25, abs=0.03)  # halfway through the fade-in
    assert heard_level(path, 2.2, 0.6) / full == pytest.approx(0.5, abs=0.03)
    assert probe_size(path)[2] == pytest.approx(4.0, abs=0.3)


def test_the_preview_of_a_silent_clip_has_no_sound(workdir, tmp_path):
    sound_clip(tmp_path / "a.mp4", RED, 5)
    assert probe_file(preview(workdir, tmp_path, clip_with_sound("a.mp4"))).audio is None


def test_a_changed_sound_makes_a_new_preview(workdir, tmp_path):
    sound_clip(tmp_path / "a.mp4", RED, 5)
    first = preview(workdir, tmp_path, clip_with_sound("a.mp4", start=1.0, end=5.0))
    assert preview(workdir, tmp_path, clip_with_sound("a.mp4", start=1.0, end=5.0)) == first
    second = preview(workdir, tmp_path, clip_with_sound("a.mp4", start=1.0, end=5.0, volume=0.2))
    assert second != first and not first.exists()


def test_a_clip_with_sound_on_a_silent_file_has_a_preview_without_it(workdir, tmp_path):
    solid_clip(tmp_path / "mute.mp4", BLUE, 5)
    path = preview(workdir, tmp_path, clip_with_sound("mute.mp4", start=1.0, end=5.0))
    assert probe_file(path).audio is None and np.isclose(probe_size(path)[2], 4.0, atol=0.3)

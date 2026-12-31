import logging
import os
import signal
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from vacation_memories.analysis import metadata_extractor as me
from vacation_memories.analysis.cache_manager import CacheManager
from vacation_memories.analysis.media_scanner import MediaFile, scan_media
from vacation_memories.core.process import Interrupted, ShutdownController, ToolRunner
from vacation_memories.evaluate import synthetic_media as sm


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    manifest = sm.populate(root, seed=1)
    files = {f.rel_path: f for f in scan_media(root)}
    return root, manifest, files


def media_at(path: Path, kind: str, root: Path) -> MediaFile:
    info = path.stat()
    return MediaFile(path, path.relative_to(root), kind, info.st_size, info.st_mtime_ns)


def test_extracted_metadata_matches_the_generator_ground_truth(reference):
    _root, manifest, files = reference
    for truth in manifest:
        if truth.expected_kind is None:
            continue
        meta = me.extract_metadata(files[truth.rel_path], assume_tz="UTC")
        assert meta.kind == truth.expected_kind, truth.rel_path
        assert (meta.width, meta.height) == (truth.width, truth.height), truth.rel_path
        assert meta.date_source == truth.date_source, truth.rel_path
        if truth.capture_datetime is not None:
            assert meta.capture_datetime == truth.capture_datetime, truth.rel_path
            assert meta.assumed_tz is None
        if truth.duration is None:
            assert meta.duration is None and meta.fps is None
        else:
            assert meta.duration == pytest.approx(truth.duration, abs=0.25), truth.rel_path
            assert meta.fps == pytest.approx(10.0)


def test_exif_orientation_and_video_rotation_are_reported(reference):
    _root, _manifest, files = reference
    photo = me.extract_metadata(files[Path("2023-07-14_beach/IMG_0002.jpg")], assume_tz="UTC")
    assert photo.exif_orientation == 6 and photo.rotation == 0
    video = me.extract_metadata(files[Path("2023-07-15_town/VID_0004.mp4")], assume_tz="UTC")
    assert video.rotation in (90, 270) and video.exif_orientation == 1


def test_mtime_fallback_uses_the_assumed_time_zone(reference):
    _root, _manifest, files = reference
    png = files[Path("2023-07-14_beach/IMG_0003.png")]  # mtime: 2023-07-14 12:00 UTC
    utc = me.extract_metadata(png, assume_tz="UTC")
    auckland = me.extract_metadata(png, assume_tz="Pacific/Auckland")
    assert (utc.capture_datetime, utc.date_source, utc.assumed_tz) == (datetime(2023, 7, 14, 12), "mtime", "UTC")
    assert auckland.capture_datetime == datetime(2023, 7, 15, 0, 0)
    assert auckland.assumed_tz == "Pacific/Auckland"


def test_mtime_fallback_defaults_to_the_system_time_zone(reference, monkeypatch):
    _root, _manifest, files = reference
    png = files[Path("2023-07-14_beach/IMG_0003.png")]
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    time.tzset()
    try:
        meta = me.extract_metadata(png)
    finally:
        monkeypatch.undo()
        time.tzset()
    assert meta.capture_datetime == datetime(2023, 7, 15, 0, 0)
    assert meta.assumed_tz.startswith("system:")


def test_embedded_dates_do_not_depend_on_the_system_time_zone(reference, monkeypatch):
    _root, manifest, files = reference
    embedded = [t for t in manifest if t.capture_datetime is not None]
    results = {}
    for zone in ("UTC", "Pacific/Auckland"):
        monkeypatch.setenv("TZ", zone)
        time.tzset()
        results[zone] = [me.extract_metadata(files[t.rel_path]).capture_datetime for t in embedded]
    monkeypatch.undo()
    time.tzset()
    assert results["UTC"] == results["Pacific/Auckland"] == [t.capture_datetime for t in embedded]


def test_invalid_time_zone_is_rejected(reference):
    _root, _manifest, files = reference
    with pytest.raises(ValueError, match="Not/AZone"):
        me.extract_metadata(files[Path("2023-07-14_beach/IMG_0003.png")], assume_tz="Not/AZone")


def test_photo_with_only_the_generic_exif_date(tmp_path):
    path = tmp_path / "a.jpg"
    exif = Image.Exif()
    exif[0x0132] = "2022:01:02 03:04:05"
    Image.new("RGB", (8, 6)).save(path, exif=exif)
    meta = me.extract_metadata(media_at(path, "photo", tmp_path), assume_tz="UTC")
    assert (meta.capture_datetime, meta.date_source) == (datetime(2022, 1, 2, 3, 4, 5), "exif")


def test_invalid_exif_date_falls_back_to_mtime(tmp_path):
    path = tmp_path / "a.jpg"
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = "0000:00:00 00:00:00"
    Image.new("RGB", (8, 6)).save(path, exif=exif)
    meta = me.extract_metadata(media_at(path, "photo", tmp_path), assume_tz="UTC")
    assert meta.date_source == "mtime"


def make_tagged_mov(path: Path, *tags: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x48:d=1:r=5",
               "-pix_fmt", "yuv420p", "-movflags", "use_metadata_tags"]
    for tag in tags:
        command += ["-metadata", tag]
    subprocess.run(command + [str(path)], check=True, stdin=subprocess.DEVNULL, capture_output=True)


def test_container_date_is_kept_as_written_ignoring_the_offset(tmp_path):
    path = tmp_path / "a.mov"
    make_tagged_mov(path, "creation_time=2023-07-15T18:00:00Z")
    meta = me.extract_metadata(media_at(path, "video", tmp_path), assume_tz="Pacific/Auckland")
    assert (meta.capture_datetime, meta.date_source) == (datetime(2023, 7, 15, 18), "container")


def test_apple_local_creation_date_wins_over_utc_creation_time(tmp_path):
    path = tmp_path / "a.mov"
    make_tagged_mov(path, "creation_time=2023-07-15T18:00:00Z", "com.apple.quicktime.creationdate=2023-07-15T20:00:00+0200")
    meta = me.extract_metadata(media_at(path, "video", tmp_path))
    assert meta.capture_datetime == datetime(2023, 7, 15, 20)


def test_epoch_container_date_is_ignored(tmp_path):
    path = tmp_path / "a.mov"
    make_tagged_mov(path, "creation_time=1970-01-01T00:00:00Z")
    meta = me.extract_metadata(media_at(path, "video", tmp_path), assume_tz="UTC")
    assert meta.date_source == "mtime"


def test_an_epoch_date_of_the_stream_does_not_hide_the_date_of_the_container(tmp_path):
    # Matroska keeps a tag of the stream apart from the same tag of the container (MOV writes one value).
    path = tmp_path / "a.mkv"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x48:d=1:r=5",
         "-pix_fmt", "yuv420p", "-metadata", "com.apple.quicktime.creationdate=2025-01-03T10:00:00+0100",
         "-metadata:s:v:0", "com.apple.quicktime.creationdate=1970-01-01T00:00:00Z", str(path)],
        check=True, stdin=subprocess.DEVNULL, capture_output=True,
    )
    meta = me.extract_metadata(media_at(path, "video", tmp_path), assume_tz="UTC")
    assert (meta.capture_datetime, meta.date_source) == (datetime(2025, 1, 3, 10), "container")


def test_corrupt_files_raise_metadata_error(reference, tmp_path):
    root, _manifest, files = reference
    for rel in ("misc/broken.jpg", "misc/broken.mp4"):
        broken = media_at(root / rel, "photo" if rel.endswith("jpg") else "video", root)
        with pytest.raises(me.MetadataError):
            me.extract_metadata(broken, assume_tz="UTC")
    empty = tmp_path / "empty.jpg"
    empty.write_bytes(b"")
    with pytest.raises(me.MetadataError):
        me.extract_metadata(media_at(empty, "photo", tmp_path), assume_tz="UTC")


def test_audio_only_file_is_not_a_video(tmp_path):
    path = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", str(path)],
                   check=True, stdin=subprocess.DEVNULL, capture_output=True)
    with pytest.raises(me.MetadataError, match="video stream"):
        me.extract_metadata(media_at(path, "video", tmp_path), assume_tz="UTC")


def test_metadata_round_trips_through_a_dict(reference):
    _root, _manifest, files = reference
    meta = me.extract_metadata(files[Path("2023-07-15_town/VID_0001.mp4")], assume_tz="UTC")
    assert me.MediaMetadata.from_dict(meta.to_dict()) == meta


def test_load_metadata_skips_unreadable_files_and_logs_them(reference, caplog):
    root, manifest, files = reference
    with CacheManager(root.parent / "work-a") as cache, caplog.at_level(logging.WARNING):
        loaded = me.load_metadata(list(files.values()), cache, assume_tz="UTC")
    good = {t.rel_path for t in manifest if t.expected_kind}
    corrupt = {t.rel_path for t in manifest if t.expected_kind is None and t.rel_path.suffix in (".jpg", ".mp4")}
    assert {m.rel_path for m, _ in loaded} == good
    assert all(str(rel) in caplog.text for rel in corrupt)


def test_load_metadata_uses_the_cache_and_invalidates_on_changed_parameters(reference, monkeypatch, tmp_path):
    _root, _manifest, files = reference
    selection = [files[Path("2023-07-14_beach/IMG_0003.png")], files[Path("2023-07-15_town/VID_0003.mkv")]]
    calls = []
    real = me.extract_metadata
    monkeypatch.setattr(me, "extract_metadata",
                        lambda media, assume_tz=None, **kw: calls.append(media) or real(media, assume_tz, **kw))

    with CacheManager(tmp_path) as cache:
        first = me.load_metadata(selection, cache, assume_tz="UTC")
        assert len(calls) == 2
        again = me.load_metadata(selection, cache, assume_tz="UTC")
        assert len(calls) == 2 and again == first
        other_zone = me.load_metadata(selection, cache, assume_tz="Pacific/Auckland")
        assert len(calls) == 4
        assert other_zone[0][1].capture_datetime != first[0][1].capture_datetime


def test_constant_rate_clips_are_not_flagged_as_variable(reference):
    _root, _manifest, files = reference
    video = me.extract_metadata(files[Path("2023-07-15_town/VID_0001.mp4")], assume_tz="UTC")
    assert video.is_vfr is False


def test_variable_frame_rate_clip_is_flagged(tmp_path):
    from render_fakes import vfr_clip

    clip = vfr_clip(tmp_path / "phone.mp4")
    meta = me.extract_metadata(media_at(clip, "video", tmp_path), assume_tz="UTC")
    assert meta.is_vfr is True
    assert me.MediaMetadata.from_dict(meta.to_dict()) == meta


def test_a_signal_stops_the_scan_of_a_variable_frame_rate_clip(tmp_path):
    from render_fakes import vfr_clip

    clip = vfr_clip(tmp_path / "phone.mp4")
    controller = ShutdownController()
    controller.request(signal.SIGTERM)
    with pytest.raises(Interrupted):
        me.extract_metadata(media_at(clip, "video", tmp_path), assume_tz="UTC", runner=ToolRunner(controller))


def test_old_cache_entries_are_not_reused_after_the_vfr_field_was_added(tmp_path):
    media = MediaFile(Path("/media/a.mp4"), Path("a.mp4"), "video", 10, 1)
    with CacheManager(tmp_path) as cache:
        cache.put_metadata(media, "assume_tz=UTC", {"kind": "video"})  # parameters of the earlier version
        assert cache.get_metadata(media, me.metadata_params("UTC")) is None


def test_a_clip_with_an_audio_stream_is_marked_and_a_silent_one_is_not(tmp_path):
    from render_fakes import solid_clip, sound_clip

    sound_clip(tmp_path / "with.mp4", "0xff0000", 1.0)
    solid_clip(tmp_path / "without.mp4", "0x00ff00", 1.0)
    found = {media.rel_path.name: me.extract_metadata(media) for media in scan_media(tmp_path)}
    assert found["with.mp4"].has_audio is True and found["without.mp4"].has_audio is False


def test_a_stop_ends_an_ffprobe_that_hangs(tmp_path):
    clip = tmp_path / "stuck.mp4"
    os.mkfifo(clip)  # nobody writes to it: ffprobe blocks on it
    controller = ShutdownController()
    stop = threading.Timer(0.5, controller.request, (signal.SIGTERM,))
    stop.start()
    began = time.monotonic()
    try:
        with pytest.raises(Interrupted):
            me.extract_metadata(media_at(clip, "video", tmp_path), runner=ToolRunner(controller))
    finally:
        stop.cancel()
    assert time.monotonic() - began < 10


ANDROID_TAG = "com.android.version=13"


def make_dated_photo(path: Path, stamp: str, offset: str | None = None, tags=(0x9003, 0x9011)) -> None:
    date_tag, offset_tag = tags
    exif = Image.Exif()
    sub = exif.get_ifd(0x8769)
    (exif if date_tag == 0x0132 else sub)[date_tag] = stamp
    if offset:
        sub[offset_tag] = offset
    Image.new("RGB", (8, 6)).save(path, exif=exif)


def load_folder(root: Path, work: Path, assume_tz: str | None = None) -> dict:
    with CacheManager(work) as cache:
        loaded = me.load_metadata(scan_media(root), cache, assume_tz)
    return {media.rel_path.name: (info.capture_datetime, info.assumed_tz) for media, info in loaded}


@pytest.fixture()
def vacation(tmp_path):
    root = tmp_path / "media"
    root.mkdir()
    make_tagged_mov(root / "android.mov", "creation_time=2023-07-15T13:05:00Z", ANDROID_TAG)
    return root


def test_android_clip_takes_the_offset_of_the_photo_nearest_in_time(vacation, tmp_path):
    make_dated_photo(vacation / "near.jpg", "2023:07:15 15:00:00", "+02:00")
    make_dated_photo(vacation / "far.jpg", "2023:07:20 15:00:00", "+09:00")
    found = load_folder(vacation, tmp_path / "work", assume_tz="Pacific/Auckland")
    assert found["android.mov"] == (datetime(2023, 7, 15, 15, 5), "UTC+02:00")


@pytest.mark.parametrize("tags", [(0x9004, 0x9012), (0x0132, 0x9010)])
def test_the_photo_offset_is_the_one_of_the_date_tag_used(vacation, tmp_path, tags):
    make_dated_photo(vacation / "a.jpg", "2023:07:15 09:35:00", "-03:30", tags)
    found = load_folder(vacation, tmp_path / "work")
    assert found["android.mov"] == (datetime(2023, 7, 15, 9, 35), "UTC-03:30")


def test_android_clip_without_photo_offsets_uses_the_assumed_zone(vacation, tmp_path):
    make_dated_photo(vacation / "no_offset.jpg", "2023:07:15 15:00:00")
    make_dated_photo(vacation / "blank.jpg", "2023:07:15 15:00:00", "   :  ")
    make_tagged_mov(vacation / "night.mov", "creation_time=2023-07-15T22:30:00Z", ANDROID_TAG)
    found = load_folder(vacation, tmp_path / "work", assume_tz="Europe/Rome")
    assert found["android.mov"] == (datetime(2023, 7, 15, 15, 5), "Europe/Rome")
    assert found["night.mov"] == (datetime(2023, 7, 16, 0, 30), "Europe/Rome")


def test_android_clip_stays_as_written_without_any_zone(vacation, tmp_path):
    make_dated_photo(vacation / "no_offset.jpg", "2023:07:15 15:00:00")
    assert load_folder(vacation, tmp_path / "work")["android.mov"] == (datetime(2023, 7, 15, 13, 5), None)


@pytest.mark.parametrize(("tags", "expected"), [
    (("creation_time=2023-07-15T13:05:00Z",), datetime(2023, 7, 15, 13, 5)),
    (("creation_time=2023-07-15T13:05:00Z", ANDROID_TAG,
      "com.apple.quicktime.creationdate=2023-07-15T13:05:00+0000"), datetime(2023, 7, 15, 13, 5)),
])
def test_only_android_utc_dates_are_converted(tmp_path, tags, expected):
    root = tmp_path / "media"
    root.mkdir()
    make_tagged_mov(root / "clip.mov", *tags)
    make_dated_photo(root / "a.jpg", "2023:07:15 15:00:00", "+02:00")
    assert load_folder(root, tmp_path / "work", assume_tz="Europe/Rome")["clip.mov"] == (expected, None)


def test_the_zone_of_a_cached_clip_follows_the_photos_of_the_run(vacation, tmp_path):
    work = tmp_path / "work"
    assert load_folder(vacation, work)["android.mov"] == (datetime(2023, 7, 15, 13, 5), None)
    make_dated_photo(vacation / "a.jpg", "2023:07:15 15:00:00", "+02:00")
    assert load_folder(vacation, work)["android.mov"] == (datetime(2023, 7, 15, 15, 5), "UTC+02:00")
    (vacation / "a.jpg").unlink()
    assert load_folder(vacation, work)["android.mov"] == (datetime(2023, 7, 15, 13, 5), None)

"""Thumbnails, waveforms and per-clip previews, cached in `<workdir>/ui/` and regenerable (section 6 of `UI-SPEC.md`).

Everything here reads the originals and writes only inside the project's workdir. The previews are not
jobs: FFmpeg runs of the server itself, one at a time (a long one does not hold the short ones), that do
not take the workdir lock and do not write `status.json`. They use the same runner as the rest of the
program (`-nostdin`, process group).
"""

import contextlib
import json
import logging
import math
import os
import shutil
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from vacation_memories.analysis.media_probe import ProbeError, probe
from vacation_memories.analysis.media_scanner import heic_available
from vacation_memories.core.process import ToolError, ToolRunner
from vacation_memories.editor.errors import ApiError, not_found
from vacation_memories.editor.ids import opaque_id
from vacation_memories.planning.edit_plan import PHOTO, OutputSpec, PlanElement
from vacation_memories.rendering.render_config import RenderConfig

logger = logging.getLogger(__name__)

THUMB_LONG_SIDE = 320
THUMB_QUALITY = 80
WAVEFORM_BUCKETS = 800
WAVEFORM_RATE = 8000
SOUND_PEAKS_PER_SECOND = 10  # the sound of a video: a short clip of a long one still has a shape
SOUND_MAX_BUCKETS = 12000  # twenty minutes at that rate
CLIP_SHORT_SIDE = 360
CLIP_FPS = 24
CLIP_PHOTO_LONG_SIDE = 1280
LONG_CLIP_SECONDS = 30.0
FFMPEG_TIMEOUT_SECONDS = 180.0
UI_DIR = "ui"
_clip_lock = threading.Lock()  # one short preview at a time: the machine is shared with the jobs
_long_clip_lock = threading.Lock()  # and one long one, which would keep the short ones waiting for minutes


def _folder(workdir: Path, name: str) -> Path:
    folder = Path(workdir) / UI_DIR / name
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def _publish(temporary: Path, target: Path) -> Path:
    os.replace(temporary, target)
    return target


def _upright(source: Path, long_side: int) -> Image.Image:
    heic_available()  # registers the HEIC decoder when it is there
    try:
        with Image.open(source) as image:
            upright = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ApiError(422, "unreadable_media", f"cannot read the photo: {error}") from None
    upright.thumbnail((long_side, long_side))
    return upright


def thumbnail(workdir: Path, source: Path, kind: str, runner: ToolRunner, at: float | None = None) -> Path:
    """A JPEG of a photo, or of a frame of a video (at `at` seconds, by default near the start)."""
    if not source.is_file():
        raise not_found("media")
    key = opaque_id(os.fsdecode(source))
    seconds = 0.0 if at is None else max(0.0, round(at, 1))
    folder = _folder(workdir, "thumbs")
    target = folder / (f"{key}.jpg" if kind == PHOTO else f"{key}-{int(seconds * 10)}.jpg")
    if target.is_file() and target.stat().st_mtime >= source.stat().st_mtime:
        return target
    temporary = folder / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        if kind == PHOTO:
            _upright(source, THUMB_LONG_SIDE).save(temporary, format="JPEG", quality=THUMB_QUALITY)
        else:
            scale = f"scale={THUMB_LONG_SIDE}:{THUMB_LONG_SIDE}:force_original_aspect_ratio=decrease"
            try:
                runner.ffmpeg(["-ss", f"{seconds:.1f}", "-i", str(source), "-frames:v", "1", "-vf", scale,
                               "-q:v", "4", "-f", "mjpeg", str(temporary)], timeout=FFMPEG_TIMEOUT_SECONDS)
            except ToolError as error:
                raise ApiError(422, "unreadable_media", "cannot read a frame of the video") from error
            if not temporary.is_file() or temporary.stat().st_size == 0:  # a time past the end of the video
                raise ApiError(422, "unreadable_media", "there is no frame at that time")
        return _publish(temporary, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()


def waveform(workdir: Path, track: Path, runner: ToolRunner, buckets: int = WAVEFORM_BUCKETS, *,
             per_second: float | None = None) -> Path:
    """The peaks (0 to 1) of a music track or of the sound of a video, and its length, as JSON.

    A music track has `buckets` peaks. With `per_second` the file is a video: that many peaks a second, up to
    `SOUND_MAX_BUCKETS`, on the video's own time (a sound that starts late is drawn late).
    """
    video = per_second is not None
    if not track.is_file():
        raise not_found("media" if video else "track")
    folder = _folder(workdir, "waveforms")
    kind = "-sound" if video else ""
    target = folder / f"{opaque_id(os.fsdecode(track))}{kind}.json"
    info = track.stat()
    signature = [info.st_size, info.st_mtime_ns, *((per_second, SOUND_MAX_BUCKETS) if video else (buckets,))]
    try:
        if json.loads(target.read_text(encoding="utf-8")).get("signature") == signature:
            return target
    except (OSError, ValueError):
        pass
    if video:
        try:
            has_audio = probe(track, runner).audio is not None
        except ProbeError as error:
            raise ApiError(422, "unreadable_media", "cannot read the video") from error
        if not has_audio:
            raise ApiError(422, "no_sound", "the video has no sound")
    unreadable = ("unreadable_media", "cannot read the sound of the video") if video else (
        "unreadable_track", "cannot read the music track")
    resample = ["-af", f"aresample={WAVEFORM_RATE}:async=1:first_pts=0"] if video else []
    try:
        result = runner.ffmpeg(["-i", str(track), "-vn", *resample, "-ac", "1", "-ar", str(WAVEFORM_RATE),
                                "-f", "s16le", "-"], timeout=FFMPEG_TIMEOUT_SECONDS)
    except ToolError as error:
        raise ApiError(422, *unreadable) from error
    samples = np.frombuffer(result.stdout[: len(result.stdout) // 2 * 2], dtype="<i2")
    if samples.size == 0:
        raise ApiError(422, *(("no_sound", "the video has no sound") if video else (
            "unreadable_track", "the music track has no audio")))
    if video:
        buckets = min(SOUND_MAX_BUCKETS, max(1, math.ceil(samples.size / WAVEFORM_RATE * per_second)))
    peaks = [round(float(np.abs(chunk).max()) / 32768, 3) for chunk in np.array_split(samples, min(buckets, samples.size))]
    temporary = folder / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        temporary.write_text(json.dumps({"duration": round(samples.size / WAVEFORM_RATE, 3), "peaks": peaks,
                                        "signature": signature}), encoding="utf-8")
        return _publish(temporary, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()


def clear_clip_previews(projects_root: Path) -> None:
    """Delete the clip previews of every project: a cache, made again on demand. Only for the start of the server."""
    for folder in Path(projects_root).glob(f"*/{UI_DIR}/clips"):
        shutil.rmtree(folder, ignore_errors=True)


def clip_size(output: OutputSpec) -> tuple[int, int]:
    """The frame of a per-clip preview: the plan's proportions, short side `CLIP_SHORT_SIDE`, even sides."""
    scale = CLIP_SHORT_SIDE / min(output.width, output.height)
    return round(output.width * scale / 2) * 2, round(output.height * scale / 2) * 2


def _has_sound(source: Path, runner: ToolRunner) -> bool:
    try:
        return probe(source, runner).audio is not None
    except ProbeError:
        return False  # FFmpeg says what is wrong with the file when it makes the preview


def _sound_filter(element: PlanElement) -> str:
    """The clip's stretch of sound with its volume and fades, on the preview's time (0 is the clip's start)."""
    sound = element.audio
    start, end = sound.start - element.start, sound.end - element.start
    fade_in, fade_out = (max(fade, RenderConfig.clip_audio_edge_seconds) for fade in (sound.fade_in, sound.fade_out))
    gain = (f"if(between(t,{start:.3f},{end:.3f}),{sound.volume:g}"
            f"*min(1,min((t-{start:.3f})/{fade_in:.3f},({end:.3f}-t)/{fade_out:.3f})),0)")
    # `first_pts=0` keeps a sound that starts late in sync; small frames make the fades smooth.
    return f"aresample=48000:async=1:first_pts=0,asetnsamples=n=480,volume='{gain}':eval=frame"


def clip_preview(workdir: Path, input_dir: Path, element: PlanElement, output: OutputSpec,
                 runner: ToolRunner) -> Path:
    """A low-resolution video of one element (a photo for its duration, a moment of a video), cached.

    A moment whose `audio` is set plays it with its volume and fades, without music; otherwise it is silent.
    """
    source = Path(input_dir) / element.source
    if not source.is_file():
        raise not_found("media")
    width, height = clip_size(output)
    info = source.stat()
    sound = None if element.audio is None else element.audio.to_dict()
    signature = opaque_id(f"{element.source}|{element.start}|{element.end}|{element.duration}|{width}x{height}|"
                          f"{info.st_size}|{info.st_mtime_ns}|{json.dumps(sound)}")[:10]
    prefix = opaque_id(element.id)
    folder = _folder(workdir, "clips")
    target = folder / f"{prefix}-{signature}.mp4"
    if target.is_file():
        return target
    frame = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={CLIP_FPS},format=yuv420p")
    encode = ["-vf", frame, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-movflags", "+faststart"]
    temporary = folder / f".{prefix}-{signature}.{os.getpid()}.partial.mp4"
    prepared = folder / f".{prefix}-{signature}.{os.getpid()}.jpg"
    with _long_clip_lock if element.duration > LONG_CLIP_SECONDS else _clip_lock:
        if target.is_file():  # made by the request that held the lock
            return target
        try:
            if element.kind == PHOTO:
                _upright(source, CLIP_PHOTO_LONG_SIDE).save(prepared, format="JPEG", quality=85)
                arguments = ["-loop", "1", "-framerate", str(CLIP_FPS), "-t", f"{element.duration:.3f}",
                             "-i", str(prepared), "-an", *encode]
            else:
                audio = ["-an"]
                if element.audio is not None and _has_sound(source, runner):
                    audio = ["-af", _sound_filter(element), "-c:a", "aac", "-b:a", "96k", "-ac", "2"]
                arguments = ["-ss", f"{element.start:.3f}", "-t", f"{element.end - element.start:.3f}",
                             "-i", str(source), *audio, *encode]
            try:
                runner.ffmpeg([*arguments, "-f", "mp4", str(temporary)], timeout=FFMPEG_TIMEOUT_SECONDS)
            except ToolError as error:
                logger.warning("cannot make the preview of a clip: %s", error)
                raise ApiError(422, "unreadable_media", "cannot make the preview of this clip") from None
            _publish(temporary, target)
        finally:
            for leftover in (temporary, prepared):
                with contextlib.suppress(FileNotFoundError):
                    leftover.unlink()
    for old in folder.glob(f"{prefix}-*.mp4"):  # the element was trimmed: its earlier previews are stale
        if old != target:
            with contextlib.suppress(FileNotFoundError):
                old.unlink()
    return target

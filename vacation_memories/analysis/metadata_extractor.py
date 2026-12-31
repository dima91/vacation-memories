"""Dimensions, duration, FPS, orientation and capture date of photos and clips.

Capture date rules (documented fallback chain):
1. EXIF `DateTimeOriginal`, `DateTimeDigitized`, then `DateTime` (photos).
2. Container tags `com.apple.quicktime.creationdate`, then `creation_time` (clips).
3. The file's `mtime`, converted with the assumed time zone (`assume_tz`, default: the system's).

Embedded dates are naive local times, kept as written, so grouping by day never depends on the
time zone of the machine that runs the job. Two cases use a time zone: the `mtime` fallback, and the
clips of Android devices, whose `creation_time` is real UTC and is converted to local time.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image

from vacation_memories.analysis.analysis_log import METADATA_UNREADABLE, AnalysisLog
from vacation_memories.analysis.cache_manager import CacheManager
from vacation_memories.analysis.media_probe import (
    ProbeError,
    is_variable_frame_rate,
    parse_video_stream,
    stream_rotation,
)
from vacation_memories.analysis.media_scanner import MediaFile, heic_available
from vacation_memories.core.process import ToolError, ToolRunner

logger = logging.getLogger(__name__)

FFPROBE_TIMEOUT_SECONDS = 60
EXIF_IFD = 0x8769
EXIF_ORIENTATION = 0x0112
# (IFD of the date, date tag, tag of its UTC offset in the Exif IFD): original, digitized, generic
EXIF_DATE_TAGS = ((EXIF_IFD, 0x9003, 0x9011), (EXIF_IFD, 0x9004, 0x9012), (None, 0x0132, 0x9010))
ANDROID_TAG = "com.android.version"  # written by Android, whose `creation_time` is real UTC
CONTAINER_DATE_TAGS = ("com.apple.quicktime.creationdate", "creation_time")
EARLIEST_PLAUSIBLE_YEAR = 1971  # containers without a clock write 1970-01-01


class MetadataError(Exception):
    """The file is corrupt, unreadable or not a usable photo or clip."""


@dataclass(frozen=True)
class MediaMetadata:
    """`width` and `height` are the displayed size, after orientation or rotation.

    `exif_orientation` (photos, 1-8) and `rotation` (clips, degrees from the display matrix, as
    reported by ffprobe) are kept for the renderer. `is_vfr` flags clips with a variable frame
    rate (typical of phones), which the renderer converts to a constant one. `assumed_tz` is the
    time zone or offset used for the date: set for `mtime` and for a converted UTC date.
    """

    kind: str
    width: int
    height: int
    capture_datetime: datetime
    date_source: str  # "exif", "container" or "mtime"
    duration: float | None = None
    fps: float | None = None
    exif_orientation: int = 1
    rotation: int = 0
    is_vfr: bool = False
    assumed_tz: str | None = None
    has_audio: bool = False  # a clip with an audio stream
    utc_offset_minutes: int | None = None  # photos: the EXIF offset of the capture date
    date_is_utc: bool = False  # clips: the date is in UTC, converted by `load_metadata`

    def to_dict(self) -> dict:
        data = asdict(self)
        data["capture_datetime"] = self.capture_datetime.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "MediaMetadata":
        return cls(**{**data, "capture_datetime": datetime.fromisoformat(data["capture_datetime"])})


def metadata_params(assume_tz: str | None) -> str:
    """Cache parameters that change the extraction result (`fields` changes with the stored fields)."""
    return f"assume_tz={assume_tz or ''};fields=4"


def extract_metadata(
    media: MediaFile, assume_tz: str | None = None, *, runner: ToolRunner | None = None
) -> MediaMetadata:
    """Read the metadata of one file; raise `MetadataError` if it is unusable.

    `runner` runs FFprobe on a clip: with the run's controller a signal stops it.
    """
    zone = _resolve_zone(assume_tz)
    if media.kind == "photo":
        return _extract_photo(media, assume_tz, zone)
    return _extract_video(media, assume_tz, zone, runner or ToolRunner())


def load_metadata(
    files: list[MediaFile],
    cache: CacheManager,
    assume_tz: str | None = None,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], None] | None = None,
    runner: ToolRunner | None = None,
    log: AnalysisLog | None = None,
) -> list[tuple[MediaFile, MediaMetadata]]:
    """Metadata of every readable file, using the cache. Unusable files are logged and skipped.

    `check` is called before every file and may raise to stop; `progress` after every file. `log` keeps what was skipped
    and what came from the cache.
    """
    zone = _resolve_zone(assume_tz)
    params = metadata_params(assume_tz)
    loaded = []
    for media in files:
        if check:
            check()
        if progress:
            progress()
        cached = cache.get_metadata(media, params)
        if cached is not None:
            loaded.append((media, MediaMetadata.from_dict(cached)))
            if log:
                log.metadata_cached.add(media.rel_path.as_posix())
            continue
        try:
            metadata = extract_metadata(media, assume_tz, runner=runner)
        except MetadataError as error:
            logger.warning("skipping %s: %s", media.rel_path, error)
            if log:
                log.issue(media, METADATA_UNREADABLE, error)
            continue
        cache.put_metadata(media, params, metadata.to_dict())
        loaded.append((media, metadata))
    return _localize_utc_dates(loaded, zone, assume_tz)


def _localize_utc_dates(
    loaded: list[tuple[MediaFile, MediaMetadata]], zone: ZoneInfo | None, assume_tz: str | None
) -> list[tuple[MediaFile, MediaMetadata]]:
    """UTC dates in local time: with the offset of the photo nearest in time, else `assume_tz`, else unchanged.

    Applied after the cache, because the result depends on the other files of the run.
    """
    photos = [(info.capture_datetime - timedelta(minutes=info.utc_offset_minutes), info.utc_offset_minutes)
              for _, info in loaded if info.utc_offset_minutes is not None]  # (UTC time, offset)
    localized = []
    for media, info in loaded:
        target, label = zone, assume_tz
        if info.date_is_utc and photos:
            minutes = min(photos, key=lambda photo: abs(photo[0] - info.capture_datetime))[1]
            target = timezone(timedelta(minutes=minutes))
            label = str(target)
        if info.date_is_utc and target:
            local = info.capture_datetime.replace(tzinfo=timezone.utc).astimezone(target).replace(tzinfo=None)
            info = replace(info, capture_datetime=local, assumed_tz=label)
        localized.append((media, info))
    return localized


def _resolve_zone(assume_tz: str | None) -> ZoneInfo | None:
    if not assume_tz:
        return None
    try:
        return ZoneInfo(assume_tz)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f"unknown time zone: {assume_tz}") from error


def _mtime_fallback(media: MediaFile, zone: ZoneInfo | None, assume_tz: str | None) -> tuple[datetime, str]:
    moment = datetime.fromtimestamp(media.mtime_ns / 1e9, zone) if zone else datetime.fromtimestamp(media.mtime_ns / 1e9).astimezone()
    label = assume_tz if zone else f"system:{moment.tzname()}"
    return moment.replace(tzinfo=None), label


def _plausible(moment: datetime) -> bool:
    return moment.year >= EARLIEST_PLAUSIBLE_YEAR


def _extract_photo(media: MediaFile, assume_tz: str | None, zone: ZoneInfo | None) -> MediaMetadata:
    heic_available()  # registers the HEIC decoder when present
    try:
        with Image.open(media.path) as image:
            width, height = image.size
            exif = image.getexif()
            orientation = _exif_orientation(exif)
            captured, offset = _exif_date(exif)
    except Exception as error:  # Pillow raises many types on corrupt data
        raise MetadataError(f"unreadable photo: {error}") from error

    if orientation >= 5:
        width, height = height, width
    source, tz_label = "exif", None
    if captured is None:
        captured, tz_label = _mtime_fallback(media, zone, assume_tz)
        source = "mtime"
    return MediaMetadata("photo", width, height, captured, source, exif_orientation=orientation, assumed_tz=tz_label,
                         utc_offset_minutes=offset)


def _exif_orientation(exif) -> int:
    try:
        value = int(exif.get(EXIF_ORIENTATION, 1))
    except (TypeError, ValueError):
        return 1
    return value if 1 <= value <= 8 else 1


def _exif_date(exif) -> tuple[datetime | None, int | None]:
    """The first plausible date and its UTC offset in minutes, if written."""
    for ifd, tag, offset_tag in EXIF_DATE_TAGS:
        try:
            moment = datetime.strptime(_exif_text(exif, ifd, tag), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
        if _plausible(moment):
            return moment, _utc_offset(_exif_text(exif, EXIF_IFD, offset_tag))
    return None, None


def _exif_text(exif, ifd: int | None, tag: int) -> str:
    try:
        raw = (exif.get_ifd(ifd) if ifd else exif).get(tag)
    except Exception:
        return ""
    if isinstance(raw, bytes):
        raw = raw.decode("ascii", errors="ignore")
    return raw.strip("\x00 ") if isinstance(raw, str) else ""


def _utc_offset(text: str) -> int | None:
    try:
        return int(datetime.strptime(text, "%z").utcoffset().total_seconds() // 60)
    except ValueError:
        return None


def _run_ffprobe(media: MediaFile, runner: ToolRunner) -> dict:
    command = ["-print_format", "json", "-show_format", "-show_streams", str(media.path)]
    try:
        result = runner.ffprobe(command, timeout=FFPROBE_TIMEOUT_SECONDS)
    except ToolError as error:
        detail = error.stderr.strip().splitlines()
        raise MetadataError(f"ffprobe failed: {detail[-1] if detail else error.returncode}") from error
    try:
        return json.loads(result.stdout.decode("utf-8", errors="replace"))
    except ValueError as error:
        raise MetadataError("ffprobe returned invalid output") from error


def _extract_video(media: MediaFile, assume_tz: str | None, zone: ZoneInfo | None, runner: ToolRunner) -> MediaMetadata:
    info = _run_ffprobe(media, runner)
    video = next(
        (s for s in info.get("streams", [])
         if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if video is None or not video.get("width") or not video.get("height"):
        raise MetadataError("no video stream")

    duration = _first_float(info.get("format", {}).get("duration"), video.get("duration"))
    if duration is None:
        raise MetadataError("unknown duration")

    rotation, _ = stream_rotation(video)
    width, height = video["width"], video["height"]
    if rotation in (90, 270):
        width, height = height, width

    captured, is_utc = _container_date(info, video)
    source, tz_label = "container", None
    if captured is None:
        captured, tz_label = _mtime_fallback(media, zone, assume_tz)
        source = "mtime"
    return MediaMetadata("video", width, height, captured, source, duration=duration,
                         fps=_fps(video), rotation=rotation, is_vfr=_is_vfr(media, video, runner), assumed_tz=tz_label,
                         has_audio=any(s.get("codec_type") == "audio" for s in info.get("streams", [])),
                         date_is_utc=is_utc)


def _first_float(*values) -> float | None:
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number >= 0:
            return number
    return None


def _fps(video: dict) -> float | None:
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            rate = Fraction(video.get(key, "0/0"))
        except (ValueError, ZeroDivisionError):
            continue
        if rate > 0:
            return float(rate)
    return None


def _is_vfr(media: MediaFile, video: dict, runner: ToolRunner) -> bool:
    try:
        return is_variable_frame_rate(media.path, parse_video_stream(video), runner)
    except ProbeError as error:
        logger.warning("%s: cannot tell whether the frame rate is variable: %s", media.rel_path, error)
        return False


def _container_date(info: dict, video: dict) -> tuple[datetime | None, bool]:
    """The first plausible date (each tag of the video stream, then of the container) and whether it is UTC.

    The two are kept apart, so an implausible date in one does not hide a good one in the other.
    """
    sources = [{k.lower(): v for k, v in source.get("tags", {}).items()} for source in (video, info.get("format", {}))]
    android = any(ANDROID_TAG in tags for tags in sources)
    for name in CONTAINER_DATE_TAGS:
        for tags in sources:
            raw = tags.get(name)
            if not raw:
                continue
            try:
                written = datetime.fromisoformat(raw)
            except ValueError:
                continue
            if _plausible(written):
                is_utc = android and name == "creation_time" and written.utcoffset() == timedelta(0)
                return written.replace(tzinfo=None), is_utc
    return None, False

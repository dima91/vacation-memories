"""Rendering from an edit plan: normalized segments, assembly, music, verification, report.

`render_plan` is the whole of section 8 for one plan, with no analysis involved, so it also serves
`--render-only` and hand-edited plans. The steps:

1. every element becomes a normalized segment (`segments.py`), in parallel on `jobs` threads;
2. the transitions are laid out on the timeline by the function shared with the planner, with the
   limits applied to transitions written by hand, and the skipped clips taken out; the fades and
   dips of the clips (`effects.py`) are brought inside their limits too;
3. the segments are assembled in blocks (`assembly.py`), with the fades, and the music is added
   (`music.py`: the plan's tracks and parts, or the `--music` file), with the sound of the clips
   that have `audio` in the plan (`clip_audio.py`). A preview does not encode the video again: the
   segments with fades get them in a cached piece of their own and the pieces are joined as they are
   (the assembly in blocks is its fallback);
4. the file is written as `<name>.partial.mp4`, checked with FFprobe and only then renamed.

Nothing is written outside the workdir except the output file. A failed check leaves the
`.partial.mp4` in place and the result says so (exit code 3); a signal stops every FFmpeg process
and raises `Interrupted` (exit code 128 + signal), with the finished segments kept for the next run.
"""

import contextlib
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from vacation_memories.core import exit_codes
from vacation_memories.core.atomic import atomic_write_json
from vacation_memories.core.doctor import ffmpeg_problem
from vacation_memories.core.process import Interrupted, ShutdownController, ToolError, ToolRunner, parallel_map
from vacation_memories.core.runtime_profile import DetectionEnv, FFmpegInfo, detect_ffmpeg
from vacation_memories.core.workdir import StatusWriter
from vacation_memories.planning.edit_plan import EditPlan, OutputSpec, PlanError
from vacation_memories.planning.transitions import layout_timeline, split_blocks
from vacation_memories.planning.video_format import even
from vacation_memories.rendering.assembly import Assembler, MusicFades
from vacation_memories.rendering.clip_audio import ClipTrack, build_clip_track, plan_pieces
from vacation_memories.rendering.effects import music_fades, resolve_effects
from vacation_memories.rendering.encoders import choose_assembly_encoder
from vacation_memories.rendering.music import (
    LoopedTrack,
    MusicError,
    PartsMusic,
    TrackSource,
    load_music,
    plan_track,
)
from vacation_memories.rendering.render_checks import Check, check_final, failed
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import BlockItem
from vacation_memories.rendering.segments import REGENERATED, REUSED, SKIPPED, SegmentBuilder, SegmentResult

logger = logging.getLogger(__name__)

REPORT_NAME = "render_report.json"
PREVIEW_REPORT_NAME = "render_report_preview.json"  # a preview does not overwrite the report of the final render
PARTIAL_SUFFIX = ".partial"
PREVIEW_SUFFIX = "_preview"
LOG_INTERVAL_SECONDS = 10.0
STATUS_INTERVAL_SECONDS = 2.0
MIN_UPSCALED_SHARE = 0.3  # warn when more than this share of the clips is scaled up


class RenderError(Exception):
    """Rendering cannot proceed. `exit_code` is the process exit code to use."""

    def __init__(self, message: str, exit_code: int = exit_codes.ERROR):
        super().__init__(message)
        self.exit_code = exit_code


@dataclass
class RenderOptions:
    """How to render: parallelism, encoder choice, preview and music (the plan says what)."""

    jobs: int = 1
    threads_per_job: int | None = None
    block_size: int = 20
    hwaccel: str = "none"
    preview: bool = False
    music: Path | None = None  # the `--music` file, for a plan without a `music` block
    music_dir: Path | None = None  # the root of the tracks of the plan's `music` block
    config: RenderConfig = field(default_factory=RenderConfig)

    @classmethod
    def from_profile(cls, profile, settings, *, preview: bool = False, music: Path | None = None) -> "RenderOptions":
        return cls(
            jobs=profile.jobs,
            threads_per_job=profile.threads_per_job,
            block_size=profile.block_size,
            hwaccel=profile.hwaccel,
            preview=preview,
            music=music,
            music_dir=settings.music_dir,
            config=RenderConfig.from_settings(settings),
        )


@dataclass
class RenderResult:
    ok: bool
    output: Path  # the final file, or the `.partial.mp4` when a check failed
    report: dict

    @property
    def exit_code(self) -> int:
        return exit_codes.OK if self.ok else exit_codes.VERIFICATION_FAILED


class Progress:
    """Phase, items done and estimated remaining time, into `status.json` and the log."""

    def __init__(self, status: StatusWriter | None):
        self.status = status
        self._lock = threading.Lock()
        self._name = ""
        self._total = 0
        self._done = 0
        self._started = 0.0
        self._last_log = 0.0
        self._last_status = 0.0

    def phase(self, name: str, total: int) -> None:
        with self._lock:
            self._name, self._total, self._done = name, total, 0
            self._started = self._last_log = time.monotonic()
        logger.info("%s (%d)", name, total)
        self._publish(force=True)

    def advance(self, count: int = 1) -> None:
        with self._lock:
            self._done += count
            now = time.monotonic()
            due = now - self._last_log >= LOG_INTERVAL_SECONDS
            if due:
                self._last_log = now
        if due:
            logger.info("%s: %d/%d", self._name, self._done, self._total)
        self._publish(force=self._done >= self._total)

    def advance_to(self, done: int) -> None:
        """Set the items done, for a phase that counts and logs its own progress (only `status.json` follows)."""
        with self._lock:
            self._done = done
        self._publish(force=self._done >= self._total)

    def _publish(self, force: bool = False) -> None:
        """Write `status.json`, at most every few seconds (it is an atomic write with an fsync)."""
        if self.status is None:
            return
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_status < STATUS_INTERVAL_SECONDS:
                return
            self._last_status = now
            elapsed = now - self._started
            remaining = elapsed / self._done * (self._total - self._done) if self._done else None
            self.status.update(phase=self._name, done=self._done, total=self._total, eta_seconds=remaining)


def preview_output(spec: OutputSpec, config: RenderConfig) -> OutputSpec:
    """Preview: short side 540 px, 24 fps, whatever the plan says."""
    scale = config.preview_short_side / min(spec.width, spec.height)
    return OutputSpec(even(spec.width * scale), even(spec.height * scale), config.preview_fps)


def render_plan(
    plan: EditPlan,
    *,
    input_dir: Path,
    workdir: Path,
    output: Path,
    options: RenderOptions | None = None,
    ffmpeg: FFmpegInfo | None = None,
    controller: ShutdownController | None = None,
    status: StatusWriter | None = None,
    finish_status: bool = True,
    report_path: Path | None = None,
) -> RenderResult:
    """Render `plan` into `output` (a relative path is resolved inside the workdir).

    The report goes to `report_path`, by default `<workdir>/render_report.json` (`render_report_preview.json`
    for a preview).
    """
    options = options or RenderOptions()
    controller = controller or ShutdownController()
    workdir, input_dir = Path(workdir).absolute(), Path(input_dir).absolute()
    if report_path is None:
        report_path = workdir / (PREVIEW_REPORT_NAME if options.preview else REPORT_NAME)
    try:
        result = _render(plan, input_dir, workdir, Path(output), options, ffmpeg, controller, status, report_path)
    except Interrupted:
        if status and finish_status:
            status.finish("interrupted")
        raise
    except BaseException:
        if status and finish_status:
            status.finish("failed")
        raise
    if status and finish_status:
        status.finish("done" if result.ok else "failed")
    return result


def _render(plan, input_dir, workdir, output, options, ffmpeg, controller, status, report_path) -> RenderResult:
    config = options.config
    warnings: list[str] = []

    def warn(message: str) -> None:
        logger.warning(message)
        warnings.append(message)

    if not plan.elements:
        raise PlanError("the plan has no elements to render")
    final_path = resolve_output(output, workdir, input_dir, options.preview)
    spec = preview_output(plan.output, config) if options.preview else plan.output
    size, fps = (spec.width, spec.height), spec.frame_rate
    ffmpeg = ffmpeg or detect_ffmpeg(DetectionEnv(), logger.warning)
    if problem := ffmpeg_problem(ffmpeg):
        raise RenderError(problem, exit_codes.REQUIREMENTS)

    runner = ToolRunner(controller)
    music_source = _load_music(plan, options, runner, warn)
    segments_dir, tmp_root = workdir / "segments", workdir / "tmp"
    for folder in (segments_dir, tmp_root):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _remove_leftovers(segments_dir, tmp_root)
    work = Path(tempfile.mkdtemp(prefix="render-", dir=tmp_root))
    partial = final_path.with_name(final_path.stem + PARTIAL_SUFFIX + final_path.suffix)
    progress = Progress(status)
    started = time.monotonic()
    try:
        threads = options.threads_per_job
        builder = SegmentBuilder(
            runner=runner, config=config, input_dir=input_dir, segments_dir=segments_dir, tmp_dir=work,
            size=size, fps=fps, ffmpeg_version=ffmpeg.ffmpeg_version, ffmpeg_filters=ffmpeg.filters,
            threads=threads, preview=options.preview,
        )

        progress.phase("normalizing segments", len(plan.elements))

        def make(item: tuple[int, object]) -> SegmentResult:
            result = builder.build(*item)
            progress.advance()
            return result

        results = parallel_map(make, list(enumerate(plan.elements)), max(1, options.jobs), controller)
        usable = [(element, result) for element, result in zip(plan.elements, results) if result.usable]
        skipped = [result for result in results if not result.usable]
        for result in skipped:
            warnings.append(f"skipped {result.source}: {result.reason}")
        if not usable:
            raise RenderError("no segment could be produced: nothing to render")
        for result in results:
            warnings.extend(result.warnings)

        # Timeline of the surviving clips: the shared layout function.
        elements = [element for element, _ in usable]
        layout = layout_timeline([result.frames for _, result in usable], fps)
        blocks = split_blocks(len(elements), options.block_size)
        effects = resolve_effects(elements, layout, config.rules)
        for note in effects.adjusted:
            warn(str(note))

        fade_in, fade_out = music_fades(
            effects, layout, default_in=config.fade_in_seconds, default_out=config.fade_out_seconds
        )
        audio_fades = MusicFades(fade_in, fade_out)
        music = music_source
        if isinstance(music_source, TrackSource):
            music = plan_track(music_source, layout.duration, config)
        _warn_upscaled(usable, size, warn)
        sound, sound_report = _sound_of_clips(
            plan, [index for index, result in enumerate(results) if result.usable], layout, effects.fades,
            input_dir=input_dir, work=work, config=config, runner=runner, progress=progress, warn=warn,
        )

        assembler = Assembler(
            runner=runner, config=config, fps=fps, ffmpeg_version=ffmpeg.ffmpeg_version,
            threads=(threads or 0) * max(1, options.jobs) or None, preview=options.preview,
        )
        paths = [result.path for _, result in usable]
        items = [BlockItem(p.frames, fade) for p, fade in zip(layout.placements, effects.fades)]

        partial.unlink(missing_ok=True)

        def verify() -> list[Check]:
            return check_final(partial, runner, config, size=size, fps=fps, planned_duration=layout.duration)

        try:
            checks = None
            if options.preview:
                checks = _join_preview(
                    builder, assembler, paths, items, partial, music, audio_fades, sound, verify,
                    work=work, options=options, controller=controller, progress=progress, warn=warn,
                )
            if checks is not None:
                blocks, encoder_name, fallback = [], "copy", None
            else:
                encoder, fallback = choose_assembly_encoder(
                    options.hwaccel, ffmpeg.hw_encoders, runner, config, preview=options.preview
                )
                encoder_name = encoder.name
                if fallback:
                    warn(f"using {encoder_name}: {fallback}")
                if len(blocks) == 1:
                    progress.phase("encoding the video", 1)
                    assembler.render_final(paths, items, partial, encoder, music, audio_fades, sound)
                    progress.advance()
                else:
                    block_files = _render_blocks(
                        assembler, blocks, paths, items, work, options, controller, progress
                    )
                    progress.phase("encoding the video", 1)
                    whole = [BlockItem(sum(item.frames for item in items[b.start : b.stop])) for b in blocks]
                    assembler.render_final(block_files, whole, partial, encoder, music, audio_fades, sound)
                    progress.advance()

                progress.phase("verifying the file", 1)
                checks = verify()
                progress.advance()
        except BaseException:
            partial.unlink(missing_ok=True)  # truncated by the failure or the signal
            raise

        ok = not failed(checks)
        if ok:
            os.replace(partial, final_path)
        else:
            for check in failed(checks):
                warn(f"check failed: {check.name}: {check.detail}")
        report = _report(
            plan, options, final_path if ok else partial, ok, spec, layout, results, usable, blocks,
            checks, music, audio_fades, effects, encoder_name, fallback, warnings, time.monotonic() - started, sound_report,
        )
        report["segments"]["files"] = sorted(builder.used)
        atomic_write_json(report_path, report)
        if ok and not options.preview:
            _prune_segments(segments_dir, builder.used, workdir / PREVIEW_REPORT_NAME)
        _log_outcome(report)
        return RenderResult(ok, final_path if ok else partial, report)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _remove_leftovers(segments_dir: Path, tmp_root: Path) -> None:
    """Delete what killed renders had no chance to clean up. Safe because the caller holds the work folder lock."""
    for pattern in ("render-*", "estimate-*"):
        for folder in tmp_root.glob(pattern):
            shutil.rmtree(folder, ignore_errors=True)
    for partial in segments_dir.glob(".*.tmp*"):
        with contextlib.suppress(OSError):
            partial.unlink()


def _prune_segments(segments_dir: Path, used: set[str], preview_report: Path) -> None:
    """After an export: delete what neither it nor the last preview uses, notes included. All of it can be made again."""
    keep = set(used)
    try:
        keep.update(json.loads(preview_report.read_text(encoding="utf-8"))["segments"]["files"])
    except (OSError, ValueError, KeyError, TypeError):
        pass  # no preview, or a report older than this list: its segments are made again
    for path in segments_dir.iterdir():
        if path.suffix in (".mp4", ".json") and path.stem not in keep:
            with contextlib.suppress(OSError):
                path.unlink()


def _join_preview(
    builder: SegmentBuilder, assembler: Assembler, paths: list[Path], items: list[BlockItem], target: Path, music,
    fades: MusicFades, sound: ClipTrack | None, verify: Callable[[], list[Check]], *, work: Path,
    options: RenderOptions, controller: ShutdownController, progress: Progress, warn,
) -> list[Check] | None:
    """Join the cached pieces without encoding them again: the checks of the file, or None when it did not work."""
    faded = [index for index, item in enumerate(items) if item.fades]
    progress.phase("encoding the video", len(faded) + 1)

    def make(index: int) -> Path | None:
        piece = builder.faded(index, paths[index], items[index].frames, items[index].fades, assembler)
        progress.advance()
        return piece

    pieces = list(paths)
    try:
        for index, piece in zip(faded, parallel_map(make, faded, max(1, options.jobs), controller)):
            pieces[index] = piece
        if None in pieces:
            problem = "a piece with its fades is not conforming"
        else:
            assembler.join(pieces, sum(item.frames for item in items), target, music, fades, sound, folder=work)
            progress.advance()
            progress.phase("verifying the file", 1)
            checks = verify()
            progress.advance()
            problem = "; ".join(f"{check.name}: {check.detail}" for check in failed(checks))
            if not problem:
                return checks
    except ToolError as error:
        problem = str(error)
    warn(f"the preview could not be joined as it is ({problem}): encoding it whole")
    return None


def _sound_of_clips(
    plan, shown, layout, fades, *, input_dir, work, config, runner, progress, warn
) -> tuple[ClipTrack | None, dict | None]:
    """The track of the clips to mix (None when nothing is heard) and its part of the report.

    `shown` are the plan's indices of the clips in `layout`.
    """
    sounds = [element for element in plan.elements if element.audio is not None]
    if not sounds:
        return None, None
    for element in sounds:
        if element.audio.start < element.start - 1e-3 or element.audio.end > element.end + 1e-3:
            warn(f"{element.source}: the sound goes beyond its clip: cut there")
    rate = config.audio_sample_rate
    pieces = plan_pieces(
        [plan.elements[index] for index in shown], layout, fades, rate=rate, edge=config.clip_audio_edge_seconds,
    )
    track = None
    if pieces:
        progress.phase("preparing the sound of the clips", 1)
        track = build_clip_track(
            pieces, input_dir=input_dir, folder=work, total=round(layout.duration * rate), rate=rate,
            config=config, runner=runner, warn=warn,
        )
        progress.advance()
    heard = [] if track is None else track.heard
    report = {
        "clips": len(sounds),
        "heard_seconds": round(_covered(heard) / rate, 3),
        "failed": [] if track is None else track.failed,
    }
    return (track if heard else None), report


def _covered(pieces) -> int:
    """Samples under at least one piece (the sound of two neighbour clips can overlap)."""
    total, reached = 0, 0
    for start, end in sorted((piece.start, piece.start + len(piece.gain)) for piece in pieces):
        total += max(0, end - max(start, reached))
        reached = max(reached, end)
    return total


def _render_blocks(assembler, blocks, paths, items, work, options, controller, progress) -> list[Path]:
    progress.phase("assembling blocks", len(blocks))
    block_files = [work / f"block-{number:04d}.mp4" for number in range(len(blocks))]

    def make(number: int) -> Path:
        span = blocks[number]
        assembler.render_block(list(paths[span.start : span.stop]), list(items[span.start : span.stop]),
                               block_files[number], options.preview)
        progress.advance()
        return block_files[number]

    parallel_map(make, list(range(len(blocks))), max(1, options.jobs), controller)
    return block_files


def _load_music(plan: EditPlan, options: RenderOptions, runner: ToolRunner, warn) -> TrackSource | PartsMusic | None:
    """The music files, read first so that an unusable one stops the render before any work."""
    try:
        return load_music(plan.music, options.music, options.music_dir, runner, warn)
    except MusicError as error:
        raise RenderError(str(error), exit_codes.USAGE) from error


def _music_report(music: LoopedTrack | PartsMusic | None, fades: MusicFades) -> dict | None:
    if music is None:
        return None
    seconds = {"fade_in": round(fades.fade_in, 3), "fade_out": round(fades.fade_out, 3)}
    if isinstance(music, PartsMusic):  # relative names only: the report says nothing of the host's folders
        return {"mode": "plan", "tracks": list(music.files), "parts": len(music.parts), "offset": music.offset,
                "fade_out": seconds["fade_out"]}
    return {"path": str(music.path), "track_duration": round(music.track_duration, 3), "mode": music.mode,
            "repeats": music.repeats, **seconds}


def _warn_upscaled(usable, size: tuple[int, int], warn) -> None:
    """More than 30% of the clips smaller than the output: they are scaled up, which shows."""
    upscaled = 0
    for _, result in usable:
        if result.source_size and min(size[0] / result.source_size[0], size[1] / result.source_size[1]) > 1:
            upscaled += 1
    if usable and upscaled / len(usable) > MIN_UPSCALED_SHARE:
        warn(f"{upscaled} of {len(usable)} selected clips have a resolution lower than the output and are scaled up")


def resolve_output(output: Path, workdir: Path, input_dir: Path, preview: bool) -> Path:
    """The final path of the video: relative to the workdir, never inside the input, in an existing folder."""
    path = output if output.is_absolute() else workdir / output
    path = Path(os.path.abspath(path))
    if path.suffix.lower() != ".mp4":
        raise PlanError(f"the output must be an .mp4 file, got {path.name}")
    if preview:
        path = path.with_name(path.stem + PREVIEW_SUFFIX + path.suffix)
    parent = path.parent.resolve()
    if parent == input_dir.resolve() or input_dir.resolve() in parent.parents:
        raise PlanError(f"the output {path} is inside the input folder: nothing is ever written there")
    if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
        raise PlanError(f"the folder of the output does not exist or is not writable: {parent}")
    return path


def _report(
    plan, options, output, ok, spec, layout, results, usable, blocks, checks, music, fades, effects, encoder,
    fallback, warnings, elapsed, sound,
) -> dict:
    elements = [element for element, _ in usable]
    return {
        "ok": ok,
        "output": str(output),
        "preview": options.preview,
        "output_spec": {"width": spec.width, "height": spec.height, "fps": spec.fps},
        "planned_duration": round(layout.duration, 3),
        "plan_planned_duration": plan.planned_duration,
        "obtained_duration": _obtained(checks),
        "elapsed_seconds": round(elapsed, 1),
        "encoder": {"name": encoder, "requested_hwaccel": options.hwaccel, "fallback_reason": fallback},
        "segments": {
            "total": len(results),
            "reused": sum(1 for r in results if r.status == REUSED),
            "regenerated": [r.source for r in results if r.status == REGENERATED],
            "skipped": [{"source": r.source, "reason": r.reason} for r in results if r.status == SKIPPED],
            "vfr_converted": [r.source for r in results if r.vfr_converted],
            "hdr_converted": [r.source for r in results if r.hdr_converted],
        },
        "effects": {"applied": effects.applied, "adjusted": [note.to_dict() for note in effects.adjusted]},
        "blocks": [len(block) for block in blocks],
        "music": _music_report(music, fades),
        "clip_audio": sound,
        "checks": [check.to_dict() for check in checks],
        "warnings": warnings,
    }


def _obtained(checks: list[Check]) -> float | None:
    for check in checks:
        if check.name == "duration":
            try:
                return float(check.detail.split(" s,")[0])
            except ValueError:
                return None
    return None


def _log_outcome(report: dict) -> None:
    planned, obtained = report["planned_duration"], report["obtained_duration"]
    logger.info("rendering %s: planned %.1f s, obtained %s s", "done" if report["ok"] else "FAILED", planned, obtained)

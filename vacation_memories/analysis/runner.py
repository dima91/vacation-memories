"""Scanning and analysis of a media folder, shared by the pipeline and the evaluation.

Metadata, technical analysis, technical threshold, near-duplicates, AI analysis of the survivors and
ranking, all through the cache of the working folder: a second analysis of the same material with
the same parameters reads everything from the cache. Ollama is contacted only for the frames whose
answers are not cached yet.
"""

import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

from vacation_memories.ai.ollama_client import OllamaClient
from vacation_memories.ai.vision_analyzer import (
    AI_CACHED,
    AI_NOT_OFFERED,
    AI_UNAVAILABLE,
    AiCoverage,
    VisionAnalyzer,
    analyze_candidates,
    prioritize,
    sample_timestamps,
)
from vacation_memories.ai.vision_schema import VisionResult, aggregate
from vacation_memories.analysis.analysis_log import AnalysisLog
from vacation_memories.analysis.audio_classifier import AudioClassifier, AudioModelError
from vacation_memories.analysis.cache_manager import CacheManager
from vacation_memories.analysis.duplicate_detector import DuplicateResult, HashBackend, find_duplicates
from vacation_memories.analysis.media_scanner import MediaFile, scan_media
from vacation_memories.analysis.metadata_extractor import MediaMetadata, load_metadata
from vacation_memories.analysis.technical_analysis import Candidate, analyze_media
from vacation_memories.core.atomic import atomic_write_json
from vacation_memories.core.config import Settings
from vacation_memories.core.process import ShutdownController, ToolRunner
from vacation_memories.core.runtime_profile import (
    DetectionEnv,
    detect_ollama,
    loaded_model_placement,
    record_model_placement,
)
from vacation_memories.planning.edit_planner import estimated_clip_count
from vacation_memories.planning.scene_ranker import (
    Discarded,
    Ranking,
    capture_time,
    interesting_audio,
    rank_candidates,
    technical_filter,
)
from vacation_memories.rendering.renderer import Progress

logger = logging.getLogger(__name__)

RUNTIME_PROFILE_NAME = "runtime_profile.json"
CANDIDATES_NAME = "candidates.json"
CANDIDATES_VERSION = 3  # 3: timings, issues, per-file format and cache use, per-candidate AI outcome


class RequirementsError(Exception):
    """Something the run needs is missing (exit code 4)."""


@dataclass(frozen=True)
class AnalysisRequest:
    """What decides the result of an analysis."""

    input: Path
    workdir: Path
    duration: float  # the target of the edit, which sizes the AI budget
    assume_tz: str | None
    no_ai: bool
    model: str
    ai_resolution: int
    ai_frames: int | None
    ai_time_budget: float | None
    no_audio_analysis: bool = False  # leave the sound of the clips unanalyzed


@dataclass
class Analysis:
    ranking: Ranking  # the candidates above the technical threshold that represent their duplicate group
    coverage: AiCoverage | None  # None without AI
    counts: dict
    metadata: dict[Path, MediaMetadata]  # of every readable file
    candidates: list[Candidate]  # every candidate of the readable files, discarded ones included
    ai_results: dict[str, VisionResult]
    duplicates: DuplicateResult  # the grouping of the candidates above the technical threshold
    files: list[MediaFile] = field(default_factory=list)  # every media file found, readable or not
    audio_analyzed: bool = False  # the sound of the clips was scored
    audio_interesting: set[str] = field(default_factory=set)  # ids of the segments whose sound is worth keeping
    timings: dict[str, float] = field(default_factory=dict)  # seconds per stage, and the total
    log: AnalysisLog = field(default_factory=AnalysisLog)  # files skipped and what came from the cache
    ai_outcomes: dict[str, str] = field(default_factory=dict)  # candidate id -> what became of its frame

    @cached_property
    def duplicates_of_everything(self) -> DuplicateResult:
        """The grouping, and the similarities, of every candidate of the readable files."""
        return find_duplicates([candidate.duplicate_item() for candidate in self.candidates], HashBackend())

    def ranking_of_everything(self, config) -> Ranking:
        """Every candidate of the readable files, whatever its quality or duplicates (for the random baseline)."""
        return rank_candidates(self.candidates, self.metadata, self.duplicates_of_everything, self.ai_results, config,
                               ai_used=bool(self.ai_results))

    def ranking_without_ai(self, config) -> Ranking:
        """The same candidates as `ranking`, scored as if the vision model had not answered."""
        survivors = [item.candidate for item in self.ranking.ranked]
        ranking = rank_candidates(survivors, self.metadata, self.duplicates, {}, config, ai_used=False)
        ranking.discarded = list(self.ranking.discarded)
        return ranking


def run_analysis(
    request: AnalysisRequest,
    settings: Settings,
    *,
    controller: ShutdownController,
    progress: Progress,
    env: DetectionEnv,
) -> Analysis:
    """Analyze the folder of `request` with the selection configuration and AI options of `settings`."""
    config = settings.selection
    log, timings = AnalysisLog(), {}
    began = lap = time.monotonic()

    def lapped(stage: str) -> None:
        nonlocal lap
        now = time.monotonic()
        timings[stage], lap = round(now - lap, 3), now

    progress.phase("scanning", 0)
    files = scan_media(request.input)
    lapped("scanning")
    backend = HashBackend()
    with CacheManager(request.workdir) as cache:
        progress.phase("reading metadata", len(files))
        loaded = load_metadata(files, cache, request.assume_tz, check=controller.check,
                               progress=progress.advance, runner=ToolRunner(controller), log=log)
        metadata = {media.rel_path: info for media, info in loaded}
        readable = [media for media, _ in loaded]
        lapped("metadata")

        progress.phase("technical analysis", len(readable))
        audio = _audio_classifier(request)
        candidates = analyze_media(readable, backend, audio=audio, runner=ToolRunner(controller), cache=cache,
                                   check=controller.check, progress=progress.advance, log=log)
        lapped("technical")
        audio_interesting = interesting_audio(candidates, config)
        passed, discarded = technical_filter(candidates, config)
        duplicates = find_duplicates([candidate.duplicate_item() for candidate in passed], backend)
        representatives = duplicates.representatives()
        survivors = [candidate for candidate in passed if candidate.id in representatives]
        for group in duplicates.duplicate_groups:
            discarded += [Discarded(member.id, "duplicate", member.reason) for member in group.duplicates]
        logger.info(
            "analysis: %d file(s), %d candidate(s), %d below the technical threshold, %d duplicate(s), "
            "%d left", len(files), len(candidates), len(candidates) - len(passed),
            len(passed) - len(survivors), len(survivors),
        )
        lapped("duplicates")
        ai_results, coverage, ai_outcomes = _ai_phase(request, settings, survivors, readable, cache, controller, progress,
                                                      env)
        lapped("ai")

    ranking = rank_candidates(survivors, metadata, duplicates, ai_results, config, ai_used=bool(ai_results))
    ranking.discarded = discarded
    counts = {
        "files": len(files),
        "readable_files": len(readable),
        "candidates": len(candidates),
        "below_technical_threshold": len(candidates) - len(passed),
        "duplicates": len(passed) - len(survivors),
        "eligible": len(survivors),
    }
    timings["total"] = round(time.monotonic() - began, 3)
    return Analysis(ranking, coverage, counts, metadata, candidates, ai_results, duplicates, files,
                    audio is not None, audio_interesting, timings, log, ai_outcomes)


def _audio_classifier(request: AnalysisRequest) -> AudioClassifier | None:
    if request.no_audio_analysis:
        logger.info("audio analysis skipped (--no-audio-analysis)")
        return None
    try:
        return AudioClassifier()
    except AudioModelError as error:
        logger.warning("%s: continuing without the audio analysis", error)
        return None


def write_candidates(analysis: Analysis, workdir: Path) -> Path:
    """Save the catalog of the analysis in `<workdir>/candidates.json`, atomically (section 5 of `UI-SPEC.md`)."""
    path = Path(workdir) / CANDIDATES_NAME
    atomic_write_json(path, candidates_document(analysis))
    return path


def candidates_document(analysis: Analysis) -> dict:
    """What the editor needs to browse the material without rerunning the analysis or opening the cache.

    `files` are the media found in the folder with the size and `mtime_ns` they had when analyzed (the
    editor compares them with the folder to tell whether the analysis is still complete), `readable`
    telling the files that gave candidates from those that could not be read. Every candidate of the
    readable files is listed, with its scores (`final` and `narrative_score` only for those that
    survived the filters: the others were never ranked), the AI fields, its day, its group of near
    duplicates and, when it was left out, the reason. Paths are relative to the input folder.
    """
    ranked = {item.id: item for item in analysis.ranking.ranked}
    discarded = {item.id: item for item in analysis.ranking.discarded}
    groups = {}
    for group in analysis.duplicates.duplicate_groups:
        info = {"representative": group.representative, "size": len(group.members)}
        for member in group.members:
            groups[member.id] = info

    files = []
    for media in analysis.files:
        info = analysis.metadata.get(media.rel_path)
        files.append({
            "path": media.rel_path.as_posix(), "type": media.kind, "size": media.size, "mtime_ns": media.mtime_ns,
            "readable": info is not None, "duration": None if info is None else info.duration,
            "has_audio": info is not None and info.has_audio,
            "date_source": None if info is None else info.date_source,
            "width": None if info is None else info.width, "height": None if info is None else info.height,
            "fps": None if info is None else info.fps, "is_vfr": info is not None and info.is_vfr,
            "rotation": 0 if info is None else info.rotation,
            "cached": media.rel_path.as_posix() in analysis.log.technical_cached,
        })

    candidates = []
    for candidate in analysis.candidates:
        item, removed, ai = ranked.get(candidate.id), discarded.get(candidate.id), analysis.ai_results.get(candidate.id)
        captured = capture_time(candidate, analysis.metadata[candidate.rel_path])
        candidates.append({
            "id": candidate.id,
            "type": candidate.kind,
            "source": candidate.rel_path.as_posix(),
            "start": candidate.start,
            "end": candidate.end,
            "status": "eligible" if item else "discarded",
            "discard": None if item or removed is None else {"reason": removed.reason, "detail": removed.detail},
            "score": {
                "final": None if item is None else round(item.final_score, 4),
                "technical_score": round(candidate.technical_score, 4),
                "narrative_score": None if item is None else round(item.narrative_score, 4),
                "components": None if item is None else item.components,
            },
            "moment_type": None if ai is None else ai.moment_type,
            "category": None if ai is None else ai.category,
            "narrative_value": None if ai is None else ai.narrative_value,
            "audio_score": None if candidate.audio_score is None else round(candidate.audio_score, 4),
            "audio_interesting": candidate.id in analysis.audio_interesting,
            "quality": {"sharpness": round(candidate.quality.sharpness, 4), "exposure": round(candidate.quality.exposure, 4),
                        "contrast": round(candidate.quality.contrast, 4),
                        "black_fraction": round(candidate.quality.black_fraction, 4)},
            "ai_status": _ai_status(analysis, candidate.id, eligible=item is not None),
            "description": None if ai is None else ai.description,
            "captured_at": captured.isoformat(timespec="milliseconds"),
            "day": captured.date().isoformat(),
            "group": groups.get(candidate.id),
        })
    return {
        "version": CANDIDATES_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": analysis.counts,
        "audio": {"analyzed": analysis.audio_analyzed},
        "timings": analysis.timings,
        "cache": {"metadata_files": len(analysis.log.metadata_cached), "technical_files": len(analysis.log.technical_cached)},
        "issues": [issue.to_dict() for issue in analysis.log.issues],
        "ai": {"used": analysis.ranking.ai_used,
               "coverage": None if analysis.coverage is None else analysis.coverage.to_dict()},
        "files": files,
        "candidates": candidates,
    }


def _ai_status(analysis: Analysis, candidate_id: str, *, eligible: bool) -> str | None:
    """What became of the frame of a candidate in the AI phase; `None` when the phase did not apply to it."""
    if analysis.coverage is None or not eligible:
        return None
    return analysis.ai_outcomes.get(candidate_id, AI_NOT_OFFERED)


def _ai_phase(request, settings, survivors, readable, cache, controller, progress, env):
    if request.no_ai:
        logger.info("AI analysis skipped (--no-ai)")
        return {}, None, {}
    client = OllamaClient(settings.ollama_url, request.model, timeout=settings.ai_timeout)
    analyzer = VisionAnalyzer(client, model=request.model, resolution=request.ai_resolution, cache=cache,
                              unload_model=settings.ai_unload_model)
    ordered = prioritize(survivors)
    if request.ai_frames is not None:
        selected, frames, budget = ordered[: request.ai_frames], request.ai_frames, None
    else:
        cap = math.ceil(settings.selection.ai_frames_per_clip * estimated_clip_count(request.duration,
                                                                                      settings.selection))
        selected, frames, budget = ordered[:cap], None, request.ai_time_budget
    media_by_path = {media.rel_path: media for media in readable}

    samples = settings.selection.ai_samples_per_segment
    answers = {
        candidate.id: [analyzer.lookup(media_by_path[candidate.rel_path], timestamp)
                       for timestamp in sample_timestamps(candidate, samples)]
        for candidate in selected
    }
    frame_count = sum(map(len, answers.values()))
    cached_frames = sum(answer is not None for frame_answers in answers.values() for answer in frame_answers)
    cached = {candidate_id: result for candidate_id, frame_answers in answers.items()
              if (result := aggregate(frame_answers)) is not None}
    if cached_frames == frame_count:
        logger.info("AI analysis: all %d frame(s) already in the cache, Ollama is not contacted", frame_count)
        coverage = AiCoverage(model=request.model, mode="cache", limit=len(selected), candidates=len(survivors),
                              selected=len(selected), analyzed=len(cached), from_cache=len(cached),
                              frames_analyzed=cached_frames)
        return cached, coverage, dict.fromkeys(cached, AI_CACHED)

    ollama = detect_ollama(env, settings.ollama_url, request.model, logger.warning)
    _record_ollama(request.workdir, ollama.to_dict())
    if not ollama.reachable or not ollama.model_present:
        problem = (f"Ollama is not reachable at {settings.ollama_url}" if not ollama.reachable
                   else f"the model {request.model} is not installed in Ollama (see `ollama list`)")
        if settings.require_ai:
            raise RequirementsError(f"{problem}, and --require-ai is set")
        logger.warning("%s: continuing without AI for the %d frame(s) not in the cache", problem,
                       frame_count - cached_frames)
        coverage = AiCoverage(model=request.model, mode="unavailable", limit=len(selected),
                              candidates=len(survivors), selected=len(selected), analyzed=len(cached),
                              from_cache=len(cached), frames_analyzed=cached_frames)
        outcomes = dict.fromkeys((candidate.id for candidate in selected), AI_UNAVAILABLE)
        return cached, coverage, {**outcomes, **dict.fromkeys(cached, AI_CACHED)}

    controller.on_shutdown(client.abort)
    progress.phase("AI analysis", frame_count)
    with analyzer:
        outcome = analyze_candidates(
            selected, media_by_path, analyzer, frames=frames, time_budget=budget, samples=samples,
            max_concurrency=settings.ai_max_concurrency,
            probe_placement=lambda: loaded_model_placement(env, settings.ollama_url, request.model),
            progress=lambda done, total: progress.advance_to(done), stop=lambda: controller.requested,
        )
    controller.check()
    outcome.coverage.candidates = len(survivors)
    record_model_placement(request.workdir / RUNTIME_PROFILE_NAME, outcome.coverage.placement)
    if settings.require_ai and selected and not outcome.results:
        raise RequirementsError("the vision model gave no usable answer, and --require-ai is set")
    return outcome.results, outcome.coverage, outcome.outcomes


def _record_ollama(workdir: Path, info: dict) -> None:
    path = workdir / RUNTIME_PROFILE_NAME
    try:
        data = json.loads(path.read_text())
        data["ollama"] = info
        atomic_write_json(path, data)
    except (OSError, ValueError):
        logger.warning("cannot record the Ollama state in %s", path)

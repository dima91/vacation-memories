"""The report of the analysis (`GET /projects/{p}/report`): what happened to every file, and why, from `candidates.json`.

Everything is read from the document the pipeline wrote; nothing is analyzed again. A document written before version 3
has no timings, issues or AI outcomes: the report says so (`recorded: false`) and shows what it can. Files are named by
their relative path and their opaque media id, the same ones the catalog uses.
"""

from collections import Counter, defaultdict

from vacation_memories.ai.vision_analyzer import (
    AI_FRAME_FAILED,
    AI_MODEL_FAILED,
    AI_MODEL_TIMEOUT,
    AI_NOT_OFFERED,
    AI_SKIPPED_BUDGET,
    AI_SKIPPED_FAILURES,
    AI_UNAVAILABLE,
)
from vacation_memories.analysis.analysis_log import METADATA_UNREADABLE, SAMPLING_FAILED
from vacation_memories.editor.catalog import file_id

RECORDED_VERSION = 3  # the first `candidates.json` with timings, issues and the AI outcome of every candidate
PHASES = ("scanning", "metadata", "technical", "duplicates", "ai")
LOW_RESOLUTION_SHORT_SIDE = 720  # px: below it a clip looks small next to the HD output
HISTOGRAM_BUCKETS = 10
WORST_FILES = 5
LISTED_FILES = 50  # files named inside one problem; its `count` says how many there are

ERROR, WARNING, INFO = "error", "warning", "info"
NO_CANDIDATES, ALL_DISCARDED = "no_candidates", "all_discarded"
ALL_DISCARDED_DUPLICATES = "all_duplicates"
DUPLICATE = "duplicate"
DATE_FROM_MTIME, ANALYSIS_STALE, NOT_RECORDED = "date_from_mtime", "analysis_stale", "not_recorded"
AI_ABORTED = "ai_aborted"
# AI outcome of a candidate -> problem code and severity
_AI_PROBLEMS = {
    AI_FRAME_FAILED: ("ai_frame_failed", WARNING), AI_MODEL_TIMEOUT: ("ai_model_timeout", WARNING),
    AI_MODEL_FAILED: ("ai_model_failed", WARNING), AI_SKIPPED_BUDGET: ("ai_skipped_budget", WARNING),
    AI_SKIPPED_FAILURES: ("ai_skipped_after_failures", WARNING), AI_UNAVAILABLE: ("ai_unavailable", WARNING),
    AI_NOT_OFFERED: ("ai_not_offered", INFO),
}
# What a new run tries again, because failures are never cached. `ai_aborted` is left out: it repeats the AI outcomes.
_RETRYABLE = {METADATA_UNREADABLE, SAMPLING_FAILED, ANALYSIS_STALE,
              *(code for code, severity in _AI_PROBLEMS.values() if severity == WARNING)}


def build_report(document: dict | None, freshness: dict | None = None) -> dict:
    """`freshness` is the project's `analysis` block (files new, changed or removed since the analysis)."""
    if document is None:
        return {"present": False}
    files = document.get("files", [])
    candidates = document.get("candidates", [])
    recorded = document.get("version", 0) >= RECORDED_VERSION
    by_file: dict[str, list[dict]] = defaultdict(list)
    for candidate in candidates:
        by_file[candidate["source"]].append(candidate)
    issues = {issue["path"]: issue for issue in document.get("issues", [])}

    rows = [_file_row(entry, by_file.get(entry["path"], []), issues.get(entry["path"])) for entry in files]
    problems = _problems(document, rows, recorded, freshness)
    return {
        "present": True,
        "recorded": recorded,
        "generated_at": document.get("generated_at"),
        "summary": _summary(files, candidates, rows),
        "timing": _timing(document, files, recorded),
        "discards": _discards(candidates),
        "duplicates": _duplicates(candidates),
        "quality": _quality(candidates, rows),
        "ai": _ai(document, candidates, recorded),
        "audio": _audio(document, files, candidates),
        "dates": _dates(files, candidates),
        "formats": _formats(files),
        "problems": problems,
        "files": rows,
    }


def retryable_problems(document: dict | None, freshness: dict | None = None) -> list[dict]:
    """The problems of the report that a new run may solve, without their files: the editor warns about these."""
    return [{key: problem[key] for key in ("code", "severity", "count")}
            for problem in build_report(document, freshness).get("problems", []) if problem["code"] in _RETRYABLE]


def _file_row(entry: dict, candidates: list[dict], issue: dict | None) -> dict:
    scores = [item["score"]["technical_score"] for item in candidates]
    discarded = Counter(item["discard"]["reason"] for item in candidates if item.get("discard"))
    ai = Counter(item["ai_status"] for item in candidates if item.get("ai_status"))
    return {
        "path": entry["path"], "media": file_id(entry["path"]), "type": entry["type"], "readable": entry.get("readable", True),
        "size": entry.get("size"), "duration": entry.get("duration"), "has_audio": entry.get("has_audio"),
        "width": entry.get("width"), "height": entry.get("height"), "fps": entry.get("fps"),
        "date_source": entry.get("date_source"), "cached": entry.get("cached"),
        "candidates": len(candidates), "eligible": sum(1 for item in candidates if item["status"] == "eligible"),
        "discarded": dict(discarded), "ai": dict(ai),
        "technical_mean": None if not scores else round(sum(scores) / len(scores), 4),
        "technical_min": None if not scores else min(scores),
        "issue": issue,
    }


def _summary(files: list[dict], candidates: list[dict], rows: list[dict]) -> dict:
    videos = [entry for entry in files if entry["type"] == "video"]
    eligible = sum(1 for item in candidates if item["status"] == "eligible")
    return {
        "files": len(files), "photos": len(files) - len(videos), "videos": len(videos),
        "readable": sum(1 for entry in files if entry.get("readable", True)),
        "unreadable": sum(1 for entry in files if not entry.get("readable", True)),
        "without_candidates": sum(1 for row in rows if row["readable"] and row["candidates"] == 0),
        "size_bytes": sum(entry.get("size") or 0 for entry in files),
        "video_seconds": round(sum(entry.get("duration") or 0 for entry in videos), 1),
        "candidates": len(candidates), "eligible": eligible, "discarded": len(candidates) - eligible,
    }


def _timing(document: dict, files: list[dict], recorded: bool) -> dict:
    timings = document.get("timings") or {}
    cache = document.get("cache") or {}
    cached = sum(1 for entry in files if entry.get("cached"))
    return {
        "recorded": recorded and bool(timings), "total_seconds": timings.get("total"),
        "phases": [{"phase": name, "seconds": timings[name]} for name in PHASES if name in timings],
        "files_from_cache": cached if recorded else None, "files_analyzed_now": len(files) - cached if recorded else None,
        "metadata_from_cache": cache.get("metadata_files"),
    }


def _discards(candidates: list[dict]) -> list[dict]:
    counts = Counter(item["discard"]["reason"] for item in candidates if item.get("discard"))
    return [{"reason": reason, "count": count} for reason, count in counts.most_common()]


def _duplicates(candidates: list[dict]) -> dict:
    groups = {item["group"]["representative"]: item["group"]["size"] for item in candidates if item.get("group")}
    return {"groups": len(groups), "largest": max(groups.values(), default=0)}


def _quality(candidates: list[dict], rows: list[dict]) -> dict:
    histogram = [0] * HISTOGRAM_BUCKETS
    for item in candidates:
        bucket = min(int(item["score"]["technical_score"] * HISTOGRAM_BUCKETS), HISTOGRAM_BUCKETS - 1)
        histogram[bucket] += 1
    scored = sorted((row for row in rows if row["technical_mean"] is not None), key=lambda row: row["technical_mean"])
    worst = [{"path": row["path"], "media": row["media"], "technical_mean": row["technical_mean"]} for row in scored[:WORST_FILES]]
    return {"histogram": histogram, "worst": worst}


def _ai(document: dict, candidates: list[dict], recorded: bool) -> dict:
    ai = document.get("ai") or {}
    outcomes = Counter(item["ai_status"] for item in candidates if item.get("ai_status"))
    return {"used": bool(ai.get("used")), "coverage": ai.get("coverage"), "outcomes": dict(outcomes) if recorded else None}


def _audio(document: dict, files: list[dict], candidates: list[dict]) -> dict:
    videos = [entry for entry in files if entry["type"] == "video" and entry.get("readable", True)]
    return {
        "analyzed": bool((document.get("audio") or {}).get("analyzed")),
        "interesting": sum(1 for item in candidates if item.get("audio_interesting")),
        "videos_without_audio": sum(1 for entry in videos if entry.get("has_audio") is False),
    }


def _dates(files: list[dict], candidates: list[dict]) -> dict:
    days = Counter(item["day"] for item in candidates if item.get("day"))
    eligible = Counter(item["day"] for item in candidates if item.get("day") and item["status"] == "eligible")
    per_day = [{"day": day, "candidates": days[day], "eligible": eligible[day]} for day in sorted(days)]
    return {
        "first": per_day[0]["day"] if per_day else None, "last": per_day[-1]["day"] if per_day else None,
        "days": len(per_day), "per_day": per_day,
        "from_mtime": sum(1 for entry in files if entry.get("date_source") == "mtime"),
    }


def _formats(files: list[dict]) -> dict:
    videos = [entry for entry in files if entry["type"] == "video" and entry.get("readable", True)]
    short = [entry for entry in videos if entry.get("width") and min(entry["width"], entry["height"]) < LOW_RESOLUTION_SHORT_SIDE]
    return {
        "low_resolution": len(short), "variable_frame_rate": sum(1 for entry in videos if entry.get("is_vfr")),
        "rotated": sum(1 for entry in videos if entry.get("rotation")),
    }


def _problem(code: str, severity: str, rows: list[dict], messages: dict[str, str] | None = None, count: int | None = None) -> dict:
    listed = [{"path": row["path"], "media": row["media"], "message": (messages or {}).get(row["path"])}
              for row in rows[:LISTED_FILES]]
    return {"code": code, "severity": severity, "count": len(rows) if count is None else count, "files": listed}


def _problems(document: dict, rows: list[dict], recorded: bool, freshness: dict | None) -> list[dict]:
    problems: list[dict] = []
    if not recorded:
        problems.append(_problem(NOT_RECORDED, INFO, [], count=0))
    for code in (METADATA_UNREADABLE, SAMPLING_FAILED):
        flagged = [row for row in rows if row["issue"] and row["issue"]["code"] == code]
        if flagged:
            problems.append(_problem(code, ERROR, flagged, {row["path"]: row["issue"]["message"] for row in flagged}))
    # Readable files that gave nothing, and files whose every candidate was left out: nothing of them can reach the video.
    unexplained = [row for row in rows if row["readable"] and row["candidates"] == 0 and not row["issue"]]
    if unexplained:
        problems.append(_problem(NO_CANDIDATES, WARNING, unexplained))
    left_out = [row for row in rows if row["candidates"] > 0 and row["eligible"] == 0]
    if left_out:
        reasons = {row["path"]: ", ".join(f"{reason} × {count}" for reason, count in sorted(row["discarded"].items())) for row in left_out}
        # A file whose moments all repeat others is no failure of the analysis.
        only_duplicates = [row for row in left_out if set(row["discarded"]) == {DUPLICATE}]
        others = [row for row in left_out if row not in only_duplicates]
        if others:
            problems.append(_problem(ALL_DISCARDED, WARNING, others, reasons))
        if only_duplicates:
            problems.append(_problem(ALL_DISCARDED_DUPLICATES, INFO, only_duplicates))
    problems += _ai_problems(document, rows)
    from_mtime = [row for row in rows if row["date_source"] == "mtime"]
    if from_mtime:
        problems.append(_problem(DATE_FROM_MTIME, WARNING, from_mtime))
    changed = (freshness or {}).get("files") or {}
    stale = (changed.get("new_or_changed") or 0) + (changed.get("removed") or 0)
    if freshness and freshness.get("present") and stale:
        problems.append(_problem(ANALYSIS_STALE, WARNING, [], count=stale))
    return problems


def _ai_problems(document: dict, rows: list[dict]) -> list[dict]:
    problems = []
    coverage = (document.get("ai") or {}).get("coverage") or {}
    if coverage.get("aborted"):
        problems.append(_problem(AI_ABORTED, ERROR, [], count=coverage.get("failed", 0)))
    for outcome, (code, severity) in _AI_PROBLEMS.items():
        affected = [row for row in rows if row["ai"].get(outcome)]
        total = sum(row["ai"][outcome] for row in affected)
        if total:
            problems.append(_problem(code, severity, affected, count=total))
    return problems

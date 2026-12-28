"""The report of the analysis: what `build_report` makes of a `candidates.json`. Synthetic documents only."""

import pytest

from vacation_memories.editor.catalog import file_id
from vacation_memories.editor.report import build_report, retryable_problems


def file_entry(path, kind="photo", **extra):
    return {"path": path, "type": kind, "size": 1000, "mtime_ns": 1, "readable": True, "duration": None,
            "has_audio": False, "date_source": "exif", "width": 1920, "height": 1080, "fps": None, "is_vfr": False,
            "rotation": 0, "cached": False, **extra}


def candidate(source, start=None, end=None, *, status="eligible", technical=0.8, day="2024-07-01", discard=None,
              ai_status=None, group=None, **extra):
    identifier = source if start is None else f"{source}#{start:.3f}-{end:.3f}"
    return {"id": identifier, "type": "photo" if start is None else "video", "source": source, "start": start, "end": end,
            "status": status, "discard": discard, "day": day, "ai_status": ai_status, "group": group,
            "score": {"final": None, "technical_score": technical, "narrative_score": None, "components": None},
            "audio_interesting": False, **extra}


def document(files, candidates, **extra):
    return {"version": 3, "generated_at": "2024-07-02T10:00:00+00:00", "counts": {}, "audio": {"analyzed": True},
            "ai": {"used": False, "coverage": None}, "timings": {"scanning": 0.5, "metadata": 2.0, "technical": 30.0,
                                                                   "duplicates": 1.5, "ai": 0.0, "total": 34.0},
            "cache": {"metadata_files": 0, "technical_files": 0}, "issues": [], "files": files, "candidates": candidates,
            **extra}


def codes(report):
    return {problem["code"]: problem for problem in report["problems"]}


def test_no_analysis_gives_no_report():
    assert build_report(None) == {"present": False}


def test_a_clean_analysis_has_no_problem_and_the_time_of_every_phase():
    report = build_report(document([file_entry("a.jpg")], [candidate("a.jpg")]))
    assert report["problems"] == [] and report["recorded"]
    assert report["timing"]["total_seconds"] == 34.0
    assert [phase["phase"] for phase in report["timing"]["phases"]] == ["scanning", "metadata", "technical", "duplicates", "ai"]
    assert report["summary"]["files"] == 1 and report["summary"]["eligible"] == 1


def test_an_unreadable_file_is_an_error_with_the_message_of_the_tool():
    files = [file_entry("a.jpg"), file_entry("bad.mp4", "video", readable=False, width=None, height=None)]
    issues = [{"path": "bad.mp4", "code": "metadata_unreadable", "message": "ffprobe: moov atom not found"}]
    report = build_report(document(files, [candidate("a.jpg")], issues=issues))
    problem = codes(report)["metadata_unreadable"]
    assert problem["severity"] == "error" and problem["count"] == 1
    assert problem["files"] == [{"path": "bad.mp4", "media": file_id("bad.mp4"), "message": "ffprobe: moov atom not found"}]
    assert report["summary"]["unreadable"] == 1 and report["summary"]["without_candidates"] == 0


def test_a_readable_file_without_candidates_is_told_apart_from_one_that_failed_to_decode():
    files = [file_entry("a.jpg"), file_entry("b.jpg"), file_entry("c.jpg")]
    issues = [{"path": "b.jpg", "code": "sampling_failed", "message": "cannot decode"}]
    report = build_report(document(files, [candidate("a.jpg")], issues=issues))
    found = codes(report)
    assert [item["path"] for item in found["sampling_failed"]["files"]] == ["b.jpg"]
    assert [item["path"] for item in found["no_candidates"]["files"]] == ["c.jpg"]  # nothing says why: a warning
    assert report["summary"]["without_candidates"] == 2


def test_a_file_whose_moments_were_all_left_out_says_the_reasons_unless_they_only_repeat_others():
    black = {"reason": "mostly_black", "detail": "black for 95% of the frames"}
    repeat = {"reason": "duplicate", "detail": "like a.jpg"}
    files = [file_entry("a.jpg"), file_entry("dark.jpg"), file_entry("twin.jpg")]
    items = [candidate("a.jpg"), candidate("dark.jpg", status="discarded", discard=black),
             candidate("twin.jpg", status="discarded", discard=repeat)]
    found = codes(build_report(document(files, items)))
    assert found["all_discarded"]["files"][0]["message"] == "mostly_black × 1" and found["all_discarded"]["severity"] == "warning"
    assert found["all_duplicates"]["severity"] == "info" and found["all_duplicates"]["files"][0]["path"] == "twin.jpg"


def test_the_ai_outcomes_are_counted_and_each_kind_is_a_problem():
    files = [file_entry("a.jpg"), file_entry("b.jpg"), file_entry("c.jpg")]
    items = [candidate("a.jpg", ai_status="analyzed"), candidate("b.jpg", ai_status="model_failed"),
             candidate("c.jpg", ai_status="skipped_budget")]
    coverage = {"model": "m", "aborted": True, "failed": 1}
    report = build_report(document(files, items, ai={"used": True, "coverage": coverage}))
    assert report["ai"]["outcomes"] == {"analyzed": 1, "model_failed": 1, "skipped_budget": 1}
    found = codes(report)
    assert found["ai_model_failed"]["count"] == 1 and found["ai_skipped_budget"]["files"][0]["path"] == "c.jpg"
    assert found["ai_aborted"]["severity"] == "error"


def test_a_timeout_of_the_model_is_a_problem_of_its_own():
    report = build_report(document([file_entry("a.jpg")], [candidate("a.jpg", ai_status="model_timeout")]))
    assert codes(report)["ai_model_timeout"]["severity"] == "warning" and "ai_model_failed" not in codes(report)


def test_the_retryable_problems_are_those_a_new_run_may_solve():
    files = [file_entry("bad.jpg", readable=False), file_entry("odd.jpg"), file_entry("dark.jpg", date_source="mtime")]
    issues = [{"path": "bad.jpg", "code": "metadata_unreadable", "message": "x"},
              {"path": "odd.jpg", "code": "sampling_failed", "message": "x"}]
    outcomes = ("frame_failed", "model_timeout", "model_failed", "skipped_budget", "skipped_after_failures", "unavailable",
                "not_offered", "analyzed", "cached")
    files += [file_entry(f"{outcome}.jpg") for outcome in outcomes]
    items = [candidate(f"{outcome}.jpg", ai_status=outcome) for outcome in outcomes]
    items.append(candidate("dark.jpg", status="discarded", discard={"reason": "mostly_black", "detail": None}))
    freshness = {"present": True, "files": {"new_or_changed": 2, "removed": 0}}
    analysis = document(files, items, issues=issues, ai={"used": True, "coverage": {"aborted": True, "failed": 3}})

    everything = {"ai_aborted", "ai_not_offered", "all_discarded", "date_from_mtime"}
    assert everything <= set(codes(build_report(analysis, freshness)))  # they are in the report, not in the warning
    found = retryable_problems(analysis, freshness)
    assert {problem["code"] for problem in found} == {
        "metadata_unreadable", "sampling_failed", "ai_frame_failed", "ai_model_timeout", "ai_model_failed",
        "ai_skipped_budget", "ai_skipped_after_failures", "ai_unavailable", "analysis_stale"}
    assert found[0] == {"code": "metadata_unreadable", "severity": "error", "count": 1}


def test_no_analysis_and_a_clean_one_have_nothing_to_retry():
    assert retryable_problems(None) == []
    assert retryable_problems(document([file_entry("a.jpg")], [candidate("a.jpg", ai_status="analyzed")])) == []


def test_dates_from_the_modification_time_are_reported():
    files = [file_entry("a.jpg", date_source="mtime"), file_entry("b.jpg")]
    report = build_report(document(files, [candidate("a.jpg"), candidate("b.jpg", day="2024-07-03")]))
    assert codes(report)["date_from_mtime"]["count"] == 1
    assert report["dates"]["days"] == 2 and report["dates"]["first"] == "2024-07-01" and report["dates"]["from_mtime"] == 1


def test_quality_formats_audio_and_duplicates():
    files = [file_entry("a.mp4", "video", width=640, height=360, is_vfr=True, rotation=90, duration=10.0, has_audio=False),
             file_entry("b.jpg")]
    items = [candidate("a.mp4", 0, 5, technical=0.05, group={"representative": "b.jpg", "size": 3}),
             candidate("b.jpg", technical=0.95, group={"representative": "b.jpg", "size": 3}, audio_interesting=True)]
    report = build_report(document(files, items))
    assert report["quality"]["histogram"][0] == 1 and report["quality"]["histogram"][9] == 1
    assert report["quality"]["worst"][0]["path"] == "a.mp4"
    assert report["formats"] == {"low_resolution": 1, "variable_frame_rate": 1, "rotated": 1}
    assert report["audio"] == {"analyzed": True, "interesting": 1, "videos_without_audio": 1}
    assert report["duplicates"] == {"groups": 1, "largest": 3}
    assert report["summary"]["video_seconds"] == 10.0


def test_files_changed_since_the_analysis_are_a_problem():
    freshness = {"present": True, "complete": False, "files": {"total": 3, "analyzed": 1, "new_or_changed": 2, "removed": 1}}
    report = build_report(document([file_entry("a.jpg")], [candidate("a.jpg")]), freshness)
    assert codes(report)["analysis_stale"]["count"] == 3


def test_an_older_document_is_reported_with_what_it_has_and_says_it_does_not_know_the_rest():
    old = {"version": 2, "generated_at": "x", "counts": {}, "ai": {"used": False, "coverage": None},
           "files": [{"path": "a.jpg", "type": "photo", "size": 1, "mtime_ns": 1, "readable": True, "duration": None,
                      "has_audio": False}],
           "candidates": [{**candidate("a.jpg"), "ai_status": None}]}
    for key in ("audio", "audio_interesting"):
        old.pop(key, None)
    report = build_report(old)
    assert report["recorded"] is False and codes(report)["not_recorded"]["severity"] == "info"
    assert report["timing"]["recorded"] is False and report["timing"]["files_from_cache"] is None
    assert report["ai"]["outcomes"] is None
    assert report["files"][0]["width"] is None


@pytest.mark.parametrize("path", ["a.jpg", "dir/b.mp4"])
def test_a_file_is_named_by_its_relative_path_and_its_opaque_media_id(path):
    report = build_report(document([file_entry(path)], [candidate(path)]))
    assert report["files"][0]["media"] == file_id(path)

import assert from "node:assert/strict";
import { test } from "node:test";
import type { AiCoverage, ReportFile } from "../src/api/types";
import { duration, fileProblems, lastRunGotNothing, needsAttention, share, sortedProblems } from "../src/lib/report";
import { clone, report } from "./fixtures";

const file = (changes: Partial<ReportFile> = {}): ReportFile => ({ ...clone(report.files[0]!), ...changes });

test("problems come in the order errors, warnings, notes, and keep the server's order inside each", () => {
  const sorted = sortedProblems([
    { code: "a", severity: "info", count: 1, files: [] }, { code: "b", severity: "error", count: 1, files: [] },
    { code: "c", severity: "warning", count: 1, files: [] }, { code: "d", severity: "error", count: 1, files: [] },
  ]);
  assert.deepEqual(sorted.map((problem) => problem.code), ["b", "d", "c", "a"]);
});

test("a clean file has no problem; each way of going wrong has its code", () => {
  assert.deepEqual(fileProblems(file({ issue: null, candidates: 2, eligible: 1, ai: { analyzed: 1 }, date_source: "exif" })), []);
  assert.deepEqual(fileProblems(file({ readable: false, candidates: 0, eligible: 0, issue: { path: "a", code: "metadata_unreadable", message: "x" } })), ["metadata_unreadable"]);
  assert.deepEqual(fileProblems(file({ candidates: 0, eligible: 0, issue: null })), ["no_candidates"]);
  assert.deepEqual(fileProblems(file({ candidates: 2, eligible: 0, discarded: { duplicate: 2 }, ai: {} })), ["all_duplicates"]);
  assert.deepEqual(fileProblems(file({ candidates: 2, eligible: 0, discarded: { duplicate: 1, mostly_black: 1 }, ai: {} })), ["all_discarded"]);
  assert.deepEqual(fileProblems(file({ candidates: 2, eligible: 2, ai: { model_timeout: 1, model_failed: 1, skipped_budget: 1, analyzed: 0 } })), ["ai_model_timeout", "ai_model_failed", "ai_skipped_budget"]);
  assert.deepEqual(fileProblems(file({ candidates: 1, eligible: 1, ai: {}, date_source: "mtime" })), ["date_from_mtime"]);
});

test("a file needs attention for an error or a warning, not for a note", () => {
  const withProblems = { ...clone(report), problems: [
    { code: "ai_not_offered", severity: "info" as const, count: 1, files: [] },
    { code: "ai_model_failed", severity: "warning" as const, count: 1, files: [] },
  ] };
  assert.equal(needsAttention(file({ candidates: 1, eligible: 1, ai: { not_offered: 1 } }), withProblems), false);
  assert.equal(needsAttention(file({ candidates: 1, eligible: 1, ai: { model_failed: 1 } }), withProblems), true);
});

test("a run whose model failed got nothing when every answer came from the cache", () => {
  const coverage = (analyzed: number, from_cache: number) => ({ analyzed, from_cache }) as AiCoverage;
  assert.equal(lastRunGotNothing({ used: true, coverage: coverage(5, 5), outcomes: { cached: 5, model_timeout: 3 } }), true);
  assert.equal(lastRunGotNothing({ used: false, coverage: coverage(0, 0), outcomes: { model_failed: 3 } }), true);
  assert.equal(lastRunGotNothing({ used: true, coverage: coverage(6, 5), outcomes: { analyzed: 1, cached: 5, model_timeout: 3 } }), false);
  assert.equal(lastRunGotNothing({ used: true, coverage: coverage(5, 5), outcomes: { cached: 5, not_offered: 9 } }), false, "nothing failed");
  assert.equal(lastRunGotNothing({ used: false, coverage: null, outcomes: null }), false);
});

test("the share of a phase and the way a duration is written", () => {
  assert.equal(share(5, 20), 0.25);
  assert.equal(share(30, 20), 1);
  assert.equal(share(5, null), 0);
  assert.equal(duration(12.4), "12 s");
  assert.equal(duration(185), "3 min 05 s");
  assert.equal(duration(3725), "1 h 02 min");
});

// The report of the analysis (section 6 of UI-SPEC.md): what the screen derives from the server's answer.
import type { AnalysisReport, ProblemSeverity, ReportFile, ReportProblem } from "../api/types";

const SEVERITY_ORDER: Record<ProblemSeverity, number> = { error: 0, warning: 1, info: 2 };

/** The outcome of an AI frame -> the code of the problem it raises (an answered frame raises none). */
const AI_PROBLEM_OF: Record<string, string> = {
  frame_failed: "ai_frame_failed", model_timeout: "ai_model_timeout", model_failed: "ai_model_failed",
  skipped_budget: "ai_skipped_budget", skipped_after_failures: "ai_skipped_after_failures", unavailable: "ai_unavailable",
  not_offered: "ai_not_offered",
};

/** Errors first, then warnings, then what only informs; the server's order inside each group. */
export const sortedProblems = (problems: readonly ReportProblem[]): ReportProblem[] =>
  [...problems].sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]);

/** The codes of the problems a file has, from its own row (the lists of the problems name only the first files). */
export function fileProblems(file: ReportFile): string[] {
  const codes: string[] = [];
  if (file.issue) codes.push(file.issue.code);
  else if (file.readable && file.candidates === 0) codes.push("no_candidates");
  if (file.candidates > 0 && file.eligible === 0) {
    codes.push(Object.keys(file.discarded).every((reason) => reason === "duplicate") ? "all_duplicates" : "all_discarded");
  }
  for (const outcome of Object.keys(file.ai)) if (AI_PROBLEM_OF[outcome]) codes.push(AI_PROBLEM_OF[outcome]);
  if (file.date_source === "mtime") codes.push("date_from_mtime");
  return codes;
}

/** Whether a file is worth a look: it has a problem that is an error or a warning, not only a note. */
export function needsAttention(file: ReportFile, report: AnalysisReport): boolean {
  const severity = new Map(report.problems.map((problem) => [problem.code, problem.severity]));
  return fileProblems(file).some((code) => (severity.get(code) ?? "info") !== "info");
}

/** The model failed and the last run got no new answer: with the same settings the next one would likely end the same way. */
export function lastRunGotNothing({ coverage, outcomes }: AnalysisReport["ai"]): boolean {
  const failures = (outcomes?.model_timeout ?? 0) + (outcomes?.model_failed ?? 0);
  return coverage !== null && failures > 0 && coverage.analyzed === coverage.from_cache;
}

/** Share of a phase in the total, 0 to 1. */
export const share = (seconds: number, total: number | null): number => (total && total > 0 ? Math.min(1, seconds / total) : 0);

/** Seconds as "1 h 02 min", "3 min 05 s" or "12 s". */
export function duration(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = whole % 60;
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, "0")} min`;
  if (minutes > 0) return `${minutes} min ${String(rest).padStart(2, "0")} s`;
  return `${rest} s`;
}

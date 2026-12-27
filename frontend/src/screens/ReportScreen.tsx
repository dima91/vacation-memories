// The report of the analysis (section 6 of UI-SPEC.md): what happened to every file, how long it took, and for every
// problem what it means and what to do. It comes after the analysis, before the editor, and the top bar of the editor
// opens it again. Everything is read from `GET /projects/{p}/report`; nothing is analyzed again.
import { useEffect, useState, type ReactNode } from "react";
import { ApiFailure, api, urls } from "../api/client";
import type { AnalysisReport, ProjectState, ReportFile, ReportProblem } from "../api/types";
import { AlertIcon, CheckIcon } from "../components/icons";
import { ErrorNotice, Spinner } from "../components/ui";
import { useI18n, type MessageKey } from "../i18n";
import { isRunning } from "../lib/render";
import { duration, fileProblems, lastRunGotNothing, needsAttention, share, sortedProblems } from "../lib/report";
import { AiChoiceDialog, RegenerateDialog } from "./SettingsScreen";

const FILES_PAGE = 100;
const STOP_POLL_MS = 500;
const STOP_POLLS = 40; // 20 s: an orderly stop takes about 5 s
/** Phases and AI outcomes whose texts exist; anything the server adds later shows its own name. */
const text = (i18n: ReturnType<typeof useI18n>, key: string, fallback: string): string =>
  (i18n.has(key) ? i18n.t(key as MessageKey) : fallback);

interface ScreenProps {
  project: ProjectState;
  onOpenEditor: () => void;
  onSettings: () => void;
  /** The analysis is running, with or without a new plan after it. */
  onStarted: () => void;
}

export function ReportScreen({ project, onOpenEditor, onSettings, onStarted }: ScreenProps) {
  const { t } = useI18n();
  const projectId = project.id;
  const [report, setReport] = useState<AnalysisReport | "absent" | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let alive = true;
    api.report(projectId).then((answer) => { if (alive) setReport(answer.present ? answer : "absent"); }, (failure) => { if (alive) setError(failure); });
    return () => { alive = false; };
  }, [projectId]);

  if (error) {
    return (
      <main className="screen" id="content">
        <ErrorNotice error={error} />
        <div className="actions"><button type="button" className="btn" onClick={onOpenEditor}>{t("report.open")}</button></div>
      </main>
    );
  }
  if (report === null) return <main className="screen" id="content"><Spinner label={t("report.loading")} /></main>;
  if (report === "absent") {
    return (
      <main className="screen" id="content">
        <p className="notice notice--info" role="status">{t("report.absent")}</p>
        <div className="actions"><button type="button" className="btn" onClick={onOpenEditor}>{t("report.open")}</button></div>
      </main>
    );
  }
  return <ReportView projectId={projectId} report={report} onOpenEditor={onOpenEditor}
    retry={project.analysis.problems.length > 0 || completedAlone(project)
      ? <RetryAnalysis project={project} ai={report.ai} onSettings={onSettings} onStarted={onStarted} /> : null} />;
}

/** The last job completed the analysis and left the plan as it was: the plan does not know the new results. */
const completedAlone = (project: ProjectState): boolean => project.job?.type === "analysis" && project.job.state === "done";

/** The preview that started by itself holds the only job: it is stopped (it can be made again from the editor). */
async function stopPreview(projectId: string): Promise<void> {
  let { job } = await api.status(projectId);
  if (job?.type !== "preview" || !isRunning(job)) return;
  await api.cancel(projectId);
  for (let polls = 0; isRunning(job) && polls < STOP_POLLS; polls += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, STOP_POLL_MS));
    ({ job } = await api.status(projectId));
  }
}

/** The way out of the problems a new run may solve: the missing part of the analysis, a new plan, or the settings first. */
export function RetryAnalysis({ project, ai, onSettings, onStarted }: { project: ProjectState; ai: AnalysisReport["ai"]; onSettings: () => void; onStarted: () => void }) {
  const { t } = useI18n();
  const [error, setError] = useState<unknown>(null);
  const [working, setWorking] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [choice, setChoice] = useState<string | null>(null);
  const [aiOff, setAiOff] = useState(false);
  const troubled = project.analysis.problems.length > 0;
  // After an analysis with the AI, "automatic" must not fall back without it: the answers in the cache would be ignored.
  const withAi = ai.coverage !== null && project.settings.ai !== false ? true : undefined;

  const start = async (type: "plan" | "analysis", useAi: boolean | undefined) => {
    setWorking(true);
    setError(null);
    setConfirming(false);
    setChoice(null);
    setAiOff(false);
    try {
      await stopPreview(project.id);
      await api.startAnalysis(project.id, type, useAi);
      onStarted();
    } catch (failure) {
      if (!(failure instanceof ApiFailure) || failure.code !== "ai_unavailable") setError(failure);
      // Going on without the AI would take its answers out of the report: only a new plan offers it.
      else if (type === "analysis") setAiOff(true);
      else setChoice(String(failure.details.reason ?? ""));
    } finally {
      setWorking(false);
    }
  };

  return (
    <>
      <div className={`notice notice--${troubled ? "warn" : "info"}`}>
        {troubled ? <AlertIcon /> : null}
        <div>
          {completedAlone(project) ? <p>{t("report.retry.completed")}</p> : null}
          {troubled ? <p>{t("report.retry.body")}</p> : null}
          {troubled && lastRunGotNothing(ai) ? <p><strong>{t("report.retry.nothingNew")}</strong></p> : null}
          <div className="actions actions--tight">
            {troubled ? <button type="button" className="btn btn--primary" disabled={working || project.busy} onClick={() => void start("analysis", withAi)}>{t("report.retry.complete")}</button> : null}
            <button type="button" className="btn" disabled={working || project.busy} onClick={() => setConfirming(true)}>{t("regenerate.button")}</button>
            <button type="button" className="btn" onClick={onSettings}>{t("top.settings")}</button>
          </div>
        </div>
      </div>
      <ErrorNotice error={error} />
      {aiOff ? <p className="notice notice--warn" role="alert">{t("report.retry.aiOff")}</p> : null}
      {working ? <p className="loading" role="status">{t("progress.starting")}</p> : null}
      {confirming ? <RegenerateDialog edited={project.plan.edited} working={working} onConfirm={() => void start("plan", withAi)} onCancel={() => setConfirming(false)} /> : null}
      {choice !== null ? <AiChoiceDialog reason={choice} onWait={() => void start("plan", withAi)} onWithout={() => void start("plan", false)} /> : null}
    </>
  );
}

export function ReportView({ projectId, report, onOpenEditor, retry }: { projectId: string; report: AnalysisReport; onOpenEditor: () => void; retry?: ReactNode }) {
  const i18n = useI18n();
  const { t, format } = i18n;
  const total = report.timing.total_seconds;
  return (
    <main className="screen report" id="content">
      <header className="report__head">
        <div>
          <h1>{t("report.title")}</h1>
          {report.generated_at ? <p className="screen__intro">{t("report.generated", { date: format.dateTime(report.generated_at) })}</p> : null}
        </div>
        <button type="button" className="btn btn--primary" onClick={onOpenEditor}>{t("report.open")}</button>
      </header>

      <section aria-labelledby="report-summary">
        <h2 id="report-summary">{t("report.summary")}</h2>
        <dl className="cards">
          <Card label={t("report.sum.files")} value={t("report.sum.filesValue", { photos: format.number(report.summary.photos), videos: format.number(report.summary.videos) })} />
          <Card label={t("report.sum.readable")} warn={report.summary.unreadable > 0}
            value={t("report.sum.readableValue", { readable: format.number(report.summary.readable), files: format.number(report.summary.files) })} />
          <Card label={t("report.sum.candidates")}
            value={t("report.sum.candidatesValue", { eligible: format.number(report.summary.eligible), total: format.number(report.summary.candidates) })} />
          <Card label={t("report.sum.time")} value={total === null ? t("report.sum.timeUnknown") : duration(total)} />
          <Card label={t("report.sum.video")} value={duration(report.summary.video_seconds)} />
          <Card label={t("report.sum.size")} value={format.bytes(report.summary.size_bytes)} />
        </dl>
      </section>

      <ProblemsSection projectId={projectId} problems={report.problems} retry={retry} />
      <TimeSection report={report} />
      <DiscardsSection report={report} />
      <QualitySection projectId={projectId} report={report} />
      <AiSection report={report} />
      <section aria-labelledby="report-audio">
        <h2 id="report-audio">{t("report.audio.title")}</h2>
        <p>{report.audio.analyzed ? t("report.audio.analyzed", { n: report.audio.interesting }) : t("report.audio.notAnalyzed")}</p>
        {report.audio.videos_without_audio > 0 ? <p>{t("report.audio.mute", { n: report.audio.videos_without_audio })}</p> : null}
      </section>
      <DatesSection report={report} />
      <FormatsSection report={report} />
      <FilesSection projectId={projectId} report={report} />
    </main>
  );
}

function Card({ label, value, warn = false }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className={`card${warn ? " card--warn" : ""}`}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

/** A small preview that goes away when the server has none (a file that could not be read). */
function Thumb({ projectId, media }: { projectId: string; media: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <span className="report-thumb report-thumb--none" aria-hidden="true" />;
  return <img className="report-thumb" alt="" loading="lazy" draggable={false} src={urls.thumb(projectId, media)} onError={() => setFailed(true)} />;
}

function ProblemsSection({ projectId, problems, retry }: { projectId: string; problems: readonly ReportProblem[]; retry?: ReactNode }) {
  const i18n = useI18n();
  const { t } = i18n;
  const known = (code: string, part: string, fallback: string) => text(i18n, `report.problem.${code}.${part}`, fallback);
  return (
    <section aria-labelledby="report-problems">
      <h2 id="report-problems">{t("report.problems.title")}</h2>
      {retry}
      {problems.length === 0 ? (
        <p className="notice notice--ok" role="status"><CheckIcon />{t("report.problems.none")}</p>
      ) : (
        <>
          <p className="screen__intro">{t("report.problems.intro")}</p>
          <ul className="problems">
            {sortedProblems(problems).map((problem) => (
              <li key={problem.code} className={`problem problem--${problem.severity}`}>
                <h3>
                  <AlertIcon />
                  <span className="problem__severity">{t(`report.severity.${problem.severity}` as MessageKey)}</span>
                  {known(problem.code, "title", problem.code)}
                  {problem.count > 0 ? <span className="problem__count">{problem.count}</span> : null}
                </h3>
                <p><strong>{t("report.problem.what")}:</strong> {known(problem.code, "what", "")}</p>
                <p><strong>{t("report.problem.todo")}:</strong> {known(problem.code, "todo", "")}</p>
                {problem.files.length > 0 ? (
                  <details>
                    <summary>{t("report.problems.files", { n: problem.files.length })}</summary>
                    <ul className="problem__files">
                      {problem.files.map((file) => (
                        <li key={file.path}>
                          <Thumb projectId={projectId} media={file.media} />
                          <span className="mono">{file.path}</span>
                          {file.message ? <span className="problem__message">{file.message}</span> : null}
                        </li>
                      ))}
                    </ul>
                    {problem.count > problem.files.length ? <p className="help">{t("report.problems.more", { n: problem.count - problem.files.length })}</p> : null}
                  </details>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function TimeSection({ report }: { report: AnalysisReport }) {
  const i18n = useI18n();
  const { t } = i18n;
  const { timing } = report;
  return (
    <section aria-labelledby="report-time">
      <h2 id="report-time">{t("report.time.title")}</h2>
      {!timing.recorded ? <p>{t("report.time.notRecorded")}</p> : (
        <>
          <table className="table">
            <tbody>
              {timing.phases.map((phase) => (
                <tr key={phase.phase}>
                  <th scope="row">{text(i18n, `report.time.phase.${phase.phase}`, phase.phase)}</th>
                  <td className="num">{duration(phase.seconds)}</td>
                  <td className="table__bar"><span className="meter" style={{ width: `${share(phase.seconds, timing.total_seconds) * 100}%` }} aria-hidden="true" /></td>
                </tr>
              ))}
              {timing.total_seconds !== null ? (
                <tr className="table__total"><th scope="row">{t("report.time.total")}</th><td className="num">{duration(timing.total_seconds)}</td><td /></tr>
              ) : null}
            </tbody>
          </table>
          {timing.files_from_cache !== null && timing.files_analyzed_now !== null
            ? <p className="help">{t("report.time.cache", { cached: timing.files_from_cache, fresh: timing.files_analyzed_now })}</p> : null}
        </>
      )}
    </section>
  );
}

function DiscardsSection({ report }: { report: AnalysisReport }) {
  const i18n = useI18n();
  const { t } = i18n;
  return (
    <section aria-labelledby="report-discards">
      <h2 id="report-discards">{t("report.discards.title")}</h2>
      {report.discards.length === 0 ? <p>{t("report.discards.none")}</p> : (
        <ul className="plain">
          {report.discards.map((entry) => (
            <li key={entry.reason}><span className="num">{entry.count}</span> {text(i18n, `report.reason.${entry.reason}`, entry.reason)}</li>
          ))}
        </ul>
      )}
      {report.duplicates.groups > 0 ? <p className="help">{t("report.duplicates", { groups: report.duplicates.groups, largest: report.duplicates.largest })}</p> : null}
    </section>
  );
}

/** Bars with a label for assistive technology that lists the values (a chart is not read bar by bar). */
function Bars({ values, label }: { values: readonly number[]; label: string }) {
  const highest = Math.max(1, ...values);
  return (
    <div className="bars" role="img" aria-label={label}>
      {values.map((value, index) => <span key={index} className="bars__bar" style={{ height: `${(value / highest) * 100}%` }} title={String(value)} />)}
    </div>
  );
}

function QualitySection({ projectId, report }: { projectId: string; report: AnalysisReport }) {
  const { t, format } = useI18n();
  const { histogram, worst } = report.quality;
  return (
    <section aria-labelledby="report-quality">
      <h2 id="report-quality">{t("report.quality.title")}</h2>
      <Bars values={histogram} label={t("report.quality.histogram", { values: histogram.join(", ") })} />
      <p className="help">{t("report.quality.histogramHelp")}</p>
      {worst.length > 0 ? (
        <>
          <h3>{t("report.quality.worst")}</h3>
          <ul className="problem__files">
            {worst.map((file) => (
              <li key={file.path}><Thumb projectId={projectId} media={file.media} /><span className="mono">{file.path}</span><span className="num">{format.score(file.technical_mean)}</span></li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function AiSection({ report }: { report: AnalysisReport }) {
  const i18n = useI18n();
  const { t, format } = i18n;
  const { coverage, outcomes } = report.ai;
  return (
    <section aria-labelledby="report-ai">
      <h2 id="report-ai">{t("report.ai.title")}</h2>
      {!report.ai.used && !coverage ? <p>{t("report.ai.off")}</p> : null}
      {coverage ? (
        <dl className="report-facts">
          <div><dt>{t("report.ai.model")}</dt><dd className="mono">{coverage.model}</dd></div>
          <div><dt>{t("report.ai.mode")}</dt><dd>{text(i18n, `report.ai.mode.${coverage.mode}`, coverage.mode)}</dd></div>
          {coverage.seconds_per_frame !== null ? <div><dt>{t("report.ai.speed")}</dt><dd>{format.seconds(coverage.seconds_per_frame)}</dd></div> : null}
          <div><dt>{t("report.ai.placement")}</dt><dd>{text(i18n, `report.ai.placement.${coverage.placement}`, coverage.placement)}</dd></div>
        </dl>
      ) : null}
      {outcomes === null ? <p className="help">{t("report.ai.noOutcomes")}</p> : (
        Object.keys(outcomes).length > 0 ? (
          <>
            <h3>{t("report.ai.outcomes")}</h3>
            <ul className="plain">
              {Object.entries(outcomes).map(([outcome, count]) => (
                <li key={outcome}><span className="num">{count}</span> {text(i18n, `report.ai.status.${outcome}`, outcome)}</li>
              ))}
            </ul>
          </>
        ) : null
      )}
    </section>
  );
}

function DatesSection({ report }: { report: AnalysisReport }) {
  const { t, format } = useI18n();
  const { dates } = report;
  return (
    <section aria-labelledby="report-dates">
      <h2 id="report-dates">{t("report.dates.title")}</h2>
      {dates.first && dates.last ? (
        <>
          <p>{t("report.dates.range", { first: format.date(dates.first), last: format.date(dates.last), n: dates.days })}</p>
          <Bars values={dates.per_day.map((entry) => entry.candidates)}
            label={t("report.dates.chart", { values: dates.per_day.map((entry) => `${entry.day}: ${entry.candidates}`).join("; ") })} />
          <p className="help">{t("report.dates.help")}</p>
        </>
      ) : <p>{t("report.dates.none")}</p>}
      {dates.from_mtime > 0 ? <p>{t("report.dates.mtime", { n: dates.from_mtime })}</p> : null}
    </section>
  );
}

function FormatsSection({ report }: { report: AnalysisReport }) {
  const { t } = useI18n();
  const { formats } = report;
  const lines = [
    formats.low_resolution > 0 ? t("report.formats.low", { n: formats.low_resolution }) : null,
    formats.variable_frame_rate > 0 ? t("report.formats.vfr", { n: formats.variable_frame_rate }) : null,
    formats.rotated > 0 ? t("report.formats.rotated", { n: formats.rotated }) : null,
  ].filter((line): line is string => line !== null);
  return (
    <section aria-labelledby="report-formats">
      <h2 id="report-formats">{t("report.formats.title")}</h2>
      {lines.length === 0 ? <p>{t("report.formats.none")}</p> : lines.map((line) => <p key={line}>{line}</p>)}
    </section>
  );
}

function outcomeOf(i18n: ReturnType<typeof useI18n>, file: ReportFile): string {
  const codes = fileProblems(file);
  if (codes.length === 0) return i18n.t("report.files.ok");
  return codes.map((code) => text(i18n, `report.problem.${code}.title`, code)).join(" · ");
}

function FilesSection({ projectId, report }: { projectId: string; report: AnalysisReport }) {
  const i18n = useI18n();
  const { t, format } = i18n;
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [shown, setShown] = useState(FILES_PAGE);
  const files = onlyProblems ? report.files.filter((file) => needsAttention(file, report)) : report.files;
  const visible = files.slice(0, shown);
  return (
    <section aria-labelledby="report-files">
      <h2 id="report-files">{t("report.files.title")}</h2>
      <label className="check">
        <input type="checkbox" checked={onlyProblems} onChange={(event) => { setOnlyProblems(event.target.checked); setShown(FILES_PAGE); }} />
        {t("report.files.onlyProblems")}
      </label>
      {files.length === 0 ? <p>{t("report.files.empty")}</p> : (
        <div className="table-wrap">
          <table className="table table--files">
            <thead>
              <tr>
                <th scope="col">{t("report.files.col.thumb")}</th>
                <th scope="col">{t("report.files.col.file")}</th>
                <th scope="col">{t("report.files.col.outcome")}</th>
                <th scope="col">{t("report.files.col.moments")}</th>
                <th scope="col">{t("report.files.col.quality")}</th>
                <th scope="col">{t("report.files.col.ai")}</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((file) => (
                <tr key={file.path} className={needsAttention(file, report) ? "is-problem" : undefined}>
                  <td><Thumb projectId={projectId} media={file.media} /></td>
                  <td>
                    <span className="mono">{file.path}</span>
                    <span className="help"> {file.type === "photo" ? t("report.files.photo") : t("report.files.video")}{file.cached ? ` · ${t("report.files.cached")}` : ""}</span>
                  </td>
                  <td>{outcomeOf(i18n, file)}</td>
                  <td className="num">{file.candidates > 0 ? `${file.eligible}/${file.candidates}` : "–"}</td>
                  <td className="num">{format.score(file.technical_mean)}</td>
                  <td>{Object.entries(file.ai).map(([outcome, count]) => `${count} ${text(i18n, `report.ai.status.${outcome}`, outcome).toLowerCase()}`).join(", ") || "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {files.length > shown ? (
        <div className="actions"><button type="button" className="btn" onClick={() => setShown((current) => current + FILES_PAGE)}>{t("report.files.showMore", { n: Math.min(FILES_PAGE, files.length - shown) })}</button></div>
      ) : null}
    </section>
  );
}

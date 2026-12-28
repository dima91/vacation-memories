import assert from "node:assert/strict";
import { test } from "node:test";
import { projectFromHash } from "../src/App";
import { ApiFailure, failureFrom, urls } from "../src/api/client";
import { chooseView } from "../src/screens/ProjectScreen";
import { aiChoiceBody } from "../src/screens/SettingsScreen";
import { canUndoSession, sessionReducer, shown, startSession } from "../src/lib/session";
import { gestureStart } from "../src/lib/history";
import { setMomentEdge } from "../src/lib/planEdit";
import { disableSound, enableSound, setSoundEdge, setSoundFade } from "../src/lib/soundEdit";
import type { Plan } from "../src/api/types";
import { clone, planDocument, projectNew, projectPlanned } from "./fixtures";

test("the project is in the address", () => {
  assert.equal(projectFromHash("#/p/vacation-1b24e0c1"), "vacation-1b24e0c1");
  assert.equal(projectFromHash(""), null);
  assert.equal(projectFromHash("#/p/../etc"), null);
  assert.equal(projectFromHash("#/other"), null);
});

test("the flow: settings without a plan, progress while the analysis runs, the editor otherwise", () => {
  assert.equal(chooseView(projectNew), "settings");
  assert.equal(chooseView(projectPlanned), "editor");
  const running = clone(projectNew);
  running.job = { id: "j", type: "plan", name: null, state: "running", started_at: "now", finished_at: null, exit: null, plan_revision: null };
  assert.equal(chooseView(running), "progress");
  const stopping = clone(running);
  stopping.job!.state = "stopping";
  assert.equal(chooseView(stopping), "progress");
  const completing = clone(projectPlanned);
  completing.job = { ...running.job!, type: "analysis" };
  assert.equal(chooseView(completing), "progress", "an analysis that keeps the plan has its progress too");
  const preview = clone(projectPlanned);
  preview.job = { ...running.job!, type: "preview" };
  assert.equal(chooseView(preview), "editor", "a preview or an export does not take the editor away");
  const finished = clone(running);
  finished.job!.state = "failed";
  assert.equal(chooseView(finished), "settings");
});

test("an error of the API keeps its code, field and details", () => {
  const failure = failureFrom(409, { error: { code: "ai_unavailable", message: "no Ollama", reason: "model_missing", model: "m" } });
  assert.ok(failure instanceof ApiFailure);
  assert.deepEqual([failure.status, failure.code, failure.message, failure.field], [409, "ai_unavailable", "no Ollama", null]);
  assert.deepEqual(failure.details, { reason: "model_missing", model: "m" });
  assert.equal(failureFrom(400, { error: { code: "invalid_settings", message: "bad", field: "duration" } }).field, "duration");
  assert.equal(failureFrom(502, "<html>bad gateway</html>").code, "unknown");
});

test("media are named by opaque ids in the URLs, never by file names", () => {
  assert.equal(urls.thumb("p-1", "0123456789abcdef"), "/api/projects/p-1/thumb/0123456789abcdef");
  assert.equal(urls.thumb("p-1", "0123456789abcdef", 3.5), "/api/projects/p-1/thumb/0123456789abcdef?t=3.5");
  assert.equal(urls.clip("p-1", "fedcba9876543210"), "/api/projects/p-1/clip/fedcba9876543210");
  assert.equal(urls.video("p-1", "memories_preview"), "/api/projects/p-1/video/memories_preview");
  assert.equal(urls.video("p-1", "memories_preview", "2026-12-23T18:54:42+00:00"), "/api/projects/p-1/video/memories_preview?v=2026-12-23T18%3A54%3A42%2B00%3A00");
});

test("the notice about the AI says what is missing", () => {
  assert.equal(aiChoiceBody("model_missing"), "ai.choice.model_missing");
  assert.equal(aiChoiceBody("ollama_unreachable"), "ai.choice.unreachable");
  assert.equal(aiChoiceBody(""), "ai.choice.body");
});

test("silencing a clip is one step of the history, and undo brings its sound back", () => {
  const moment = planDocument.plan.elements.find((element) => element.type === "video")!;
  const heard = enableSound(planDocument.plan, moment.id);
  const start = startSession({ ...planDocument, plan: heard });
  const silenced = sessionReducer(start, { type: "edit", plan: disableSound(heard, moment.id) });
  assert.equal(shown(silenced).plan.elements.find((element) => element.id === moment.id)?.audio, undefined);
  assert.ok(canUndoSession(silenced));
  const back = sessionReducer(silenced, { type: "undo" });
  assert.deepEqual(shown(back).plan, heard);
  assert.ok(!canUndoSession(back), "one step");
});

/** One gesture as the editor runs it: every step is built from the plan the gesture found, and a save may answer in between. */
function gesture(plan: Plan, steps: ((start: Plan) => Plan)[]) {
  let session = startSession({ ...planDocument, plan });
  for (const build of steps) {
    const start = gestureStart(session.history, "drag") ?? shown(session).plan;
    session = sessionReducer(session, { type: "edit", plan: build(start), group: "drag" });
    session = sessionReducer(sessionReducer(session, { type: "sending" }), { type: "saved", version: session.version, document: shown(session) });
  }
  return sessionReducer(session, { type: "seal" });
}

test("a trim dragged past the sound and back keeps the sound and the effects, and is one step", () => {
  const found = planDocument.plan.elements.find((element) => element.type === "video" && element.effects.length > 0)!;
  const moment = { ...found, start: Math.round(found.start! * 10) / 10, end: Math.round(found.start! * 10) / 10 + found.duration }; // on the grid of a tenth
  const plan = { ...planDocument.plan, elements: planDocument.plan.elements.map((element) => (element.id === moment.id ? moment : element)) };
  const from = moment.start;
  const heard = enableSound(plan, moment.id);
  const trims = { start: { min: 0, max: moment.end! }, end: { min: 0, max: moment.end! }, minLength: 0.2 };
  const trim = (value: number) => (start: Plan) => setMomentEdge(start, moment.id, "start", value, trims, 0.2);
  const past = from + (moment.end! - from) - 0.3; // 0.3 s of sound are left, under the minimum
  const find = (plan: Plan) => plan.elements.find((element) => element.id === moment.id)!;
  assert.equal(find(shown(gesture(heard, [trim(past)])).plan).audio, undefined, "while it is past, the sound is gone");
  const session = gesture(heard, [trim(past), trim(from)]);
  assert.deepEqual(find(shown(session).plan).audio, find(heard).audio);
  assert.deepEqual(find(shown(session).plan).effects, moment.effects);
  assert.ok(!canUndoSession(session), "back where it started: no step left");
});

test("a sound edge dragged in and out again gives the fades back", () => {
  const moment = planDocument.plan.elements.find((element) => element.type === "video")!;
  const limits = planDocument.limits.audio;
  const faded = setSoundFade(setSoundFade(enableSound(planDocument.plan, moment.id), moment.id, "in", 1), moment.id, "out", 1);
  const edge = (value: number) => (start: Plan) => setSoundEdge(start, moment.id, "end", value, limits);
  const session = gesture(faded, [edge(moment.start! + 0.5), edge(moment.end!)]);
  const audio = shown(session).plan.elements.find((element) => element.id === moment.id)!.audio!;
  assert.deepEqual([audio.end, audio.fade_in, audio.fade_out], [moment.end, 1, 1]);
});

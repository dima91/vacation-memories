import assert from "node:assert/strict";
import { test } from "node:test";
import type { ClipAudio, Plan, PlanElement } from "../src/api/types";
import { mergeElements, moveElement, removeElement, setMomentEdge, type TrimBounds } from "../src/lib/planEdit";
import { disableSound, enableSound, lostSound, setSoundEdge, setSoundFade, setSoundVolume } from "../src/lib/soundEdit";
import { planDocument } from "./fixtures";
import { soundViolations } from "./rules";

const base = planDocument.plan;
const limits = planDocument.limits.audio;
const sound = (start: number, end: number, more: Partial<ClipAudio> = {}): ClipAudio => ({
  start, end, volume: 1, fade_in: 0, fade_out: 0, origin: "planner", ...more,
});
const moment = (id: string, start: number, end: number, audio?: ClipAudio, source = "trip/a.mp4"): PlanElement => ({
  id, origin: "planner", source, type: "video", start, end, duration: end - start, effects: [], ...(audio ? { audio } : {}),
});
const timeline = (...elements: PlanElement[]): Plan => ({ ...base, elements, excluded: [], music: undefined });
const soundOf = (plan: Plan, id: string) => plan.elements.find((element) => element.id === id)?.audio;
const span = (plan: Plan, id: string) => { const found = soundOf(plan, id); return found && [found.start, found.end]; };
const trims: TrimBounds = { start: { min: 0, max: 60 }, end: { min: 0, max: 60 }, minLength: 1 };

test("a trim keeps the sound on its seconds and follows an edge it reached", () => {
  const plan = timeline(moment("a", 10, 20, sound(10, 15)));
  assert.deepEqual(span(setMomentEdge(plan, "a", "start", 12, trims), "a"), [12, 15]);
  assert.deepEqual(span(setMomentEdge(plan, "a", "start", 8, trims), "a"), [8, 15], "an edge at the clip's start follows it outwards too");
  assert.deepEqual(span(setMomentEdge(plan, "a", "end", 18, trims), "a"), [10, 15], "an edge inside the clip stays on its second");
  const tail = timeline(moment("a", 10, 20, sound(15, 20)));
  assert.deepEqual(span(setMomentEdge(tail, "a", "end", 18, trims), "a"), [15, 18]);
  assert.deepEqual(span(setMomentEdge(tail, "a", "end", 24, trims), "a"), [15, 24]);
});

test("a trim that leaves less than half a second takes the sound away, and lostSound counts it", () => {
  const plan = timeline(moment("a", 10, 20, sound(10, 12)), moment("b", 0, 4, sound(0, 4), "trip/b.mp4"));
  const trimmed = setMomentEdge(plan, "a", "start", 11.7, trims);
  assert.equal(soundOf(trimmed, "a"), undefined);
  assert.equal("audio" in trimmed.elements[0]!, false, "no key at all: the clip is silent");
  assert.equal(lostSound(plan, trimmed), 1);
  assert.equal(lostSound(plan, removeElement(plan, "a")), 0, "a clip that is gone has not lost its sound");
  assert.equal(lostSound(plan, setMomentEdge(plan, "a", "start", 11, trims)), 0);
});

test("a trim keeps the sound only if it lasts the shortest length it is given, the server's", () => {
  const plan = timeline(moment("a", 10, 20, sound(10, 12)));
  assert.notEqual(soundOf(setMomentEdge(plan, "a", "start", 11.3, trims), "a"), undefined, "0.7 s are more than the default half second");
  assert.equal(soundOf(setMomentEdge(plan, "a", "start", 11.3, trims, undefined, 1), "a"), undefined);
});

test("the fades shrink when the stretch gets shorter, the fade-in first kept", () => {
  const plan = timeline(moment("a", 0, 4, sound(0, 4, { fade_in: 1.5, fade_out: 2 })));
  const trimmed = soundOf(setMomentEdge(plan, "a", "end", 3, trims), "a")!;
  assert.deepEqual([trimmed.fade_in, trimmed.fade_out], [1.5, 1.5]);
  const shortest = soundOf(setMomentEdge(plan, "a", "end", 1.2, trims), "a")!;
  assert.deepEqual([shortest.fade_in, shortest.fade_out], [1.2, 0]);
});

test("moving and removing a clip need nothing: the sound is in the element", () => {
  const plan = timeline(moment("a", 0, 4, sound(1, 3)), moment("b", 0, 4, sound(0, 4, { volume: 0.5 }), "trip/b.mp4"));
  const moved = moveElement(plan, "b", 0);
  assert.deepEqual(soundOf(moved, "a"), soundOf(plan, "a"));
  assert.deepEqual(soundOf(moved, "b"), soundOf(plan, "b"));
  assert.deepEqual(soundOf(removeElement(plan, "a"), "b"), soundOf(plan, "b"));
});

test("merging two clips with sound joins them, with the first's volume and each end's fade", () => {
  const plan = timeline(
    moment("a", 0, 4, sound(1, 4, { volume: 0.5, fade_in: 0.3, fade_out: 0.9 })),
    moment("b", 4, 10, sound(4, 9, { volume: 1.2, fade_in: 0.8, fade_out: 0.4 })),
  );
  assert.deepEqual(soundOf(mergeElements(plan, "a"), "a"), sound(1, 9, { volume: 0.5, fade_in: 0.3, fade_out: 0.4, origin: "user" }));
});

test("merging two clips of which one has sound keeps it as it was", () => {
  const first = timeline(moment("a", 0, 4, sound(1, 4, { fade_out: 0.5 })), moment("b", 4, 10));
  assert.deepEqual(soundOf(mergeElements(first, "a"), "a"), sound(1, 4, { fade_out: 0.5 }));
  const second = timeline(moment("a", 0, 4), moment("b", 4, 10, sound(5, 9)));
  assert.deepEqual(soundOf(mergeElements(second, "a"), "a"), sound(5, 9));
  assert.equal("audio" in mergeElements(timeline(moment("a", 0, 4), moment("b", 4, 10)), "a").elements[0]!, false);
});

test("enable gives the whole clip at volume 1; disable takes it away", () => {
  const plan = timeline(moment("a", 2, 8), { id: "p", origin: "planner", source: "p.jpg", type: "photo", duration: 3, effects: [] });
  const on = enableSound(plan, "a");
  assert.deepEqual(soundOf(on, "a"), sound(2, 8, { origin: "user" }));
  assert.equal(enableSound(on, "a"), on, "a clip already heard is left as it is");
  assert.equal(enableSound(plan, "p"), plan, "a photo has no sound");
  assert.equal(enableSound(plan, "nobody"), plan);
  const off = disableSound(on, "a");
  assert.equal("audio" in off.elements[0]!, false);
  assert.equal(disableSound(off, "a"), off);
});

test("an edge of the sound stays inside the clip and keeps half a second", () => {
  const plan = timeline(moment("a", 2, 8, sound(3, 6, { fade_in: 1, fade_out: 1 })));
  assert.deepEqual(span(setSoundEdge(plan, "a", "start", 4.27, limits), "a"), [4.3, 6]);
  assert.deepEqual(span(setSoundEdge(plan, "a", "start", 0, limits), "a"), [2, 6]);
  assert.deepEqual(span(setSoundEdge(plan, "a", "start", 99, limits), "a"), [5.5, 6]);
  assert.deepEqual(span(setSoundEdge(plan, "a", "end", 99, limits), "a"), [3, 8]);
  assert.deepEqual(span(setSoundEdge(plan, "a", "end", 0, limits), "a"), [3, 3.5]);
  const short = soundOf(setSoundEdge(plan, "a", "end", 4.5, limits), "a")!;
  assert.deepEqual([short.fade_in, short.fade_out, short.origin], [1, 0.5, "user"]);
  assert.equal(setSoundEdge(plan, "a", "start", 3, limits), plan, "nothing changed");
});

test("the volume is snapped to a tenth and kept within 0 and 1.5", () => {
  const plan = timeline(moment("a", 0, 4, sound(0, 4)));
  const at = (value: number) => soundOf(setSoundVolume(plan, "a", value, limits), "a")!.volume;
  assert.deepEqual([at(1.73 - 0.3), at(1.73), at(2), at(-1)], [1.4, 1.5, 1.5, 0]);
  assert.equal(soundOf(setSoundVolume(plan, "a", 0.5, limits), "a")!.origin, "user");
  assert.equal(setSoundVolume(plan, "a", 1.02, limits), plan);
});

test("a fade cannot pass the other one", () => {
  const plan = timeline(moment("a", 0, 4, sound(0, 4, { fade_out: 1.5 })));
  assert.equal(soundOf(setSoundFade(plan, "a", "in", 99), "a")!.fade_in, 2.5);
  assert.equal(soundOf(setSoundFade(plan, "a", "in", -1), "a")!.fade_in, 0);
  assert.equal(soundOf(setSoundFade(plan, "a", "out", 0.84), "a")!.fade_out, 0.8);
  assert.equal(setSoundFade(plan, "a", "out", 1.5), plan);
});

test("any sequence of sound edits and trims leaves the sound inside the rules", () => {
  let state = 777;
  const random = (size: number) => { state = (state * 1103515245 + 12345) % 2147483648; return state % size; };
  let plan = timeline(moment("a", 0, 4, sound(1, 3)), moment("b", 4, 10), moment("c", 0, 6, sound(0, 6), "trip/c.mp4"));
  for (let step = 0; step < 300; step += 1) {
    const id = ["a", "b", "c"][random(3)]!;
    const edge = random(2) ? "end" : "start";
    switch (random(7)) {
      case 0: plan = enableSound(plan, id); break;
      case 1: plan = disableSound(plan, id); break;
      case 2: plan = setSoundEdge(plan, id, edge, random(120) / 10, limits); break;
      case 3: plan = setSoundVolume(plan, id, random(25) / 10, limits); break;
      case 4: plan = setSoundFade(plan, id, random(2) ? "in" : "out", random(60) / 10); break;
      case 5: plan = moveElement(plan, id, random(4)); break;
      default: plan = setMomentEdge(plan, id, edge, random(120) / 10, trims);
    }
    assert.deepEqual(soundViolations(plan), [], `after step ${step}`);
  }
});

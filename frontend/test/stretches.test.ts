import assert from "node:assert/strict";
import { test } from "node:test";
import type { CatalogItem, CatalogVideo, Exclusion, Plan, PlanElement } from "../src/api/types";
import { bestPoint, clipElements, clipPicks, clipRange, stretchAt, stretchesOf, type Stretch } from "../src/lib/stretches";
import { catalog, planDocument } from "./fixtures";

const segment = (start: number, end: number, final: number, extra: Partial<CatalogItem> = {}): CatalogItem => ({
  ...catalog.photos[0]!, id: `segment-${start}`, source: "v.mp4", media: "ab12", status: "available", discard: null, group: null,
  score: { final, technical_score: 0.5, narrative_score: final, components: null }, start, end, ...extra,
});
const discarded: Partial<CatalogItem> = { status: "discarded", discard: { reason: "mostly_black", detail: null } };

const video = (moments: CatalogItem[]): CatalogVideo => ({ media: "ab12", source: "v.mp4", duration: 30, readable: true, has_audio: true, moments });
/** Three touching segments of a 30 s video, the last one the best. */
const base = video([segment(0, 10, 0.5), segment(10, 20, 0.6), segment(20, 30, 0.9)]);
const without = (index: number): CatalogVideo => video(base.moments.map((item, at) => (at === index ? { ...item, ...discarded } : item)));

const clip = (id: string, start: number, end: number): PlanElement => ({
  id, origin: "planner", source: "v.mp4", type: "video", start, end, duration: end - start, effects: [],
});
const excluded = (start: number, end: number): Exclusion => ({ source: "v.mp4", start, end, reason: "user" });
const plan = (elements: PlanElement[] = [], exclusions: Exclusion[] = []): Plan => ({ ...planDocument.plan, elements, excluded: exclusions });

const shape = (stretches: Stretch[]) => stretches.map((s) => [s.kind, s.start, s.end, s.clip?.id ?? null]);
/** The only stretch of the base video, with these clips. */
const whole = (...elements: PlanElement[]): Stretch => stretchesOf(base, plan(elements))[0]!;

test("touching segments are one moment", () => {
  assert.deepEqual(shape(stretchesOf(base, plan())), [["moment", 0, 30, null]]);
});

test("two clips split the moment at the end of the first", () => {
  assert.deepEqual(shape(stretchesOf(base, plan([clip("B", 22, 26), clip("A", 5, 14)]))), [["moment", 0, 14, "A"], ["moment", 14, 30, "B"]]);
});

test("a discarded segment breaks it", () => {
  assert.deepEqual(shape(stretchesOf(without(1), plan())), [["moment", 0, 10, null], ["discarded", 10, 20, null], ["moment", 20, 30, null]]);
});

test("the clip wins over grey", () => {
  assert.deepEqual(shape(stretchesOf(without(0), plan([clip("A", 7, 18)]))), [["discarded", 0, 7, null], ["moment", 7, 30, "A"]]);
});

test("a clip over a grey hole joins both sides", () => {
  assert.deepEqual(shape(stretchesOf(without(1), plan([clip("A", 8, 22)]))), [["moment", 0, 30, "A"]]);
});

test("a deletion removes only its range", () => {
  assert.deepEqual(shape(stretchesOf(base, plan([clip("B", 22, 26)], [excluded(0, 14)]))), [["moment", 14, 30, "B"]]);
});

test("a deletion of the whole video leaves nothing", () => {
  assert.deepEqual(stretchesOf(without(1), plan([], [{ source: "v.mp4", start: null, end: null, reason: "user" }])), []);
});

test("a clip over an old exclusion is shown", () => {
  assert.deepEqual(shape(stretchesOf(base, plan([clip("A", 0, 20)], [excluded(0, 20)]))), [["moment", 0, 30, "A"]]);
});

test("overlapping clips make no empty box", () => {
  for (const clips of [[clip("A", 5, 14), clip("B", 10, 20)], [clip("A", 5, 30), clip("B", 8, 30)], [clip("A", 5, 20), clip("B", 8, 12)]]) {
    const stretches = stretchesOf(base, plan(clips));
    assert.ok(stretches.length > 0);
    stretches.forEach((s, index) => {
      assert.ok(s.end > s.start, `empty stretch in ${JSON.stringify(shape(stretches))}`);
      assert.ok(index === 0 || s.start >= stretches[index - 1]!.end, `overlap in ${JSON.stringify(shape(stretches))}`);
    });
  }
});

test("no segments, nothing", () => {
  assert.deepEqual(stretchesOf(video([]), plan()), []);
});

test("the best segment of a stretch is a kept one with the highest score", () => {
  assert.equal(whole().best?.id, "segment-20");
  assert.equal(stretchesOf(without(2), plan([clip("A", 15, 25)]))[0]?.best?.id, "segment-10");
});

test("nothing goes past the end of the video, though its last segment may end a frame later", () => {
  const long = { ...video([segment(0, 10, 0.5), segment(20, 30.02, 0.9, discarded)]), duration: 30 };
  assert.deepEqual(shape(stretchesOf(long, plan())), [["moment", 0, 10, null], ["discarded", 20, 30, null]]);
  const last = { ...video([segment(20, 30.02, 0.9)]), duration: 30 };
  assert.deepEqual(shape(stretchesOf(last, plan())), [["moment", 20, 30, null]]);
});

test("a stretch holds its start and not its end", () => {
  const stretches = stretchesOf(without(1), plan());
  assert.equal(stretchAt(stretches, 10)?.kind, "discarded");
  assert.equal(stretchAt(stretches, 20)?.start, 20);
  assert.equal(stretchAt(stretches, 30), undefined);
});

test("without a point a clip goes on the best segment of the free part", () => {
  assert.equal(bestPoint(whole(), null), 25);
  const point = bestPoint(whole(clip("A", 5, 14)), 2);
  assert.ok(point > 0 && point < 5, String(point));
  assert.equal(bestPoint(whole(clip("A", 5, 14)), null), 25, "the longer free part");
});

test("a new clip is about six seconds around the point, in the free part", () => {
  assert.deepEqual(clipRange(whole(), 17), { start: 14, end: 20 });
  assert.deepEqual(clipRange(whole(), 25), { start: 22, end: 28 });
  assert.deepEqual(clipRange(whole(clip("A", 5, 14)), 20), { start: 17, end: 23 });
  assert.deepEqual(clipRange(whole(clip("A", 5, 14)), 2), { start: 0, end: 5 });
  assert.equal(clipRange(whole(clip("A", 0.5, 30)), 0.2), null, "half a second is no room");
  assert.equal(clipRange(whole(clip("A", 5, 14)), 10), null, "the point is in the clip");
  assert.deepEqual(clipRange(stretchesOf(without(1), plan())[1]!, 12), { start: 10, end: 20 });
});

test("a discarded part shorter than the shortest clip the server takes gives none", () => {
  const sliver = stretchesOf(without(2), plan([clip("A", 5, 29.5)])).find((stretch) => stretch.kind === "discarded")!;
  assert.deepEqual(shape([sliver]), [["discarded", 29.5, 30, null]]);
  assert.equal(clipRange(sliver, 29.7), null, "the save of a half second clip would be refused");
});

test("adding all the moments takes those without a clip that have room for one", () => {
  const starts = (...args: Parameters<typeof plan>) => clipPicks(stretchesOf(without(1), plan(...args))).map(({ stretch, at }) => [stretch.start, at]);
  assert.deepEqual(starts(), [[0, 5], [20, 25]]);
  assert.deepEqual(starts([clip("A", 2, 8)]), [[20, 25]]);
  assert.deepEqual(starts([clip("A", 2, 8)], [excluded(20, 29.5)]), [], "half a second is no room");
});

test("the new clips carry what their segment says, with their own ids", () => {
  const [first, , second] = stretchesOf(without(1), plan());
  const picks = [{ stretch: first!, at: 5 }, { stretch: whole(clip("A", 5, 14)), at: 10 }, { stretch: second!, at: 25 }];
  const elements = clipElements(plan(), base, picks);
  assert.deepEqual(elements.map((e) => [e.id, e.origin, e.type, e.source, e.start, e.end, e.duration]), [
    ["user-1", "user", "video", "v.mp4", 2, 8, 6],
    ["user-2", "user", "video", "v.mp4", 22, 28, 6],
  ]);
  assert.equal(elements[0]?.score, first!.best!.score);
  assert.equal(elements[1]?.score, second!.best!.score);
});

test("a clip added at a point carries what the segment under that point says, not the best of the moment", () => {
  const picks = [{ stretch: whole(), at: 3 }, { stretch: whole(), at: 9.9 }, { stretch: whole(), at: 25 }];
  const elements = picks.flatMap((pick) => clipElements(plan(), base, [pick]));
  assert.deepEqual(elements.map((element) => element.score?.final), [0.5, 0.5, 0.9]);
});

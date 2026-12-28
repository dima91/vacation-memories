// The basic editing of step U5, in a real browser: the page of the editor served by nginx, on the plan the job made from
// a synthetic vacation. The assertions look at the page and at the plan the server saved.
import { expect, test, type Locator, type Page } from "@playwright/test";
import {
  basename, clipButtons, clips, dragTo, expandPhotos, openEditor, readPlan, resetPlan, saved, saveStatus, state, writePlan, type Element,
} from "../helpers";

test.beforeEach(async ({ request }) => {
  await resetPlan(request);
});

const server = async (request: Parameters<typeof readPlan>[0]) => (await readPlan(request, state().project)).plan;
const ids = (elements: Element[]) => elements.map((element) => element.id);
const secondsText = (seconds: number) => `${seconds.toFixed(1).replace(".", ",")} s`;
const photoIndex = (elements: Element[], nth = 0) => elements.map((element, index) => (element.type === "photo" ? index : -1)).filter((index) => index >= 0)[nth]!;

async function selectClip(page: Page, index: number) {
  await clipButtons(page).nth(index).click();
  await expect(clipButtons(page).nth(index)).toHaveAttribute("aria-pressed", "true");
}

test("the editor opens on the plan: its clips, saved, with nothing to undo", async ({ page }) => {
  await openEditor(page);
  await expect(clips(page)).toHaveCount(state().plan.elements.length);
  await expect(saveStatus(page)).toHaveText("Salvato");
  await expect(page.getByRole("button", { name: "Annulla (Ctrl+Z)" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Ripeti (Ctrl+Maiusc+Z)" })).toBeDisabled();
});

test("the duration slider of a photo changes the clip, is saved, and survives a reload", async ({ page, request }) => {
  const index = photoIndex(state().plan.elements);
  await openEditor(page);
  await selectClip(page, index);
  await page.getByRole("slider", { name: "Durata della foto", exact: true }).fill("6.5");
  await expect(clipButtons(page).nth(index)).toHaveAccessibleName(new RegExp(`foto, ${secondsText(6.5)}`));
  await expect.poll(async () => (await server(request)).elements[index]?.duration).toBe(6.5);
  expect((await server(request)).elements[index]?.duration_origin).toBe("user");
  await saved(page);
  await page.reload();
  await expect(clipButtons(page).nth(index)).toHaveAccessibleName(new RegExp(`foto, ${secondsText(6.5)}`));
});

test("the arrows on a handle move the duration by a tenth, Shift by a second", async ({ page, request }) => {
  const index = photoIndex(state().plan.elements);
  const start = state().plan.elements[index]!.duration;
  await openEditor(page);
  await selectClip(page, index);
  const handle = page.getByRole("separator", { name: "Durata della foto: bordo destro" });
  await handle.focus();
  for (let press = 0; press < 3; press += 1) await page.keyboard.press("ArrowRight");
  await expect(handle).toHaveAttribute("aria-valuenow", String(Math.round((start + 0.3) * 10) / 10));
  await page.keyboard.press("Shift+ArrowRight");
  await expect(handle).toHaveAttribute("aria-valuenow", String(Math.round((start + 1.3) * 10) / 10));
  await expect.poll(async () => (await server(request)).elements[index]?.duration).toBeCloseTo(Math.round((start + 1.3) * 10) / 10, 5);
});

test("dragging the handle of a photo makes it longer, inside the limit", async ({ page, request }) => {
  const index = photoIndex(state().plan.elements);
  const start = state().plan.elements[index]!.duration;
  await openEditor(page);
  await selectClip(page, index);
  const handle = page.getByRole("separator", { name: "Durata della foto: bordo destro" });
  const box = (await handle.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 30, box.y + box.height / 2, { steps: 6 });
  await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBeGreaterThan(start + 2);
  await saved(page);
  // A gesture is one step: one undo takes it all back.
  await page.getByRole("button", { name: "Annulla (Ctrl+Z)" }).click();
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(start);
});

test("undo and redo, with the buttons and the keys", async ({ page, request }) => {
  const index = photoIndex(state().plan.elements);
  const start = state().plan.elements[index]!.duration;
  await openEditor(page);
  await selectClip(page, index);
  await page.getByRole("slider", { name: "Durata della foto", exact: true }).fill("9");
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(9);
  await page.getByRole("button", { name: "Annulla (Ctrl+Z)" }).click();
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(start);
  await expect(page.getByRole("button", { name: "Ripeti (Ctrl+Maiusc+Z)" })).toBeEnabled();
  await page.keyboard.press("Control+Shift+Z");
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(9);
  await page.keyboard.press("Control+z");
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(start);
  await page.keyboard.press("Control+y");
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(9);
});

test("Delete takes the selected clip out, and the notice brings it back", async ({ page, request }) => {
  const before = ids(state().plan.elements);
  await openEditor(page);
  await selectClip(page, 2);
  await page.keyboard.press("Delete");
  await expect(clips(page)).toHaveCount(before.length - 1);
  const notice = page.getByRole("status").filter({ hasText: "Elemento rimosso" });
  await expect(notice).toBeVisible();
  await expect.poll(async () => ids((await server(request)).elements)).toEqual(before.filter((_, index) => index !== 2));
  await notice.getByRole("button", { name: "Annulla" }).click();
  await expect(clips(page)).toHaveCount(before.length);
  await expect.poll(async () => ids((await server(request)).elements)).toEqual(before);
});

test("a photo dragged from the Media panel goes into the timeline", async ({ page, request }) => {
  const before = state().plan.elements.length;
  await openEditor(page);
  await expandPhotos(page); // every photo the analysis liked is already in the timeline: the discarded ones can still be added
  const lane = (await page.getByRole("list", { name: "Clip del video" }).boundingBox())!;
  await dragTo(page, page.locator("li.thumbcell[draggable='true']").first(), lane.x + lane.width / 2, lane.y + lane.height / 2);
  await expect(clips(page)).toHaveCount(before + 1);
  await expect.poll(async () => (await server(request)).elements.length).toBe(before + 1);
  const added = (await server(request)).elements.find((element) => !state().plan.elements.some((other) => other.id === element.id))!;
  expect(added.origin).toBe("user");
  expect(added.type).toBe("photo");
});

test("a photo added with the button of the Detail panel is selected afterwards", async ({ page, request }) => {
  const before = state().plan.elements.length;
  await openEditor(page);
  await expandPhotos(page);
  await page.locator("li.thumbcell[draggable='true'] button.thumb").first().click();
  await page.getByRole("button", { name: "Aggiungi alla timeline", exact: true }).click();
  await expect(clips(page)).toHaveCount(before + 1);
  await expect(clipButtons(page).last()).toHaveAttribute("aria-pressed", "true");
  await expect.poll(async () => (await server(request)).elements.length).toBe(before + 1);
});

test("a clip dragged along the timeline changes place", async ({ page, request }) => {
  const before = ids(state().plan.elements);
  await openEditor(page);
  const target = page.locator(".clip").nth(3);
  const box = (await target.boundingBox())!;
  await dragTo(page, page.locator(".clip").nth(0).locator(".clip__grab"), box.x + box.width - 2, box.y + box.height / 2);
  const expected = [...before.slice(1, 4), before[0]!, ...before.slice(4)];
  await expect.poll(async () => ids((await server(request)).elements)).toEqual(expected);
  await saved(page);
});

test("Alt and the arrows move the selected clip without a drag", async ({ page, request }) => {
  const before = ids(state().plan.elements);
  await openEditor(page);
  await selectClip(page, 1);
  await page.keyboard.press("Alt+ArrowRight");
  await expect.poll(async () => ids((await server(request)).elements).slice(0, 3)).toEqual([before[0], before[2], before[1]]);
  await page.keyboard.press("Alt+ArrowLeft");
  await expect.poll(async () => ids((await server(request)).elements)).toEqual(before);
});

test("a clip moved to the front keeps its own effects and the others are left alone", async ({ page, request }) => {
  const elements = state().plan.elements;
  const index = elements.findIndex((element, position) => position > 2 && element.effects.length > 0);
  test.skip(index < 0, "no clip after the third has an effect");
  await openEditor(page);
  await selectClip(page, index);
  for (let step = 0; step < index; step += 1) await page.keyboard.press("Alt+ArrowLeft");
  await expect.poll(async () => (await server(request)).elements[0]?.id).toBe(elements[index]!.id);
  expect((await server(request)).elements[0]!.effects).toEqual(elements[index]!.effects);
  expect((await server(request)).elements[1]!.effects).toEqual(elements[0]!.effects);
});

test("hiding a photo takes it out of the timeline and into the hidden ones, and undo brings it back", async ({ page, request }) => {
  const used = state().plan.elements.find((element) => element.type === "photo")!;
  await openEditor(page);
  await page.getByRole("button", { name: `Nascondi la foto ${basename(used.source)}` }).click();
  await expect(page.getByRole("status").filter({ hasText: "Foto nascosta" })).toBeVisible();
  await expect.poll(async () => (await server(request)).excluded.map((entry) => entry.source)).toEqual([used.source]);
  expect((await server(request)).elements.some((element) => element.id === used.id)).toBe(false);
  await page.keyboard.press("Control+z");
  await expect.poll(async () => (await server(request)).excluded.length).toBe(0);
  expect((await server(request)).elements.some((element) => element.id === used.id)).toBe(true);
});

test("the edges of a moment are trimmed from the bar of its video", async ({ page, request }) => {
  const moment = state().plan.elements.find((element) => element.type === "video");
  test.skip(!moment, "the plan has no video moment");
  await openEditor(page);
  await page.getByRole("tab", { name: /^Video/ }).click();
  const name = basename(moment!.source);
  const toggle = page.getByRole("button", { name: `Mostra o nascondi i momenti di ${name}` });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  const end = page.getByRole("separator", { name: `Fine del momento: ${name}` }).first();
  await end.focus();
  for (let press = 0; press < 5; press += 1) await page.keyboard.press("ArrowLeft");
  const expected = Math.max((moment!.start ?? 0) + 1, Math.round(((moment!.end ?? 0) - 0.5) * 10) / 10);
  await expect.poll(async () => (await server(request)).elements.find((element) => element.id === moment!.id)?.end).toBeCloseTo(expected, 5);
  const saved = (await server(request)).elements.find((element) => element.id === moment!.id)!;
  expect(saved.duration).toBeCloseTo((saved.end ?? 0) - (saved.start ?? 0), 5);
});

/** The video of the Detail panel is there, has its first frame and shows no error. */
async function expectPlayablePreview(page: Page) {
  const detail = page.getByRole("complementary");
  await expect(detail.locator("video")).toBeVisible();
  await expect.poll(() => detail.locator("video").evaluate((video: HTMLVideoElement) => video.readyState), { timeout: 60_000 }).toBeGreaterThanOrEqual(2);
  await expect(detail.getByRole("alert")).toHaveCount(0);
}

test("a whole video and a moment outside the timeline play in the Detail panel, like a moment in the timeline", async ({ page }) => {
  test.skip(!state().plan.elements.some((element) => element.type === "video"), "the plan has no video moment");
  await openEditor(page);
  await page.getByRole("tab", { name: /^Video/ }).click();
  await page.locator(".video__name").first().click();
  await expectPlayablePreview(page);

  const toggle = page.getByRole("button", { name: /^Mostra o nascondi i momenti di / }).first();
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  const outside = page.getByRole("group", { name: /^Momenti del video / }).getByRole("button", { name: /, (disponibile|scartato)$/ }).first();
  if (await outside.count()) {
    await outside.click({ position: { x: 10, y: 10 } }); // beside the clip, which lies over its moment
    await expectPlayablePreview(page);
  }

  await clipButtons(page).nth(state().plan.elements.findIndex((element) => element.type === "video")).click();
  await expectPlayablePreview(page);
});

/** The first video of the plan with these clips only, and the rest of the plan as it is. */
async function writeClips(request: Parameters<typeof readPlan>[0], ranges: [number, number][]) {
  const { project, plan } = state();
  const video = plan.elements.find((element) => element.type === "video")!;
  const others = plan.elements.filter((element) => element.source !== video.source);
  const made = ranges.map(([start, end], index): Element => ({
    id: `user-${901 + index}`, type: "video", source: video.source, origin: "user", start, end, duration: end - start, effects: [],
  }));
  const current = await readPlan(request, project);
  await writePlan(request, project, { ...plan, elements: [...others, ...made] }, current.revision);
  return { video, others };
}

/** Opens the bar of a video in the Videos tab. */
async function openBar(page: Page, source: string) {
  await page.getByRole("tab", { name: /^Video/ }).click();
  const name = basename(source);
  const toggle = page.getByRole("button", { name: `Mostra o nascondi i momenti di ${name}` });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  return page.getByRole("group", { name: `Momenti del video ${name}` });
}

test("deleting a dashed part takes its clip and leaves the moment next to it alone", async ({ page, request }) => {
  const { video, others } = await writeClips(request, [[1, 4], [6, 9]]); // moments: 0-4 and 4-12
  await openEditor(page);
  const bar = await openBar(page, video.source);
  const second = bar.getByRole("button", { name: /^Momento da 0:04 a .*, disponibile$/ });
  const box = (await second.boundingBox())!;
  await second.click({ position: { x: box.width * 0.9, y: 10 } }); // after its clip
  await page.getByRole("button", { name: "Elimina il momento" }).click();
  await expect(second).toHaveCount(0);
  await expect(bar.getByRole("button", { name: /^Momento da 0:00 a 0:04, disponibile$/ })).toBeVisible();
  await expect.poll(async () => ids((await server(request)).elements)).toEqual([...ids(others), "user-901"]);
  const { excluded } = await server(request);
  expect(excluded.map((entry) => [entry.source, entry.start])).toEqual([[video.source, 4]]);
  expect(excluded[0]!.end).toBeGreaterThan(11);
});

test("the Delete key deletes the selected dashed part, and undo brings it back", async ({ page, request }) => {
  const { video, others } = await writeClips(request, []);
  await openEditor(page);
  const moment = (await openBar(page, video.source)).getByRole("button", { name: /^Momento da .*, disponibile$/ });
  await moment.click();
  await page.keyboard.press("Delete");
  await expect(moment).toHaveCount(0);
  await expect.poll(async () => (await server(request)).excluded.map((entry) => entry.source)).toEqual([video.source]);
  expect(ids((await server(request)).elements)).toEqual(ids(others));
  await page.keyboard.press("Control+z");
  await expect(moment).toHaveCount(1);
  await expect.poll(async () => (await server(request)).excluded).toEqual([]);
});

test("the moments of a video are added with its button, by dragging the video and by dragging a moment", async ({ page, request }) => {
  const { video, others } = await writeClips(request, []);
  await openEditor(page);
  const bar = await openBar(page, video.source);
  const name = basename(video.source);
  const lane = (await page.getByRole("list", { name: "Clip del video" }).boundingBox())!;
  const drop = (source: Locator) => dragTo(page, source, lane.x + lane.width / 2, lane.y + lane.height / 2);
  const ways: [string, () => Promise<void>][] = [
    ["button", () => page.getByRole("button", { name: `Aggiungi alla timeline i momenti non usati di ${name}` }).click()],
    ["video", () => drop(page.locator(".video__row").filter({ hasText: name }))],
    ["moment", () => drop(bar.locator(".moment--available").first())],
  ];
  for (const [way, add] of ways) {
    await add();
    await expect(clips(page), way).toHaveCount(others.length + 1);
    await expect.poll(async () => (await server(request)).elements.length, way).toBe(others.length + 1);
    const added = (await server(request)).elements.find((element) => element.source === video.source)!;
    expect(added.end! - added.start!, way).toBeCloseTo(6, 1);
    await page.getByRole("button", { name: "Annulla (Ctrl+Z)" }).click();
    await expect.poll(async () => ids((await server(request)).elements), way).toEqual(ids(others));
  }
});

test("the bar of a long video scrolls, and the rest of the tab stays in place", async ({ page }) => {
  await page.route("**/catalog", async (route) => { // the synthetic videos are short
    const response = await route.fetch();
    const catalog = await response.json();
    catalog.videos[0].duration = 600;
    await route.fulfill({ response, json: catalog });
  });
  await openEditor(page);
  await page.getByRole("tab", { name: /^Video/ }).click();
  const overflow = (element: globalThis.Element) => element.scrollWidth - element.clientWidth;
  await expect.poll(() => page.locator(".momentbar__scroll").first().evaluate(overflow)).toBeGreaterThan(1000);
  expect(await page.locator(".media__body").evaluate(overflow)).toBe(0);
});

test("the preview of a moment starts at the clicked point, and follows the next click", async ({ page, request }) => {
  const { video } = await writeClips(request, []);
  await openEditor(page);
  const moment = (await openBar(page, video.source)).getByRole("button", { name: /^Momento da .*, disponibile$/ }).first();
  const box = (await moment.boundingBox())!;
  const player = page.getByRole("complementary").locator("video");
  for (const share of [0.5, 0.25]) { // the first click loads the preview, the second finds it there
    await moment.click({ position: { x: box.width * share, y: 10 } });
    await expectPlayablePreview(page);
    await expect.poll(() => player.evaluate((element: HTMLVideoElement, part) => Math.abs(element.currentTime - element.duration * part), share)).toBeLessThan(0.3);
  }
});

test("a dashed moment is previewed, gives one clip around the clicked point, and is deleted whole", async ({ page, request }) => {
  const { video, others } = await writeClips(request, []); // no clip: the whole moment is dashed
  await openEditor(page);
  const bar = await openBar(page, video.source);
  const moment = bar.getByRole("button", { name: /^Momento da .*, disponibile$/ }).first();
  const box = (await moment.boundingBox())!;
  await moment.click({ position: { x: box.width * 0.1, y: 10 } });
  await expectPlayablePreview(page);

  await page.getByRole("button", { name: "Aggiungi qui alla timeline" }).click();
  await expect(clips(page)).toHaveCount(others.length + 1);
  await expect.poll(async () => (await server(request)).elements.length).toBe(others.length + 1);
  const added = (await server(request)).elements.find((element) => element.source === video.source)!;
  expect(added.origin).toBe("user");
  expect(added.end! - added.start!).toBeCloseTo(6, 1);
  expect(added.start).toBeLessThan(1.5); // around the tenth of the 12 s video that was clicked

  await page.getByRole("button", { name: "Elimina il momento" }).click();
  await expect(clips(page)).toHaveCount(others.length);
  await expect.poll(async () => (await server(request)).excluded.length).toBe(1);
  const [deleted] = (await server(request)).excluded;
  expect(deleted!.source).toBe(video.source);
  expect(deleted!.start).toBeLessThan(0.5);
  expect(deleted!.end).toBeGreaterThan(11); // the whole moment, not only the clip
  await expect(moment).toHaveCount(0);
});

test("a plan changed elsewhere stops the saving: reload takes the other version", async ({ page, request }) => {
  const { project, plan } = state();
  const index = photoIndex(plan.elements);
  const other = photoIndex(plan.elements, 1);
  await openEditor(page);
  const current = await readPlan(request, project);
  const changed = structuredClone(current.plan);
  changed.elements[other]!.duration = 8.8;
  await writePlan(request, project, changed, current.revision);

  await selectClip(page, index);
  await page.getByRole("slider", { name: "Durata della foto", exact: true }).fill("5");
  const dialog = page.getByRole("alertdialog", { name: "Il piano è cambiato altrove" });
  await expect(dialog).toBeVisible();
  await expect(saveStatus(page)).toHaveText("Piano cambiato altrove");
  await dialog.getByRole("button", { name: "Ricarica" }).click();
  await expect(dialog).toBeHidden();
  await expect(clipButtons(page).nth(other)).toHaveAccessibleName(new RegExp(`foto, ${secondsText(8.8)}`));
  await expect(clipButtons(page).nth(index)).toHaveAccessibleName(new RegExp(`foto, ${secondsText(plan.elements[index]!.duration)}`));
});

test("a plan changed elsewhere can be overwritten", async ({ page, request }) => {
  const { project, plan } = state();
  const index = photoIndex(plan.elements);
  const other = photoIndex(plan.elements, 1);
  await openEditor(page);
  const current = await readPlan(request, project);
  const changed = structuredClone(current.plan);
  changed.elements[other]!.duration = 8.8;
  await writePlan(request, project, changed, current.revision);

  await selectClip(page, index);
  await page.getByRole("slider", { name: "Durata della foto", exact: true }).fill("5");
  const dialog = page.getByRole("alertdialog", { name: "Il piano è cambiato altrove" });
  await dialog.getByRole("button", { name: "Sovrascrivi" }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(async () => (await server(request)).elements[index]!.duration).toBe(5);
  await saved(page);
});

test("a new plan asks first, keeps what was hidden and drops the rest of the edits", async ({ page, request }) => {
  test.setTimeout(240_000);
  const { project, plan } = state();
  const hiddenPhoto = plan.elements.filter((element) => element.type === "photo")[1]!;
  const index = photoIndex(plan.elements);
  await openEditor(page);
  await page.getByRole("button", { name: `Nascondi la foto ${basename(hiddenPhoto.source)}` }).click();
  await expect.poll(async () => (await server(request)).excluded.length).toBe(1);
  await selectClip(page, (await server(request)).elements.findIndex((element) => element.id === plan.elements[index]!.id));
  await page.getByRole("slider", { name: "Durata della foto", exact: true }).fill("7.7");
  await expect.poll(async () => (await server(request)).elements.some((element) => element.duration_origin === "user")).toBe(true);
  await saved(page);

  await page.getByRole("button", { name: "Impostazioni" }).click();
  await page.getByRole("button", { name: "Rigenera il piano…" }).click();
  const dialog = page.getByRole("alertdialog", { name: "Rigenerare il piano?" });
  await expect(dialog).toContainText("plan_history");
  await dialog.getByRole("button", { name: "Annulla" }).click();
  await expect(dialog).toBeHidden();
  expect((await server(request)).elements.some((element) => element.duration_origin === "user"), "nothing happened yet").toBe(true);

  await page.getByRole("button", { name: "Rigenera il piano…" }).click();
  await dialog.getByRole("button", { name: "Rigenera il piano", exact: true }).click();
  await expect(page.getByRole("button", { name: "Apri l'editor" })).toBeVisible({ timeout: 180_000 });
  await expect.poll(async () => (await server(request)).elements.some((element) => element.duration_origin === "user"), { timeout: 30_000 }).toBe(false);
  const regenerated = await server(request);
  expect(regenerated.excluded.map((entry) => entry.source)).toEqual([hiddenPhoto.source]);
  expect(regenerated.elements.some((element) => element.source === hiddenPhoto.source)).toBe(false);
  expect((await request.get(`/api/projects/${project}`).then((response) => response.json())).plan.valid).toBe(true);
  await page.getByRole("button", { name: "Apri l'editor" }).click();
  await expect(clips(page).first()).toBeVisible();
});

/** The plan with the first video moment cut in two touching ones (as if the planner had chosen two adjacent windows). */
async function splitFirstVideo(request: Parameters<typeof readPlan>[0]) {
  const { project, plan } = state();
  const index = plan.elements.findIndex((element) => element.type === "video");
  const video = plan.elements[index]!;
  const middle = Math.round(((video.start! + video.end!) / 2) * 1000) / 1000;
  const first: Element = { ...video, end: middle, duration: Math.round((middle - video.start!) * 1000) / 1000, effects: [] };
  const second: Element = { ...video, id: "user-901", origin: "user", start: middle, duration: Math.round((video.end! - middle) * 1000) / 1000, effects: [] };
  const elements = [...plan.elements.slice(0, index), first, second, ...plan.elements.slice(index + 1)];
  const current = await readPlan(request, project);
  await writePlan(request, project, { ...plan, elements }, current.revision);
  return { index, video, count: elements.length };
}

test("the marker on the seam joins two touching moments of a video in one step, and undo splits them again", async ({ page, request }) => {
  const { index, video, count } = await splitFirstVideo(request);
  await openEditor(page);
  await expect(clips(page)).toHaveCount(count);
  await page.getByRole("button", { name: `Unisci i clip ${index + 1} e ${index + 2}` }).click();
  await expect(clips(page)).toHaveCount(count - 1);
  await expect.poll(async () => {
    const joined = (await server(request)).elements[index]!;
    return [joined.start, joined.end, joined.duration];
  }).toEqual([video.start, video.end, video.duration]);
  await expect(page.getByRole("button", { name: /^Unisci i clip/ })).toHaveCount(0);
  expect((await server(request)).excluded).toEqual([]);
  await page.getByRole("button", { name: "Annulla (Ctrl+Z)" }).click();
  await expect(clips(page)).toHaveCount(count);
  await expect(page.getByRole("button", { name: `Unisci i clip ${index + 1} e ${index + 2}` })).toBeVisible();
});

test("the scissors cut a video clip where it is clicked, stay on for more cuts, and undo joins the halves", async ({ page, request }) => {
  const { plan } = state();
  const index = plan.elements.findIndex((element) => element.type === "video");
  const video = plan.elements[index]!;
  await openEditor(page);
  await clipButtons(page).nth(index).click(); // not in the cut mode: it only selects
  await expect(clips(page)).toHaveCount(plan.elements.length);
  await page.getByRole("button", { name: "Taglia clip" }).click();
  await clipButtons(page).nth(index).click();
  await expect(clips(page)).toHaveCount(plan.elements.length + 1);
  await expect.poll(async () => {
    const [first, second] = (await server(request)).elements.slice(index, index + 2);
    return [first?.start, first?.end === second?.start, second?.end];
  }).toEqual([video.start, true, video.end]);
  await expect(page.getByRole("button", { name: `Unisci i clip ${index + 1} e ${index + 2}` })).toBeVisible();
  await page.keyboard.press("Escape");
  await clipButtons(page).nth(index).click({ position: { x: 10, y: 10 } });
  await expect(clips(page)).toHaveCount(plan.elements.length + 1);
  await page.getByRole("button", { name: "Annulla (Ctrl+Z)" }).click();
  await expect(clips(page)).toHaveCount(plan.elements.length);
});

test("the marker on the bar of a video joins two touching moments like the one on the timeline", async ({ page, request }) => {
  const { index, video, count } = await splitFirstVideo(request);
  await openEditor(page);
  await page.getByRole("tab", { name: /^Video/ }).click();
  const toggle = page.getByRole("button", { name: `Mostra o nascondi i momenti di ${basename(video.source)}` });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  const marker = page.getByRole("group", { name: /^Momenti del video/ }).getByRole("button", { name: `Unisci i clip ${index + 1} e ${index + 2}` });
  await marker.click();
  await expect(clips(page)).toHaveCount(count - 1);
  await expect.poll(async () => (await server(request)).elements[index]?.end).toBe(video.end);
  expect((await server(request)).excluded).toEqual([]);
  await expect(marker).toHaveCount(0);
});

test("the Detail button joins the selected moment with the next one, and is off where they do not touch", async ({ page, request }) => {
  const { index, video, count } = await splitFirstVideo(request);
  await openEditor(page);
  await selectClip(page, index + 1);
  await expect(page.getByRole("button", { name: "Unisci con il successivo" })).toBeDisabled();
  await selectClip(page, index);
  await page.getByRole("button", { name: "Unisci con il successivo" }).click();
  await expect(clips(page)).toHaveCount(count - 1);
  await expect.poll(async () => (await server(request)).elements[index]?.end).toBe(video.end);
  expect((await server(request)).excluded).toEqual([]);
  await expect(clipButtons(page).nth(index)).toHaveAttribute("aria-pressed", "true");
});

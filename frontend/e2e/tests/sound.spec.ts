// The sound of the clips (the "Video audio" lane), in a real browser: the lane, the Detail panel and the preview of a
// clip, on the synthetic vacation whose videos carry a tone. The assertions look at the page and at the saved plan.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { clipButtons, dragTo, openEditor, readPlan, resetPlan, saved, state, writePlan, type Element } from "../helpers";

interface Sound { start: number; end: number; volume: number; fade_in: number; fade_out: number; origin: string }
type Heard = Element & { audio?: Sound };

/** The first video clip of the baseline plan, and its place among the video clips (the order of the sound lane). */
function target(): { index: number; nth: number; clip: Heard } {
  const elements = state().plan.elements as Heard[];
  const index = elements.findIndex((element) => element.type === "video" && element.duration >= 2);
  if (index < 0) throw new Error("the plan of the setup has no video of at least 2 s");
  const nth = elements.slice(0, index).filter((element) => element.type === "video").length;
  return { index, nth, clip: elements[index]! };
}

const whole = (clip: Element): Sound => ({ start: clip.start!, end: clip.end!, volume: 1, fade_in: 0, fade_out: 0, origin: "planner" });

/** The baseline plan with the target heard whole, or silent: every test starts from the same sound. */
async function prepare(request: APIRequestContext, heard: boolean): Promise<void> {
  await resetPlan(request);
  const { project } = state();
  const { plan, revision } = await readPlan(request, project);
  const { clip } = target();
  const elements = (plan.elements as Heard[]).map((element) => {
    const { audio: _before, ...rest } = element;
    return element.id === clip.id && heard ? { ...rest, audio: whole(element) } : rest;
  });
  await writePlan(request, project, { ...plan, elements }, revision);
}

const server = async (request: APIRequestContext): Promise<Heard> => {
  const { plan } = await readPlan(request, state().project);
  return (plan.elements as Heard[]).find((element) => element.id === target().clip.id)!;
};

const lane = (page: Page) => page.getByRole("list", { name: "Audio delle clip" });
const soundButton = (page: Page) => lane(page).getByRole("listitem").nth(target().nth).getByRole("button", { name: /^Audio della clip \d+/ });
const detail = (page: Page) => page.locator(".detail");

async function selectSound(page: Page): Promise<void> {
  await soundButton(page).click();
  await expect(soundButton(page)).toHaveAttribute("aria-pressed", "true");
}

test("the lane shows the waveform of a video's sound, and a click selects the sound apart from the clip", async ({ page, request }) => {
  await prepare(request, true);
  await openEditor(page);
  await expect(soundButton(page)).toHaveAccessibleName(/volume 100%$/);
  await expect(soundButton(page).locator(".wave").first()).toBeVisible(); // the peaks came through nginx
  await selectSound(page);
  await expect(detail(page).locator(".pill")).toHaveText("Audio della clip");
  await expect(clipButtons(page).nth(target().index)).toHaveAttribute("aria-pressed", "false");
  await page.screenshot({ path: test.info().outputPath("sound-lane.png") });
});

test("dragging the end of the sound shortens it, and the arrows move it by a tenth", async ({ page, request }) => {
  await prepare(request, true);
  const { clip } = target();
  await openEditor(page);
  await page.getByRole("slider", { name: "Ingrandimento della timeline" }).fill("4");
  await selectSound(page);
  const handle = page.getByRole("separator", { name: "Fine dell'audio" });
  await handle.scrollIntoViewIfNeeded();
  const box = (await soundButton(page).boundingBox())!;
  await dragTo(page, handle, box.x + box.width * 0.6, box.y + box.height / 2);
  await expect.poll(async () => (await server(request)).audio?.end).toBeLessThan(clip.end! - 0.2);
  const dragged = (await server(request)).audio!;
  expect(dragged).toMatchObject({ start: clip.start, origin: "user" });
  await handle.focus();
  await page.keyboard.press("ArrowLeft");
  await expect.poll(async () => (await server(request)).audio?.end).toBeCloseTo(dragged.end - 0.1, 5);
  await saved(page);
});

test("the volume and a fade-in are saved, and the preview of the clip is asked for again", async ({ page, request }) => {
  await prepare(request, true);
  await openEditor(page);
  await selectSound(page);
  await expect(detail(page).locator("video")).toBeVisible();
  // the first preview is all there: from now on the browser could play it again without asking the server
  await expect.poll(() => detail(page).locator("video").evaluate((video: HTMLVideoElement) => video.readyState)).toBe(4);
  const again = page.waitForRequest((sent) => /\/clip\/[0-9a-f]+\?v=/.test(sent.url()));
  await page.getByRole("slider", { name: "Volume", exact: true }).fill("50");
  await page.getByRole("slider", { name: "Fade-in", exact: true }).fill("1");
  await again;
  await expect.poll(async () => (await server(request)).audio).toMatchObject({ volume: 0.5, fade_in: 1, origin: "user" });
  await expect(soundButton(page)).toHaveAccessibleName(/volume 50%$/);
  await saved(page);
  await page.reload();
  await expect(soundButton(page)).toHaveAccessibleName(/volume 50%$/);
});

test("with a slow save, the preview of the clip is asked for again only once the server has the edit", async ({ page, request }) => {
  await prepare(request, true);
  await openEditor(page);
  await selectSound(page);
  await expect.poll(() => detail(page).locator("video").evaluate((video: HTMLVideoElement) => video.readyState)).toBe(4);
  const events: string[] = [];
  await page.route("**/plan", async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 1500)); // longer than the preview waits for the edit to rest
    const response = await route.fetch();
    events.push("saved");
    await route.fulfill({ response });
  });
  page.on("request", (sent) => { if (/\/clip\/[0-9a-f]+\?v=/.test(sent.url())) events.push("preview"); });
  await page.getByRole("slider", { name: "Volume", exact: true }).fill("50");
  await expect.poll(() => events.length).toBeGreaterThanOrEqual(2);
  expect(events).toEqual(["saved", "preview"]);
  await saved(page);
});

test("Delete silences the clip, Undo brings the sound back, and the buttons turn it off and on", async ({ page, request }) => {
  await prepare(request, true);
  const { clip } = target();
  await openEditor(page);
  await selectSound(page);
  await page.keyboard.press("Delete");
  await expect.poll(async () => (await server(request)).audio).toBeUndefined();
  await expect(clipButtons(page)).toHaveCount(state().plan.elements.length); // the clip stays
  await page.locator(".toast").getByRole("button", { name: "Annulla" }).click();
  await expect.poll(async () => (await server(request)).audio).toMatchObject({ start: clip.start, end: clip.end });
  await selectSound(page);
  await page.getByRole("button", { name: "Disattiva audio" }).click();
  await expect.poll(async () => (await server(request)).audio).toBeUndefined();
  await page.getByRole("button", { name: "Attiva audio" }).click();
  await expect.poll(async () => (await server(request)).audio).toMatchObject({ start: clip.start, end: clip.end, volume: 1, origin: "user" });
});

test("a clip that moves takes its sound with it", async ({ page, request }) => {
  await prepare(request, true);
  const { index, clip } = target();
  await openEditor(page);
  await clipButtons(page).nth(index).click();
  await page.keyboard.press(index > 0 ? "Alt+ArrowLeft" : "Alt+ArrowRight");
  const moved = index > 0 ? index - 1 : index + 1;
  await expect.poll(async () => (await readPlan(request, state().project)).plan.elements[moved]?.id).toBe(clip.id);
  expect((await server(request)).audio).toEqual(whole(clip));
  await saved(page);
});

test("the preview of a clip has an audio track when the clip is heard, and none when it is silent", async ({ request }) => {
  const { project } = state();
  const preview = async (heard: boolean): Promise<Buffer> => {
    await prepare(request, heard);
    const document = (await (await request.get(`/api/projects/${project}/plan`)).json()) as { refs: Record<string, { clip: string }> };
    const response = await request.get(`/api/projects/${project}/clip/${document.refs[target().clip.id]!.clip}`);
    expect(response.ok()).toBeTruthy();
    return response.body();
  };
  expect((await preview(true)).includes("mp4a")).toBe(true);
  expect((await preview(false)).includes("mp4a")).toBe(false);
});

test("a trim dragged past the sound and back keeps it, with the notice only while it is gone", async ({ page, request }) => {
  const { index, clip } = target();
  const short: Sound = { start: clip.start!, end: clip.start! + 1, volume: 1, fade_in: 0, fade_out: 0, origin: "user" };
  await prepare(request, false);
  const { plan, revision } = await readPlan(request, state().project);
  await writePlan(request, state().project, {
    ...plan, elements: (plan.elements as Heard[]).map((element) => (element.id === clip.id ? { ...element, audio: short } : element)),
  }, revision);
  const effects = (await server(request)).effects;
  await openEditor(page);
  await clipButtons(page).nth(index).click();
  const slider = page.getByRole("slider", { name: "Inizio del momento" });
  await slider.scrollIntoViewIfNeeded();
  const box = (await slider.boundingBox())!;
  const min = Number(await slider.getAttribute("min"));
  const max = Number(await slider.getAttribute("max"));
  const thumb = 16; // the thumb stays inside the track: its center runs from half a thumb to half a thumb from the end
  const at = (value: number): number => box.x + thumb / 2 + ((value - min) / (max - min)) * (box.width - thumb);
  const move = (value: number) => page.mouse.move(at(value), box.y + box.height / 2, { steps: 4 });
  const notice = page.locator(".toast", { hasText: "Audio della clip disattivato" });

  await move(clip.start!);
  await page.mouse.down();
  await move(clip.start! + 0.75); // a quarter of a second of sound is left
  await expect.soft(notice).toBeVisible();
  await move(clip.start! + 0.9); // further past: the notice stays
  await expect.soft(notice).toBeVisible();
  await move(clip.start!);
  await expect.soft(notice).toBeHidden();
  await page.mouse.up();
  await saved(page);

  const after = await server(request);
  expect(after.start).toBeCloseTo(clip.start!, 0);
  expect(after.audio?.end).toBeCloseTo(short.end, 5);
  expect(after.audio?.start).toBeCloseTo(after.start!, 5);
  expect(after.effects).toHaveLength(effects.length);
});

test("a trim that takes away a transition and the sound says both in its notice", async ({ page, request }) => {
  const { index, clip } = target();
  const start = clip.start!;
  await prepare(request, false);
  const { plan, revision } = await readPlan(request, state().project);
  // two seconds: a fade-in of 1.2 s, a dip after it and the sound of the last second
  const effects = [
    { id: "fx-901", type: "fade_in", offset: 0, duration: 1.2, origin: "user" },
    { id: "fx-902", type: "dip", offset: 1.3, duration: 0.5, origin: "user" },
  ];
  const audio: Sound = { start: start + 1, end: start + 2, volume: 1, fade_in: 0, fade_out: 0, origin: "user" };
  const elements = (plan.elements as Heard[]).map((element, position) => {
    if (element.id === clip.id) return { ...element, end: start + 2, duration: 2, effects, audio };
    if (position === index + 1) return { ...element, effects: element.effects.filter((effect) => effect.type !== "dissolve") };
    return element;
  });
  await writePlan(request, state().project, { ...plan, elements }, revision);
  await openEditor(page);
  await clipButtons(page).nth(index).click();
  await page.getByRole("slider", { name: "Fine del momento" }).fill(String(start + 1.2)); // the dip and the sound no longer fit
  const notice = page.locator(".toast");
  await expect(notice).toContainText("Una transizione è stata tolta");
  await expect(notice).toContainText("Audio della clip disattivato");
  await saved(page);
});

test("the sound of the videos is asked for one video at a time", async ({ page, request }) => {
  await prepare(request, true);
  const { project } = state();
  const { plan, revision } = await readPlan(request, project);
  const catalog = (await (await request.get(`/api/projects/${project}/catalog`)).json()) as { videos: { source: string }[] };
  const used = new Set(plan.elements.map((element) => element.source));
  const other = catalog.videos.find((video) => !used.has(video.source));
  if (!other) throw new Error("the setup has no video outside the plan");
  // a second video in the plan: its sound is asked for too
  const added: Element = { id: "e2e-second-video", type: "video", source: other.source, start: 0, end: 2, duration: 2, origin: "user", effects: [] };
  await writePlan(request, project, { ...plan, elements: [...plan.elements, added] }, revision);
  const videos = new Set([...plan.elements, added].filter((element) => element.type === "video").map((element) => element.source));
  let running = 0;
  let most = 0;
  let done = 0;
  await page.route("**/sound/*", async (route) => {
    running += 1;
    most = Math.max(most, running);
    await new Promise((resolve) => setTimeout(resolve, 300)); // a slow FFmpeg read: the requests would pile up
    const response = await route.fetch();
    running -= 1;
    done += 1;
    await route.fulfill({ response });
  });
  await openEditor(page);
  await expect.poll(() => done, { timeout: 20_000 }).toBe(videos.size);
  expect(most).toBe(1);
});

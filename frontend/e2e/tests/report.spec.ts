// The report of the analysis, in a real browser: opened from the editor, after a new analysis, and on a folder with a file
// that cannot be read (it names the file and says why).
import { expect, test } from "@playwright/test";
import { openEditor, resetPlan, state } from "../helpers";

test.beforeEach(async ({ request }) => {
  await resetPlan(request);
});

test("the Report button of the editor opens the report, whose button goes back to the editor", async ({ page }) => {
  await openEditor(page);
  await page.getByRole("button", { name: "Report analisi" }).click();
  await expect(page.getByRole("heading", { name: "Report dell'analisi", level: 1 })).toBeVisible();
  for (const section of ["In breve", "Problemi", "Tempi", "Qualità tecnica", "Analisi con IA", "Date", "File"]) {
    await expect(page.getByRole("heading", { name: section, level: 2, exact: true })).toBeVisible();
  }
  const rows = page.getByRole("row");
  const all = await rows.count();
  await page.getByRole("checkbox", { name: "Solo i file con problemi" }).check();
  expect(await rows.count()).toBeLessThanOrEqual(all);
  await page.getByRole("button", { name: "Apri l'editor" }).click();
  await expect(page.getByRole("list", { name: "Clip del video" })).toBeVisible();
});

test("a new analysis leads to the report before the editor", async ({ page }) => {
  test.setTimeout(240_000);
  await openEditor(page);
  await page.getByRole("button", { name: "Impostazioni" }).click();
  await page.getByRole("button", { name: "Rigenera il piano…" }).click();
  await page.getByRole("alertdialog", { name: "Rigenerare il piano?" }).getByRole("button", { name: "Rigenera il piano", exact: true }).click();
  await expect(page.getByRole("button", { name: "Vedi il report dell'analisi" })).toBeVisible({ timeout: 180_000 });
  await page.getByRole("button", { name: "Vedi il report dell'analisi" }).click();
  await expect(page.getByRole("heading", { name: "Report dell'analisi", level: 1 })).toBeVisible();
  await expect(page.getByText(/^\d+ min \d+ s$|^\d+ s$/).first()).toBeVisible(); // the time of the analysis
  await page.getByRole("button", { name: "Apri l'editor" }).click();
  await expect(page.getByRole("list", { name: "Clip del video" })).toBeVisible();
});

test("a file that cannot be read is named with the reason, and what it means", async ({ page, request }) => {
  test.setTimeout(240_000);
  // The preview that starts by itself after a new plan keeps the editor busy: one job at a time.
  await expect.poll(async () => {
    const status = (await (await request.get(`/api/projects/${state().project}/status`)).json()) as { job: { state: string } | null };
    return status.job?.state === "running" || status.job?.state === "stopping";
  }, { timeout: 120_000 }).toBe(false);
  const opened = await request.post("/api/projects", { data: { folder: "e2e-broken" } });
  expect(opened.ok(), await opened.text()).toBeTruthy();
  const { id } = (await opened.json()) as { id: string };
  // No automatic preview: it would still hold the only job when the next test starts.
  const configured = await request.put(`/api/projects/${id}/settings`, { data: { duration: "0:15", ai: false, auto_preview: false } });
  expect(configured.ok(), await configured.text()).toBeTruthy();
  const started = await request.post(`/api/projects/${id}/jobs`, { data: { type: "plan", ai: false } });
  expect(started.ok(), await started.text()).toBeTruthy();
  await expect.poll(async () => {
    const status = (await (await request.get(`/api/projects/${id}/status`)).json()) as { job: { state: string } | null };
    return status.job?.state;
  }, { timeout: 180_000 }).toBe("done");

  await page.goto(`/#/p/${id}`);
  const button = page.getByRole("button", { name: "Report analisi: 1 tipo di problema da rivedere" });
  await expect(button).toHaveAttribute("title", /File illeggibili: 1/);
  await button.click();
  const problem =page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: /File illeggibili/ }) });
  await expect(problem).toBeVisible();
  await expect(problem).toContainText("Cosa è successo");
  await expect(problem).toContainText("Cosa fare");
  await problem.getByText(/^File coinvolti/).click();
  await expect(problem.getByText("broken.jpg", { exact: true })).toBeVisible();
  await expect(problem).not.toContainText("/media/");
  await expect(page.getByRole("table").last().getByRole("row", { name: /broken\.jpg/ })).toContainText("File illeggibili");

  // The missing part of the analysis, without touching the plan, while a preview runs (a pretended one: a real one may end
  // too soon): it is stopped first.
  const revision = async () => ((await (await request.get(`/api/projects/${id}`)).json()) as { plan: { revision: string } }).plan.revision;
  const before = await revision();
  let stopped = false;
  await page.route(`**/api/projects/${id}/status`, (route) => (stopped ? route.continue()
    : route.fulfill({ json: { job: { id: "preview", type: "preview", state: "running" }, progress: null, busy: false } })));
  await page.route(`**/api/projects/${id}/jobs/cancel`, (route) => { stopped = true; return route.fulfill({ json: { stopping: true } }); });
  await expect(page.getByText(/il piano è ancora quello di prima/)).toHaveCount(0);
  await page.getByRole("button", { name: "Completa l'analisi" }).click();
  await expect(page.getByText("Analisi completata: il piano non è cambiato")).toBeVisible({ timeout: 180_000 });
  const report = page.getByRole("button", { name: "Vedi il report dell'analisi" });
  await expect(report).toHaveAttribute("title", /File illeggibili: 1/); // the file is still broken
  await expect(report.locator("svg")).toHaveCount(1);
  expect(stopped).toBe(true);
  expect(await revision()).toBe(before);
  await page.getByRole("button", { name: "Vedi il report dell'analisi" }).click();
  await expect(page.getByText(/il piano è ancora quello di prima/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Completa l'analisi" })).toBeVisible(); // the file is still broken

  // A new plan from the report, after its confirmation.
  await page.getByRole("button", { name: "Rigenera il piano…" }).click();
  await page.getByRole("alertdialog", { name: "Rigenerare il piano?" }).getByRole("button", { name: "Rigenera il piano", exact: true }).click();
  await expect(page.getByText("Piano pronto")).toBeVisible({ timeout: 180_000 });
  await page.getByRole("button", { name: "Vedi il report dell'analisi" }).click();
  await expect(page.getByRole("button", { name: "Rigenera il piano…" })).toBeVisible(); // the file is still broken
  await expect(page.getByText(/il piano è ancora quello di prima/)).toHaveCount(0);
});

// The settings screen in a real browser: the audio analysis switch and the way back to the folders. The screenshots go to `results/`.
import { expect, test } from "@playwright/test";
import { openEditor, state } from "../helpers";

const base = () => `/api/projects/${state().project}`;
const SWITCH = "Analizza l'audio dei video";

test("the audio analysis switch is on by default, and saving it off reaches the server", async ({ page, request }, testInfo) => {
  await openEditor(page);
  await page.getByRole("button", { name: "Impostazioni" }).click();
  const box = page.getByRole("checkbox", { name: SWITCH });
  await expect(box).toBeChecked();
  await expect(page.getByText("Se la cambi serve una nuova analisi.")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("audio-analysis-on.png"), fullPage: true });

  try {
    await box.uncheck();
    await page.getByRole("button", { name: "Salva le impostazioni" }).click();
    await expect.poll(async () => ((await (await request.get(base())).json()) as { settings: { audio_analysis: boolean } }).settings.audio_analysis).toBe(false);

    await page.reload();
    await page.getByRole("button", { name: "Impostazioni" }).click();
    await expect(page.getByRole("checkbox", { name: SWITCH })).not.toBeChecked();
    await page.screenshot({ path: testInfo.outputPath("audio-analysis-off.png"), fullPage: true });
  } finally {
    await request.put(`${base()}/settings`, { data: { audio_analysis: true } });
  }
});

test("the settings lead back to the choice of the folder", async ({ page }) => {
  await openEditor(page);
  await page.getByRole("button", { name: "Impostazioni" }).click();
  await expect(page.getByRole("heading", { name: "Impostazioni", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Cambia cartella" }).click();
  await expect(page.getByRole("heading", { name: "Scegli la cartella", level: 1 })).toBeVisible();
  await expect(page.getByRole("list", { name: "Cartelle" })).toBeVisible();
});

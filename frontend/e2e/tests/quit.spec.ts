// The way out the launcher gives the editor (D15): a button that asks first, then leaves for the launcher's page.
import { expect, test } from "@playwright/test";
import { clips, openEditor, state } from "../helpers";

const QUIT = "http://127.0.0.1:5999/#quit=e2e-token";
const opened = `/?quit=${encodeURIComponent(QUIT)}`;

test("without the launcher there is no way out to offer", async ({ page }) => {
  await openEditor(page);
  await expect(page.getByRole("button", { name: "Esci", exact: true })).toHaveCount(0);
});

test("Exit asks first, then leaves for the launcher's page", async ({ page }) => {
  await page.route("http://127.0.0.1:5999/**", (route) => route.fulfill({ contentType: "text/html", body: "<title>launcher</title>" }));
  const exit = page.getByRole("button", { name: "Esci", exact: true });
  const dialog = page.getByRole("dialog", { name: "Chiudere Vacation Memories?" });

  // The list of the folders has no top bar: the button is in the corner.
  await page.goto(opened);
  await exit.click();
  await dialog.getByRole("button", { name: "Annulla" }).click();
  await expect(dialog).toHaveCount(0);

  // The editor has it in the top bar, and only there.
  await page.goto(`${opened}#/p/${state().project}`);
  await expect(clips(page).first()).toBeVisible();
  await expect(exit).toHaveCount(1);
  await page.locator(".topbar").getByRole("button", { name: "Esci", exact: true }).click();
  await dialog.getByRole("button", { name: "Esci", exact: true }).click();
  await page.waitForURL(QUIT);
});

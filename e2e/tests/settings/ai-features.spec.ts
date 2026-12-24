import type { Locator, Page } from "@playwright/test";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { openSettings } from "../../helpers/settings";

const API = "helpdesk.ai.summary.api";
const AGENT = "helpdesk/Summarizer";
// AI Features shows only while Flow is on, which needs an enabled chat model: the spec adds its own
const PROVIDER = "cerebras";
const MODEL = `Helpdesk AI features spec model ${uid()}`;
const added: [string, string][] = [];
let before: Record<string, unknown>;
let defaultModel = "";

usePersona("admin");
// text spacing in headless Chromium shots is off without it
test.use({ launchOptions: { args: ["--font-render-hinting=none"] } });

test.beforeAll(async ({ api }) => {
  // on a site with no default, Flow makes the first model added the default: put it back after
  defaultModel = (await api.get("Flow Settings", "Flow Settings")).default_model ?? "";
  if (!(await api.exists("Flow Provider", { name: PROVIDER }))) {
    await api.insert("Flow Provider", { provider: PROVIDER, api_key: "fake", enabled: 1 });
    added.unshift(["Flow Provider", PROVIDER]);
  }
  const model = await api.insert("Flow Model", {
    title: MODEL,
    provider: PROVIDER,
    model_id: "cerebras/llama3.1-8b",
    api_key: "fake",
    enabled: 1,
  });
  added.unshift(["Flow Model", model.name]);
  // Flow is off while the site's default model can't answer: the run lends it ours
  if (!(await api.callGet<boolean>("frappe.flow.api.is_enabled")))
    await api.update("Flow Settings", "Flow Settings", { default_model: model.name });
  expect(await api.callGet<boolean>("frappe.flow.api.is_enabled")).toBe(true);
  before = await api.callGet(`${API}.get_summary_settings`);
});

test.afterAll(async ({ api }) => {
  await api.call(`${API}.save_summary_settings`, before);
  await api.update("Flow Settings", "Flow Settings", { default_model: defaultModel });
  // a model still linked (by a chat) can't go, so it is turned off instead
  for (const [doctype, name] of added)
    await api.delete(doctype, name).catch(() => api.update(doctype, name, { enabled: 0 }));
});

// SHOTS=<folder> saves screenshots there
async function shot(page: Page, name: string) {
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
}

async function setSettings(api, values: Record<string, unknown>) {
  await api.call(`${API}.save_summary_settings`, { ...before, ...values });
}

async function expectGreyLikeInput(word: Locator, input: Locator) {
  const color = (el: Element) => getComputedStyle(el).color;
  // the input animates its colour when it is disabled, so wait for the end value
  await expect.poll(async () => (await word.evaluate(color)) === (await input.evaluate(color))).toBe(true);
}

const featureRow = (dialog: Locator) =>
  dialog.locator(".grid").filter({ hasText: "A short recap at the end of the ticket timeline" });

test("an admin turns ticket summary on and off from the AI Features list", async ({ page, api }) => {
  await setSettings(api, { summary_enabled: 0 });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "AI Features");
  const flowGroup = dialog.locator("[data-settings-group]").filter({ hasText: "Flow AI" });
  await expect(flowGroup.getByRole("button").first()).toHaveText("AI Features");
  await expect(dialog.getByRole("heading", { name: "AI Features" })).toBeVisible();

  const toggle = featureRow(dialog).getByRole("switch");
  await expect(toggle).not.toBeChecked();
  await toggle.click();
  await expect.poll(async () => (await api.get("HD AI Settings", "HD AI Settings")).summary_enabled).toBe(1);
  await shot(page, "list-desktop");

  // turning it off stops summaries, so it asks first; closing the ask keeps it on
  await toggle.click();
  const ask = page.getByRole("dialog", { name: "Turn off Ticket summary" });
  await expect(ask).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(ask).toBeHidden();
  await expect(toggle).toBeChecked();
  await toggle.click();
  await page.getByRole("dialog", { name: "Turn off Ticket summary" }).getByRole("button", { name: "Confirm" }).click();
  await expect.poll(async () => (await api.get("HD AI Settings", "HD AI Settings")).summary_enabled).toBe(0);
  await expect(toggle).not.toBeChecked();
});

test("an admin turns the feature on, changes N and instructions, and saves", async ({ page, api }) => {
  await setSettings(api, {
    summary_enabled: 0,
    autogenerate_summary: 1,
    autogenerate_summary_after: 3,
    model: null,
    instructions: "",
  });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "AI Features");
  // the row opens from the keyboard too
  await featureRow(dialog).getByRole("switch").focus();
  await page.keyboard.press("Shift+Tab");
  await expect(featureRow(dialog).getByRole("button", { name: "Ticket summary" })).toBeFocused();
  await shot(page, "list-focus-desktop");
  await page.keyboard.press("Enter");

  const save = dialog.getByRole("button", { name: "Save", exact: true });
  await expect(dialog.getByRole("tab", { name: "Settings" })).toHaveAttribute("aria-selected", "true");
  await expect(save).toBeDisabled();
  await dialog.getByRole("tab", { name: "Feedback" }).click();
  await expect(save).toBeHidden();
  await dialog.getByRole("tab", { name: "Settings" }).click();

  await dialog.getByRole("switch", { name: "Enabled" }).click();
  const count = dialog.getByRole("spinbutton", { name: "Emails between summaries" });
  // the browser keeps N in 1 to 10, and the server refuses anything else
  await expect(count).toHaveAttribute("min", "1");
  await expect(count).toHaveAttribute("max", "10");
  await expect(setSettings(api, { autogenerate_summary_after: 11 })).rejects.toThrow("N from 1 to 10");
  await count.fill("50");
  await count.blur();
  await expect(count).toHaveValue("10");
  await count.fill("5");
  await expect(dialog.getByText("Skipped for tickets with fewer than 5 emails")).toBeVisible();
  // N is editable only while the checkbox is ticked, and keeps its value when it is not
  const auto = dialog.getByRole("checkbox", { name: "Summarize after every" });
  const emailsWord = dialog.getByText("emails", { exact: true });
  const inkColor = await emailsWord.evaluate((el) => getComputedStyle(el).color);
  await auto.uncheck();
  await expect(count).toBeDisabled();
  await expect(count).toHaveValue("5");
  // without "after N" a resolve ignores N, so its hint says so and the word greys with the input
  await expect(dialog.getByText("fewer than", { exact: false })).toBeHidden();
  await expect(dialog.getByText("Runs for every resolved ticket, whatever its email count.")).toBeVisible();
  await expectGreyLikeInput(emailsWord, count);
  expect(await emailsWord.evaluate((el) => getComputedStyle(el).color)).not.toBe(inkColor);
  await shot(page, "settings-unticked-desktop");
  await auto.check();
  await expect(count).toBeEnabled();
  await expect(dialog.getByText("Runs for every resolved ticket, whatever its email count.")).toBeHidden();
  expect(await emailsWord.evaluate((el) => getComputedStyle(el).color)).toBe(inkColor);
  await dialog.getByRole("button", { name: "Bullet points" }).click();
  await expect(dialog.getByRole("button", { name: "Bullet points" })).toHaveAttribute("aria-pressed", "true");
  const instructions = dialog.getByRole("textbox", { name: "Your instructions" });
  await instructions.press("End");
  await instructions.pressSequentially("\nName the product the customer uses.");
  await dialog.locator(".overflow-y-auto").last().evaluate((el) => el.scrollTo(0, 0));
  await shot(page, "settings-desktop");
  await save.click();

  // Save is disabled while it loads too, so wait for the saved data instead
  await expect
    .poll(() => api.get("HD AI Settings", "HD AI Settings"))
    .toMatchObject({ summary_enabled: 1, autogenerate_summary: 1, autogenerate_summary_after: 5 });
  await expect(save).toBeDisabled();
  expect((await api.get("Flow Agent", AGENT)).additional_instructions).toBe(
    "Write the story as short bullet points.\nName the product the customer uses."
  );

  // a second click on a chip takes its line out again
  await dialog.getByRole("button", { name: "Bullet points" }).click();
  await expect(instructions).toHaveValue("Name the product the customer uses.");

  // unsaved edits guard the back arrow
  await dialog.getByRole("button", { name: "Ticket summary" }).first().click();
  await page.getByRole("dialog", { name: "Unsaved changes" }).getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByRole("heading", { name: "AI Features" })).toBeVisible();
  expect((await api.get("Flow Agent", AGENT)).additional_instructions).toContain("bullet points");
});

test("the ticket summary settings fit the narrowest window that has Settings", async ({ page, api }) => {
  await setSettings(api, {
    summary_enabled: 1,
    autogenerate_summary: 0,
    summary_on_resolve: 1,
    instructions: "Always include order, invoice or account numbers.",
  });
  // below 640px Helpdesk swaps to its phone layout, which has no Settings
  await page.setViewportSize({ width: 640, height: 900 });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "AI Features");
  await expect(featureRow(dialog).getByRole("switch")).toBeChecked();
  await shot(page, "list-phone");
  await featureRow(dialog).getByText("Ticket summary", { exact: true }).click();
  await expect(dialog.getByRole("button", { name: "Mention IDs" })).toHaveAttribute("aria-pressed", "true");
  await expect(dialog.getByText("fewer than", { exact: false })).toBeHidden();
  await expect(dialog.getByText("Runs for every resolved ticket, whatever its email count.")).toBeVisible();
  await expectGreyLikeInput(
    dialog.getByText("emails", { exact: true }),
    dialog.getByRole("spinbutton", { name: "Emails between summaries" })
  );
  await shot(page, "settings-unticked-phone");
  for (const name of ["Model", "Your instructions"])
    await expect(dialog.getByRole("heading", { name })).toBeVisible();
  const scroller = dialog.locator(".overflow-y-auto").last();
  expect(await scroller.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await shot(page, "settings-phone");
});

test("the Feedback tab counts the last 7 days and Edit instructions opens Settings", async ({
  page,
  api,
  apiAs,
}) => {
  // the real endpoint, then a stub for fixed numbers on screen
  const stats = await api.callGet("helpdesk.ai.summary.api.get_stats");
  expect(Object.keys(stats).sort()).toEqual(
    ["down", "down_with_reason", "no_reason", "rated", "reasons", "summaries", "up"].sort()
  );
  await expect((await apiAs("agent")).callGet("helpdesk.ai.summary.api.get_stats")).rejects.toThrow();
  let rated = true;
  await page.route("**/api/method/helpdesk.ai.summary.api.get_stats*", (route) => {
    expect(new URL(route.request().url()).searchParams.has("days")).toBe(false);
    return route.fulfill({
      json: {
        message: {
          summaries: rated ? 402 : 12,
          rated: rated ? 64 : 0,
          up: rated ? 50 : 0,
          down: rated ? 14 : 0,
          down_with_reason: rated ? 11 : 0,
          reasons: { "Wrong facts": 3, "Missed something": 4, "Too long": 6, Unclear: 2 },
          no_reason: 3,
        },
      },
    });
  });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "AI Features");
  await featureRow(dialog).getByText("Ticket summary", { exact: true }).click();
  await dialog.getByRole("tab", { name: "Feedback" }).click();
  const tab = dialog.getByTestId("summary-feedback");
  await expect(tab.getByText("Last 7 days", { exact: true })).toBeVisible();
  await expect(tab.getByRole("combobox")).toHaveCount(0);
  for (const text of ["78%", "👍 on 50 of 64 ratings", "11 with a reason or a note", "16%", "64 of 402 summaries"])
    await expect(tab.getByText(text, { exact: true })).toBeVisible();
  await expect(tab.getByRole("listitem").filter({ hasText: "Too long" })).toContainText("6");
  await expect(tab.getByRole("listitem").filter({ hasText: "No reason given" })).toContainText("3");
  await expect(tab.getByRole("listitem")).toHaveCount(5);
  await shot(page, "feedback-desktop");
  if (process.env.SHOTS) {
    await page.evaluate(() => {
      document.documentElement.setAttribute("data-theme", "dark");
      document.getAnimations().forEach((a) => a.finish());
    });
    await shot(page, "feedback-desktop-dark");
    await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
  }

  // the tab loads again each time it opens
  rated = false;
  await dialog.getByRole("tab", { name: "Settings" }).click();
  await dialog.getByRole("tab", { name: "Feedback" }).click();
  await expect(tab.getByText("No ratings in the last 7 days.")).toBeVisible();
  await shot(page, "feedback-empty-desktop");

  await tab.getByRole("button", { name: "Edit instructions" }).click();
  await expect(dialog.getByRole("tab", { name: "Settings" })).toHaveAttribute("aria-selected", "true");
  await expect(dialog.getByRole("textbox", { name: "Your instructions" })).toBeVisible();
});

test("an Agent Manager does not see AI Features", async ({ pageAs }) => {
  const page = await pageAs("manager");
  await page.goto("/helpdesk/tickets");
  await page.getByRole("button", { name: "Helpdesk", exact: true }).click();
  await page.getByRole("menuitem", { name: "Settings" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Teams", exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "AI Features", exact: true })).toHaveCount(0);
});

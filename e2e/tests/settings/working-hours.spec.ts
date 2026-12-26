import type { Locator, Page } from "@playwright/test";
import type { Api } from "../../helpers/api";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { openSettings, useAgentShifts } from "../../helpers/settings";

const WORKING_HOURS = "HD Working Hours";
const HOLIDAYS = "HD Service Holiday List";

usePersona("manager");
useAgentShifts();

const created: string[] = [];
// SLA policies, deleted first since they link the working hours.
const linked: { doctype: string; name: string }[] = [];
// Holiday lists, deleted last since the working hours link them.
const holidayLists: string[] = [];

test.afterEach(async ({ api }) => {
  for (const { doctype, name } of linked.splice(0)) {
    if (await api.exists(doctype, { name })) await api.delete(doctype, name);
  }
  for (const name of created.splice(0)) {
    if (await api.exists(WORKING_HOURS, { name })) await api.delete(WORKING_HOURS, name);
  }
  for (const name of holidayLists.splice(0)) {
    if (await api.exists(HOLIDAYS, { name })) await api.delete(HOLIDAYS, name);
  }
});

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal), so "phone" is the narrowest width it opens at.
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`working hours are created with a color and holiday list, edited, renamed and deleted (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const name = `Evening ${uid()}`;
    const renamed = `${name} B`;
    created.push(name, renamed);
    const holidayList = `E2E Holidays ${uid()}`;
    holidayLists.push(holidayList);
    await api.insert(HOLIDAYS, { holiday_list_name: holidayList, from_date: "2027-01-01", to_date: "2027-12-31" });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    // the description links the docs, as SLA policies do
    await expect(dialog.getByRole("link", { name: "here." })).toHaveAttribute("href", "https://docs.frappe.io/helpdesk/working-hours");

    await dialog.getByRole("button", { name: "New", exact: true }).click();
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByRole("button", { name: "Color" }).click();
    await page.getByRole("menuitem", { name: "Violet" }).click();
    await dialog.getByRole("region", { name: "Holidays" }).getByRole("button", { name: "No holidays" }).click();
    await page.getByRole("combobox").or(page.getByPlaceholder(/Search/)).last().fill(holidayList);
    await page.getByRole("option", { name: holidayList }).click();

    const workday = page.getByRole("dialog", { name: /workday/ });
    await rowMenu(page, tableRow(dialog, "Monday"), "Edit");
    await workday.getByLabel("Start time").fill("16:00");
    await workday.getByLabel("End time").fill("00:00");
    await workday.getByLabel("End time").press("Tab");
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday).toBeHidden();

    await dialog.getByRole("button", { name: "Add row" }).click();
    await expect(page.getByRole("dialog", { name: "Add workday" })).toBeVisible();
    await expect(workday.getByRole("combobox", { name: "Workday" })).toContainText("Saturday");
    await workday.getByLabel("Start time").fill("10:00");
    await workday.getByLabel("End time").fill("14:00");
    await workday.getByLabel("End time").press("Tab");
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday).toBeHidden();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();

    await expect.poll(() => api.exists(WORKING_HOURS, { name })).toBeTruthy();
    const saved = await api.get(WORKING_HOURS, name);
    expect(saved.color).toBe("Violet");
    expect(saved.holiday_list).toBe(holidayList);
    expect(hoursOf(saved)).toEqual([
      ["Monday", "16:00:00", "0:00:00"],
      ["Tuesday", "9:00:00", "17:00:00"],
      ["Wednesday", "9:00:00", "17:00:00"],
      ["Thursday", "9:00:00", "17:00:00"],
      ["Friday", "9:00:00", "17:00:00"],
      ["Saturday", "10:00:00", "14:00:00"],
    ]);

    await dialog.getByRole("button", { name, exact: true }).click();
    const row = dialog.getByRole("listitem").filter({ hasText: name });
    await expect(row).toContainText("Mon 16:00–00:00 · Tue–Fri 09:00–17:00 · Sat 10:00–14:00");
    // on screen: the hours most days share, then the days that differ
    await expect(row).toContainText(/09:00–17:00\s*Mon 16:00–00:00 · Sat 10:00–14:00/);

    await dialog.getByRole("radio", { name: "Coverage" }).click();
    await expect(dialog.getByRole("heading", { name: "Shift timings" })).toBeVisible();
    const bar = dialog.locator('[data-day="Monday"]').getByRole("button", { name: `${name} · 16:00–00:00` });
    await expect(bar).toBeVisible();
    await bar.click();

    await dialog.getByLabel("Name").fill(renamed);
    await dialog.getByRole("button", { name: "Color" }).click();
    await page.getByRole("menuitem", { name: "Teal" }).click();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    // The fields save first, then the rename, so wait for the new name.
    await expect
      .poll(async () => (await api.exists(WORKING_HOURS, { name: renamed })) && (await api.get(WORKING_HOURS, renamed)).color)
      .toBe("Teal");
    await expect(dialog.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
    expect(await api.exists(WORKING_HOURS, { name })).toBeFalsy();

    // Delete turns into Confirm Delete in the same menu; no dialog opens
    await recordMenu(page, dialog, "Delete");
    await page.getByRole("menuitem", { name: "Confirm Delete" }).click();
    await expect(page.getByRole("dialog", { name: "Delete working hours" })).toHaveCount(0);
    await expect.poll(() => api.exists(WORKING_HOURS, { name: renamed })).toBeFalsy();
    await expect(dialog.getByRole("button", { name: "New", exact: true })).toBeVisible();

    // Nothing in the modal scrolls the page sideways; the chart scrolls in its own card.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("a name is required and a row cannot end before it starts", async ({ page }) => {
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Working Hours");
  await dialog.getByRole("button", { name: "New", exact: true }).click();
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dialog.getByText("Enter a name.")).toBeVisible();

  await rowMenu(page, tableRow(dialog, "Monday"), "Edit");
  const workday = page.getByRole("dialog", { name: "Edit workday" });
  await workday.getByLabel("Start time").fill("18:00");
  await workday.getByLabel("End time").fill("06:00");
  await workday.getByRole("button", { name: "Save" }).click();
  await expect(workday.getByText("End time must be after start time")).toBeVisible();
});

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`a workday's lunch break is validated, the day is copied to all workdays from the form and the row menu, and the break is cleared (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const saved = await api.insert(WORKING_HOURS, {
      working_hours_name: `Lunch ${uid()}`,
      hours: [
        ["Monday", "17:00:00"],
        ["Tuesday", "17:00:00"],
        ["Wednesday", "12:00:00"],
      ].map(([workday, end_time]) => ({ workday, start_time: "09:00:00", end_time })),
    });
    const name = saved.name as string;
    created.push(name);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(name) }).click();
    const saveRecord = dialog.getByRole("button", { name: "Save", exact: true });

    // Saving a workday without changes leaves the record clean.
    await expect(saveRecord).toBeDisabled();
    await rowMenu(page, tableRow(dialog, "Wednesday"), "Edit");
    const workday = page.getByRole("dialog", { name: "Edit workday" });
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday).toBeHidden();
    await expect(saveRecord).toBeDisabled();

    await rowMenu(page, tableRow(dialog, "Monday"), "Edit");
    await expect(workday.getByLabel("Break end")).toBeDisabled();
    await workday.getByLabel("Break start").fill("13:00");
    await workday.getByLabel("Break start").press("Tab");
    await expect(workday.getByLabel("Break end")).toHaveValue("14:00");
    await workday.getByLabel("Break end").fill("12:30");
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday.getByText("Break end must be after break start.")).toBeVisible();
    await workday.getByLabel("Break end").fill("14:00");
    await workday.getByLabel("Break end").press("Tab");
    await expect(workday.getByText("Break end must be after break start.")).toBeHidden();
    // Copies the hours and the break, so Wednesday (09:00–12:00) now ends at 17:00.
    await workday.getByRole("checkbox", { name: "Apply to all workdays" }).check();
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday).toBeHidden();
    await expect(page.getByText("Hours applied to 3 workdays.")).toBeVisible();
    await expect(tableRow(dialog, "Wednesday")).toContainText(/13:00(:00)?\s*–\s*14:00(:00)?/);
    await saveRecord.click();

    await expect.poll(async () => breaksOf(await api.get(WORKING_HOURS, name))).toEqual([
      ["Monday", "13:00:00", "14:00:00"],
      ["Tuesday", "13:00:00", "14:00:00"],
      ["Wednesday", "13:00:00", "14:00:00"],
    ]);
    const hours = await api.get(WORKING_HOURS, name);
    expect(hours.hours.map((row: { end_time: string }) => row.end_time)).toEqual(["17:00:00", "17:00:00", "17:00:00"]);

    await rowMenu(page, tableRow(dialog, "Tuesday"), "Edit");
    await expect(workday.getByLabel("Break start")).toHaveValue("13:00");
    await workday.getByRole("button", { name: "Remove break" }).click();
    await expect(workday.getByLabel("Break end")).toBeDisabled();
    await workday.getByRole("button", { name: "Save" }).click();
    await expect(workday).toBeHidden();

    // Delete removes the row being edited, even after the Workday select names another day.
    await rowMenu(page, tableRow(dialog, "Wednesday"), "Edit");
    await workday.getByRole("combobox", { name: "Workday" }).click();
    await page.getByRole("option", { name: "Thursday" }).click();
    await workday.getByRole("button", { name: "Delete" }).click();
    await workday.getByRole("button", { name: "Confirm Delete" }).click();
    await expect(workday).toBeHidden();
    await expect(tableRow(dialog, "Wednesday")).toHaveCount(0);
    await saveRecord.click();

    await expect.poll(async () => breaksOf(await api.get(WORKING_HOURS, name))).toEqual([
      ["Monday", "13:00:00", "14:00:00"],
      ["Tuesday", null, null],
    ]);

    // The row menu copies Tuesday, with no break, to Monday.
    await rowMenu(page, tableRow(dialog, "Tuesday"), "Apply to all workdays");
    await expect(page.getByText("Hours applied to 2 workdays.")).toBeVisible();
    await saveRecord.click();
    await expect.poll(async () => breaksOf(await api.get(WORKING_HOURS, name))).toEqual([
      ["Monday", null, null],
      ["Tuesday", null, null],
    ]);
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`working hours used by SLA policies list them and cannot be deleted (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const saved = await api.insert(WORKING_HOURS, {
      working_hours_name: `Used ${uid()}`,
      hours: [{ workday: "Monday", start_time: "08:00:00", end_time: "17:00:00" }],
    });
    const name = saved.name as string;
    created.push(name);
    const policies = [];
    for (let index = 0; index < 4; index++) policies.push(await createSla(api, name));

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(name) }).click();
    await dialog.getByRole("tab", { name: /^SLA policies/ }).click();
    const section = dialog.getByRole("region", { name: "SLA policies" });
    // Every policy shows as a row; there is no "+N more" overflow.
    for (const policy of policies) await expect(section.getByRole("button", { name: policy, exact: true })).toBeVisible();

    await recordMenu(page, dialog, "Delete");
    await page.getByRole("menuitem", { name: "Confirm Delete" }).click();
    await expect(page.getByText(`4 SLA policies use "${name}".`)).toBeVisible();
    expect(await api.exists(WORKING_HOURS, { name })).toBeTruthy();

    // A row opens its SLA policy.
    await section.getByRole("button", { name: policies[0], exact: true }).click();
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue(policies[0]);
  });

  test(`the form has Configuration, Agents and SLA policies tabs, and drops Agents with shifts off (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const saved = await api.insert(WORKING_HOURS, {
      working_hours_name: `Sections ${uid()}`,
      hours: [{ workday: "Monday", start_time: "08:00:00", end_time: "17:00:00" }],
    });
    const name = saved.name as string;
    created.push(name);
    const tabNames = (dialog: Locator) => dialog.getByRole("tab").allInnerTexts();

    await page.goto("/helpdesk/tickets");
    let dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(name) }).click();
    await expect.poll(() => tabNames(dialog)).toEqual(["Configuration", "Agents", "SLA policies"]);
    // Configuration opens first: name, hours and holidays, split with a line
    await expect(dialog.getByRole("textbox", { name: "Name" })).toBeVisible();
    for (const region of ["Hours", "Holidays"]) {
      await expect(dialog.getByRole("region", { name: region, exact: true })).toBeVisible();
    }
    await expect(dialog.locator("hr.my-8")).toHaveCount(2);
    await dialog.getByRole("tab", { name: "Agents" }).click();
    await expect(dialog.getByRole("region", { name: "Agents", exact: true })).toBeVisible();
    await expect(dialog.getByRole("region", { name: "Hours", exact: true })).toHaveCount(0);

    // useAgentShifts puts the setting back after the test.
    await api.update("HD Settings", "HD Settings", { enable_agent_shifts: 0 });
    await page.goto("/helpdesk/tickets");
    dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(name) }).click();
    await expect.poll(() => tabNames(dialog)).toEqual(["Configuration", "SLA policies"]);
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`a failed rename keeps the other changes saved (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const hours = [{ workday: "Monday", start_time: "09:00:00", end_time: "17:00:00" }];
    const [name, taken] = [`Probe ${uid()}`, `Taken ${uid()}`];
    created.push(name, taken);
    for (const record of [name, taken]) await api.insert(WORKING_HOURS, { working_hours_name: record, hours });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(name) }).click();

    await dialog.getByRole("button", { name: "Color" }).click();
    await page.getByRole("menuitem", { name: "Pink" }).click();
    await dialog.getByLabel("Name").fill(taken);
    const save = dialog.getByRole("button", { name: "Save", exact: true });
    await save.click();
    await expect.poll(async () => (await api.get(WORKING_HOURS, name)).color).toBe("Pink");
    // Only the name is still unsaved, so putting it back leaves nothing to save.
    await expect(save).toBeEnabled();
    await dialog.getByLabel("Name").fill(name);
    await expect(save).toBeDisabled();
  });

  test(`a long name on a short bar stays inside the bar, cut off, with the full text on hover (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const name = `Weekend cover for APAC and EMEA ${uid()}`;
    created.push(name);
    await api.insert(WORKING_HOURS, {
      working_hours_name: name,
      hours: [{ workday: "Saturday", start_time: "06:00:00", end_time: "07:00:00" }],
    });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("radio", { name: "Coverage" }).click();
    const bar = dialog.locator('[data-day="Saturday"]').getByRole("button", { name: new RegExp(name) });
    await expect(bar).not.toHaveAttribute("title");
    await bar.hover();
    await expect(page.locator("[data-reka-popper-content-wrapper]")).toContainText(`${name} · 06:00–07:00`);
    const text = bar.locator("span").first();
    const [barBox, textBox] = [(await bar.boundingBox())!, (await text.boundingBox())!];
    expect(textBox.x).toBeGreaterThanOrEqual(barBox.x);
    expect(textBox.x + textBox.width).toBeLessThanOrEqual(barBox.x + barBox.width);
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`the row and edit view menus duplicate working hours, delete them, and blocks a delete while in use (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const hours = [{ workday: "Monday", start_time: "08:00:00", end_time: "17:00:00", break_start: "12:00:00", break_end: "13:00:00" }];
    const saved = await api.insert(WORKING_HOURS, { working_hours_name: `Dup ${uid()}`, color: "Violet", hours });
    const name = saved.name as string;
    const copy = `${name} (copy)`;
    const copyOfCopy = `${copy} (copy)`;
    const used = (await api.insert(WORKING_HOURS, { working_hours_name: `Used ${uid()}`, hours })).name as string;
    created.push(name, copy, copyOfCopy, used);
    await createSla(api, used);

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await expect(dialog.getByRole("switch", { name: "Enable agent shifts" })).toHaveCount(0);

    // Desktop drives the menu by keyboard; the phone taps it.
    const options = rowOptions(dialog, name);
    if (viewport) {
      await options.click();
      await page.getByRole("menuitem", { name: "Duplicate" }).click();
    } else {
      await options.focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("menuitem", { name: "Duplicate" })).toBeFocused();
      await page.keyboard.press("Enter");
    }
    await expect(dialog.getByLabel("Name")).toHaveValue(copy);
    const duplicate = await api.get(WORKING_HOURS, copy);
    expect(duplicate.color).toBe("Violet");
    const original = await api.get(WORKING_HOURS, name);
    expect(hoursOf(duplicate)).toEqual(hoursOf(original));
    expect(breaksOf(duplicate)).toEqual(breaksOf(original));

    // The edit view's menu duplicates the saved hours, and asks first when there are unsaved edits.
    await dialog.getByLabel("Name").fill(`${copy} edited`);
    await recordMenu(page, dialog, "Duplicate");
    const unsaved = page.getByRole("dialog", { name: "Unsaved changes" });
    await expect(unsaved).toContainText("Duplicate the saved hours?");
    await unsaved.getByRole("button", { name: "Confirm" }).click();
    await expect(dialog.getByLabel("Name")).toHaveValue(copyOfCopy);
    expect(hoursOf(await api.get(WORKING_HOURS, copyOfCopy))).toEqual(hoursOf(original));

    await dialog.getByRole("button", { name: copyOfCopy, exact: true }).click();

    // A second copy of the same row takes the next free name.
    const copy2 = `${name} (copy 2)`;
    created.push(copy2);
    await rowOptions(dialog, name).click();
    await page.getByRole("menuitem", { name: "Duplicate" }).click();
    await expect(dialog.getByLabel("Name")).toHaveValue(copy2);
    await dialog.getByRole("button", { name: copy2, exact: true }).click();

    await rowOptions(dialog, copy).click();
    await page.getByRole("menuitem", { name: "Delete", exact: true }).click();
    await page.getByRole("menuitem", { name: "Confirm Delete" }).click();
    await expect.poll(() => api.exists(WORKING_HOURS, { name: copy })).toBeFalsy();
    await expect(rowOptions(dialog, copy)).toHaveCount(0);

    await rowOptions(dialog, used).click();
    await page.getByRole("menuitem", { name: "Delete", exact: true }).click();
    await page.getByRole("menuitem", { name: "Confirm Delete" }).click();
    await expect(page.getByText(`1 SLA policy uses "${used}".`)).toBeVisible();
    expect(await api.exists(WORKING_HOURS, { name: used })).toBeTruthy();

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

async function createSla(api: Api, workingHours: string) {
  const name = `SLA ${uid()}`;
  linked.unshift({ doctype: "HD Service Level Agreement", name });
  await api.insert("HD Service Level Agreement", {
    service_level: name,
    // Disabled, so it never applies to tickets other specs raise.
    enabled: 0,
    default_sla: 0,
    priorities: ["Low", "Medium"].map((priority) => ({
      priority,
      response_time: 3600,
      resolution_time: 86400,
      default_priority: priority === "Medium" ? 1 : 0,
    })),
    working_hours: [{ working_hours: workingHours }],
  });
  return name;
}

function breaksOf(doc: { hours: Record<string, string | null>[] }) {
  // REST leaves out empty fields, so a missing break reads as null.
  return doc.hours.map((row) => [row.workday, row.break_start ?? null, row.break_end ?? null]);
}

function hoursOf(doc: { hours: Record<string, string>[] }) {
  return doc.hours.map((row) => [row.workday, row.start_time, row.end_time]);
}

/** The "..." menu button of a Working Hours list row, found by the row's exact name. */
function rowOptions(dialog: Locator, name: string) {
  return dialog
    .getByRole("listitem")
    .filter({ has: dialog.page().getByRole("button", { name, exact: true }) })
    .getByRole("button", { name: "Options" });
}

/** A work day row, found by the value selected in its dropdown. */
function tableRow(dialog: Locator, value: string) {
  return dialog.locator("div.grid").filter({ has: dialog.page().locator(`select option:checked[value="${value}"]`) });
}

async function rowMenu(page: Page, row: Locator, action: string) {
  await row.getByRole("button").click();
  await page.getByRole("menuitem", { name: action, exact: true }).click();
}

/** The edit view's "..." menu, right of Save. */
async function recordMenu(page: Page, dialog: Locator, action: string) {
  await dialog.getByRole("button", { name: "Options" }).click();
  await page.getByRole("menuitem", { name: action, exact: true }).click();
}

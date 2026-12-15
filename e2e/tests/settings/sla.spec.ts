import type { Locator, Page } from "@playwright/test";
import type { Api } from "../../helpers/api";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { openSettings } from "../../helpers/settings";

const SLA = "HD Service Level Agreement";
const HOLIDAYS = "HD Service Holiday List";
const WORKING_HOURS = "HD Working Hours";
const PRIORITIES = ["Low", "Medium", "High", "Urgent"];

usePersona("admin");

const created: { doctype: string; name: string }[] = [];

test.afterEach(async ({ api }) => {
  // SLAs link to holiday lists and working hours, so they go first.
  const records = created.splice(0);
  const ordered = [...records.filter((r) => r.doctype === SLA), ...records.filter((r) => r.doctype !== SLA)];
  for (const { doctype, name } of ordered) {
    if (await api.exists(doctype, { name })) await api.delete(doctype, name);
  }
});

test("an SLA is disabled, duplicated and deleted from the policy list", async ({ page, api }) => {
  const sla = await createSla(api, await createHolidayList(api));
  const copy = `${sla} (Copy)`;
  created.push({ doctype: SLA, name: copy });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "SLA Policies");

  await listRow(dialog, sla).getByRole("switch").click();
  await expect.poll(async () => (await api.get(SLA, sla)).enabled).toBe(0);

  await listRow(dialog, sla).getByRole("button").click();
  await page.getByRole("menuitem", { name: "Duplicate" }).click();
  const duplicate = page.getByRole("dialog", { name: "Duplicate SLA Policy" });
  await expect(duplicate.getByRole("textbox")).toHaveValue(copy);
  await duplicate.getByRole("button", { name: "Duplicate" }).click();
  await expect.poll(() => api.exists(SLA, { name: copy })).toBeTruthy();
  const duplicated = await api.get(SLA, copy);
  expect(duplicated.default_sla).toBe(0);
  expect(duplicated.priorities.map((row) => row.priority).sort()).toEqual([...PRIORITIES].sort());

  await dialog.getByRole("button", { name: copy, exact: true }).click();
  await deleteFromMenu(page, listRow(dialog, copy).getByRole("button"));
  await expect.poll(() => api.exists(SLA, { name: copy })).toBeFalsy();
  await expect(listRow(dialog, sla)).toBeVisible();
});

test("an SLA's targets, working hours and holiday list are edited and saved", async ({ page, api }) => {
  const firstList = await createHolidayList(api);
  const secondList = await createHolidayList(api);
  const morning = await createWorkingHours(api, "Blue", [["Monday", "08:00:00", "17:00:00"]]);
  const evening = await createWorkingHours(api, "Violet", [["Monday", "16:00:00", "00:00:00"]]);
  const sla = await createSla(api, firstList, [morning]);
  await page.goto("/helpdesk/tickets");
  let dialog = await openSettings(page, "SLA Policies");
  await listRow(dialog, sla).getByText(sla, { exact: true }).click();

  await rowMenu(page, tableRow(dialog, "High"), "Edit");
  const targets = page.getByRole("dialog", { name: "Edit response and resolution" });
  await targets.getByText("1 hour", { exact: true }).click();
  const hours = page.locator("div.group", { hasText: "Hrs" }).locator("input");
  await hours.fill("2");
  await hours.press("Tab");
  await targets.getByRole("checkbox", { name: "Set default priority" }).check();
  await targets.getByRole("button", { name: "Save" }).click();
  await deleteFromMenu(page, tableRow(dialog, "Urgent").getByRole("button"));

  // The day table is no longer on the form: the linked working hours replace it.
  await expect(tableRow(dialog, "Monday")).toHaveCount(0);
  const field = dialog.getByRole("group", { name: "Working hours" });
  await expect(field).toContainText(morning);
  await field.getByRole("button", { name: "+ Add" }).click();
  await page.getByRole("menuitem", { name: evening }).click();
  await expectBars(dialog, [`${morning} · 08:00–17:00`, `${evening} · 16:00–00:00`]);

  await dialog.getByRole("button", { name: firstList, exact: true }).click();
  await page.getByText(secondList, { exact: true }).click();
  await page.keyboard.press("Escape");
  const saveRequest = page.waitForRequest((request) => request.url().includes("frappe.client.set_value"));
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  // A stale day table from the open form would unlink a record edited meanwhile.
  expect((await saveRequest).postData()).not.toContain("support_and_resolution");

  await expect.poll(async () => (await api.get(SLA, sla)).holiday_list).toBe(secondList);
  const saved = await api.get(SLA, sla);
  expect(saved.working_hours.map((row) => row.working_hours)).toEqual([morning, evening]);
  const byPriority = Object.fromEntries(saved.priorities.map((row) => [row.priority, row]));
  expect(Object.keys(byPriority).sort()).toEqual(["High", "Low", "Medium"]);
  expect(byPriority.High).toMatchObject({ default_priority: 1, response_time: 7200 });
  expect(byPriority.Medium.default_priority).toBe(0);

  await page.reload();
  dialog = await openSettings(page, "SLA Policies");
  await expect(listRow(dialog, sla)).toContainText(`${morning}${evening}`);
  await listRow(dialog, sla).getByText(sla, { exact: true }).click();
  await expect(dialog.getByRole("group", { name: "Working hours" })).toContainText(`${morning}${evening}`);
  await expectBars(dialog, [`${morning} · 08:00–17:00`, `${evening} · 16:00–00:00`]);
  await expect(dialog.getByRole("button", { name: secondList, exact: true })).toBeVisible();
});

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal), so "phone" is the narrowest width it opens at.
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`the SLA list shows working hours, and the form needs at least one (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const holidays = await createHolidayList(api);
    const hours = await createWorkingHours(api, "Teal", [["Wednesday", "09:00:00", "13:00:00"]]);
    const linked = await createSla(api, holidays, [hours]);
    const unlinked = await createSla(api, holidays);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");

    // Below 768px the chips sit under the policy name, so the column has no header.
    await expect(dialog.getByText("Working hours", { exact: true })).toBeVisible({ visible: !viewport });
    await expect(listRow(dialog, linked)).toContainText(hours);
    await expect(listRow(dialog, unlinked)).toContainText("Not set");

    // A new policy starts with no working hours and no chart.
    await dialog.getByRole("button", { name: "New", exact: true }).click();
    const empty = dialog.getByText("Select working hours to see when the clock runs.");
    await expect(empty).toBeVisible();
    await expect(dialog.getByRole("group", { name: "Working hours" }).getByRole("button", { name: "Select working hours" })).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(dialog.getByText("Select at least one working hours.")).toBeVisible();
    await dialog.getByRole("button", { name: "New SLA Policy" }).click();
    await page.getByRole("button", { name: "Confirm" }).click();

    await listRow(dialog, linked).getByText(linked, { exact: true }).click();
    const field = dialog.getByRole("group", { name: "Working hours" });
    await expectBars(dialog, [`${hours} · 09:00–13:00`], "Wednesday");
    await field.getByRole("button", { name: `Remove ${hours}` }).click();
    await expect(empty).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(dialog.getByText("Select at least one working hours.")).toBeVisible();
    expect((await api.get(SLA, linked)).working_hours.map((row) => row.working_hours)).toEqual([hours]);

    // The empty field opens from any spot, not only from its placeholder text.
    const box = (await field.boundingBox())!;
    await field.click({ position: { x: box.width - 8, y: box.height / 2 } });
    await page.getByRole("menuitem", { name: hours }).click();
    await expect(dialog.getByText("Select at least one working hours.")).toBeHidden();
    await expectBars(dialog, [`${hours} · 09:00–13:00`], "Wednesday");
    const chart = dialog.getByRole("region", { name: "Shift timings" });
    const hidden = await chart.locator("div:has(> [data-day])").evaluate((el) => el.parentElement!.scrollWidth - el.parentElement!.clientWidth);
    expect(hidden).toBeLessThanOrEqual(0);

    // Nothing in the modal scrolls the page sideways; the chart scrolls in its own card.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("a holiday list gets a recurring weekend and its holidays are edited", async ({ page, api }) => {
  const list = await createHolidayList(api);
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Business Holidays");
  await dialog.getByText(list, { exact: true }).click();

  await dialog.getByRole("button", { name: "Add Recurring Holiday" }).click();
  const recurring = page.getByRole("dialog", { name: "Add Recurring Holiday" });
  await recurring.getByRole("combobox").click();
  await page.getByRole("option", { name: "Saturday" }).click();
  await recurring.getByRole("button", { name: "Add Holiday" }).click();
  await expect(page.getByText("Please select at least one repetition option")).toBeVisible();
  await recurring.getByRole("checkbox", { name: "Every week", exact: true }).check();
  await recurring.getByRole("button", { name: "Add Holiday" }).click();
  await expect(dialog.getByText(`There are in total ${daysIn2027(6).length + 1} holidays`)).toBeVisible();

  await rowMenu(page, recurringRow(dialog, "Saturday"), "Edit");
  const editRecurring = page.getByRole("dialog", { name: "Edit Recurring Holiday" });
  await editRecurring.getByRole("checkbox", { name: "Every week", exact: true }).uncheck();
  await editRecurring.getByRole("checkbox", { name: "Every first week" }).check();
  await editRecurring.getByRole("button", { name: "Update Holiday" }).click();
  await expect(recurringRow(dialog, "Saturday")).toContainText("Every first");
  await expect(dialog.getByText("There are in total 13 holidays")).toBeVisible();

  await dialog.getByRole("radio", { name: "List" }).click();
  await rowMenu(page, holidayRow(dialog, "26 Jan 2027"), "Edit");
  const editHoliday = page.getByRole("dialog", { name: "Edit Holiday" });
  await editHoliday.getByPlaceholder("National holiday, etc.").fill("Republic Day, observed");
  await editHoliday.getByRole("button", { name: "Add Holiday" }).click();

  await addHoliday(page, dialog, "2028-01-05", "Out of range");
  await expect(page.getByText(/Holiday date must be between/)).toBeVisible();
  await page.getByRole("dialog", { name: "Add Holiday" }).getByRole("button", { name: "Cancel" }).click();
  await addHoliday(page, dialog, "2027-08-15", "Independence Day");
  await deleteFromMenu(page, holidayRow(dialog, "15 Aug 2027").getByRole("button"));
  await expect(holidayRow(dialog, "15 Aug 2027")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Save", exact: true }).click();

  await expect.poll(async () => JSON.parse((await api.get(HOLIDAYS, list)).recurring_holidays || "[]")).toEqual([
    expect.objectContaining({ day: "Saturday", repetition: expect.objectContaining({ all: false, first: true }) }),
  ]);
  const saved = await api.get(HOLIDAYS, list);
  const weeklyOffs = saved.holidays.filter((row) => row.weekly_off).map((row) => row.holiday_date);
  expect(weeklyOffs.sort()).toEqual(firstOfEachMonth(daysIn2027(6)));
  const others = saved.holidays.filter((row) => !row.weekly_off);
  expect(others.map((row) => [row.holiday_date, row.description])).toEqual([["2027-01-26", "Republic Day, observed"]]);
});

test("a holiday list spanning two years is browsed, duplicated and deleted", async ({ page, api }) => {
  const list = await createHolidayList(api, { to_date: "2028-12-31" });
  const copy = `${list} (Copy)`;
  created.push({ doctype: HOLIDAYS, name: copy });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Business Holidays");
  await dialog.getByText(list, { exact: true }).click();

  await dialog.getByRole("button", { name: /^20\d\d$/ }).click();
  await page.getByText("2028", { exact: true }).click();
  await expect(dialog.getByText("January, 2028")).toBeVisible();
  await dialog.getByRole("button", { name: "2028" }).click();
  await page.getByText("2027", { exact: true }).click();
  await dialog.locator(".bg-surface-yellow-2", { hasText: /^26$/ }).click();
  const editHoliday = page.getByRole("dialog", { name: "Edit Holiday" });
  await expect(editHoliday.getByPlaceholder("National holiday, etc.")).toHaveValue("Republic Day");
  await editHoliday.getByRole("button", { name: "Cancel" }).click();

  await dialog.getByRole("button", { name: list, exact: true }).click();
  await listRow(dialog, list).getByRole("button").click();
  await page.getByRole("menuitem", { name: "Duplicate" }).click();
  const duplicate = page.getByRole("dialog", { name: "Duplicate Holiday List" });
  await expect(duplicate.getByRole("textbox")).toHaveValue(copy);
  await duplicate.getByRole("button", { name: "Duplicate" }).click();
  await expect.poll(() => api.exists(HOLIDAYS, { name: copy })).toBeTruthy();
  expect((await api.get(HOLIDAYS, copy)).holidays.map((row) => row.holiday_date)).toEqual(["2027-01-26"]);

  await dialog.getByRole("button", { name: copy, exact: true }).click();
  await deleteFromMenu(page, listRow(dialog, copy).getByRole("button"));
  await expect.poll(() => api.exists(HOLIDAYS, { name: copy })).toBeFalsy();
});

test("the holiday calendar opens on the list's first year", async ({ page, api }) => {
  const list = await createHolidayList(api, { to_date: "2028-12-31" });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Business Holidays");
  await dialog.getByText(list, { exact: true }).click();
  await expect(dialog.getByText("January, 2027")).toBeVisible();
});

test("every first Sunday includes a month that starts on a Sunday", async ({ page, api }) => {
  const list = await createHolidayList(api);
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Business Holidays");
  await dialog.getByText(list, { exact: true }).click();
  await dialog.getByRole("button", { name: "Add Recurring Holiday" }).click();
  const recurring = page.getByRole("dialog", { name: "Add Recurring Holiday" });
  await recurring.getByRole("combobox").click();
  await page.getByRole("option", { name: "Sunday" }).click();
  await recurring.getByRole("checkbox", { name: "Every first week" }).check();
  await recurring.getByRole("button", { name: "Add Holiday" }).click();
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect
    .poll(async () => (await api.get(HOLIDAYS, list)).holidays.filter((row) => row.weekly_off).map((row) => row.holiday_date).sort())
    .toEqual(firstOfEachMonth(daysIn2027(0)));
});

async function createHolidayList(api: Api, overrides: Record<string, unknown> = {}) {
  const name = `E2E Holidays ${uid()}`;
  created.push({ doctype: HOLIDAYS, name });
  await api.insert(HOLIDAYS, {
    holiday_list_name: name,
    from_date: "2027-01-01",
    to_date: "2027-12-31",
    holidays: [{ holiday_date: "2027-01-26", description: "Republic Day", weekly_off: 0 }],
    ...overrides,
  });
  return name;
}

async function createWorkingHours(api: Api, color: string, days: [string, string, string][]) {
  const saved = await api.insert(WORKING_HOURS, {
    working_hours_name: `E2E Hours ${uid()}`,
    color,
    hours: days.map(([workday, start_time, end_time]) => ({ workday, start_time, end_time })),
  });
  created.push({ doctype: WORKING_HOURS, name: saved.name });
  return saved.name as string;
}

/** An SLA on the given working hours, or on a Mon–Tue day table when none is given. */
async function createSla(api: Api, holidayList: string, workingHours: string[] = []) {
  const name = `E2E SLA ${uid()}`;
  created.push({ doctype: SLA, name });
  await api.insert(SLA, {
    service_level: name,
    holiday_list: holidayList,
    enabled: 1,
    default_sla: 0,
    apply_sla_for_resolution: 1,
    priorities: PRIORITIES.map((priority) => ({
      priority,
      response_time: 3600,
      resolution_time: 86400,
      default_priority: priority === "Medium" ? 1 : 0,
    })),
    working_hours: workingHours.map((working_hours) => ({ working_hours })),
    support_and_resolution: workingHours.length
      ? []
      : ["Monday", "Tuesday"].map((workday) => ({ workday, start_time: "09:00:00", end_time: "17:00:00" })),
  });
  return name;
}

/** The Shift timings chart shows exactly these bars on the day. */
async function expectBars(dialog: Locator, bars: string[], day = "Monday") {
  const row = dialog.locator(`[data-day="${day}"]`);
  await expect(row.getByRole("button")).toHaveCount(bars.length);
  for (const bar of bars) await expect(row.getByRole("button", { name: bar })).toBeVisible();
}

/** A row of the SLA or holiday list, found by its exact name. */
function listRow(dialog: Locator, name: string) {
  return dialog.locator("div.cursor-pointer").filter({ has: dialog.page().getByText(name, { exact: true }) });
}

/** A priority or work day row, found by the value selected in its dropdown. */
function tableRow(dialog: Locator, value: string) {
  return dialog.locator("div.grid").filter({ has: dialog.page().locator(`select option:checked[value="${value}"]`) });
}

/** A recurring holiday row, found by its day. */
function recurringRow(dialog: Locator, day: string) {
  return dialog.locator("div.grid").filter({ has: dialog.page().getByText(day, { exact: true }) });
}

function holidayRow(dialog: Locator, date: string) {
  return dialog.locator("div.grid").filter({ has: dialog.page().getByText(date, { exact: true }) });
}

async function rowMenu(page: Page, row: Locator, action: string) {
  await row.getByRole("button").click();
  await page.getByRole("menuitem", { name: action }).click();
}

async function deleteFromMenu(page: Page, menuButton: Locator) {
  await menuButton.click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("menuitem", { name: "Confirm Delete" }).click();
}

async function addHoliday(page: Page, dialog: Locator, date: string, description: string) {
  await dialog.getByRole("button", { name: "Add Holiday" }).click();
  const modal = page.getByRole("dialog", { name: "Add Holiday" });
  await modal.getByRole("combobox").fill(date);
  await modal.getByRole("combobox").press("Enter");
  await modal.getByPlaceholder("National holiday, etc.").fill(description);
  await modal.getByRole("button", { name: "Add Holiday" }).click();
}

/** Every date in 2027 that falls on a weekday, 0 being Sunday. */
function daysIn2027(weekday: number) {
  const dates: string[] = [];
  for (let day = new Date(Date.UTC(2027, 0, 1)); day.getUTCFullYear() === 2027; day.setUTCDate(day.getUTCDate() + 1)) {
    if (day.getUTCDay() === weekday) dates.push(day.toISOString().slice(0, 10));
  }
  return dates;
}

function firstOfEachMonth(dates: string[]) {
  return dates.filter((date) => Number(date.slice(8)) <= 7);
}

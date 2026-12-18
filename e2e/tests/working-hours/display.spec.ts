import type { Locator, Page } from "@playwright/test";
import type { Api } from "../../helpers/api";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { createThrowawayAgent, openSettings, useAgentShifts } from "../../helpers/settings";

const WORKING_HOURS = "HD Working Hours";
const SLA = "HD Service Level Agreement";
const HOLIDAYS = "HD Service Holiday List";
const PRIORITIES = ["Low", "Medium", "High", "Urgent"];

usePersona("admin");
useAgentShifts();

// SLAs first: they link the working hours, which link the holiday lists.
const created: { doctype: string; name: string }[] = [];

test.afterEach(async ({ api }) => {
  // inactive and unlinked, so other specs never assign to them and the records can go
  for (const agent of await agentNames(api)) {
    await api.update("HD Agent", agent, { is_active: 0, working_hours: [] });
  }
  const order = [SLA, WORKING_HOURS, HOLIDAYS];
  const records = created.splice(0).sort((a, b) => order.indexOf(a.doctype) - order.indexOf(b.doctype));
  for (const { doctype, name } of records) {
    if (await api.exists(doctype, { name })) await api.delete(doctype, name);
  }
});

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal).
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`the list shows solid color dots and the agent count, not the names (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const gray = await createRecord(api, "Gray hours", "Gray", "08:00:00", "17:00:00");
    const agents = await linkAgents(api, gray, 4);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");

    const row = dialog.getByRole("listitem").filter({ hasText: gray });
    const open = row.getByRole("button", { name: gray, exact: true });
    const dot = row.locator(".size-2.rounded-full").first();
    // bg-current: the dot is filled with its own ink color, not the pale bar fill
    const { background, ink } = await dot.evaluate((element) => {
      const style = getComputedStyle(element);
      return { background: style.backgroundColor, ink: style.color };
    });
    expect(background).toBe(ink);
    expect(background).not.toBe("rgba(0, 0, 0, 0)");

    // the "..." menu shows on hover on desktop; a phone has no hover, so it always shows
    const options = row.getByRole("button", { name: "Options" });
    await page.mouse.move(0, 0);
    await expect(options).toHaveCSS("opacity", viewport ? "1" : "0");
    await row.hover();
    await expect(options).toHaveCSS("opacity", "1");

    await expect(row).toContainText("4 agents");
    await expect(row.locator(".user-avatar")).toHaveCount(0);
    for (const agent of agents) await expect(row).not.toContainText(agent);
    await open.focus();
    await page.keyboard.press("Enter");
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue(gray);
  });

  test(`the list marks the record active now, not on a holiday, with its workdays and its break (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const week = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
    // 3 days from today is never today, whatever the site's time zone
    const offDay = week[(new Date().getUTCDay() + 6 + 3) % 7];
    const always = await insertRecord(api, "Always", week.map((workday) => ({ workday, start_time: "00:00:00", end_time: "00:00:00", break_start: "12:00:00", break_end: "12:45:00" })));
    const later = await insertRecord(api, "Later", [{ workday: offDay, start_time: "09:00:00", end_time: "10:00:00" }]);
    // yesterday to tomorrow, so today is a holiday in any site time zone
    const days = [-1, 0, 1].map((offset) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10));
    const holidayList = (
      await api.insert(HOLIDAYS, {
        holiday_list_name: `Holidays ${uid()}`,
        from_date: days[0],
        to_date: days[2],
        holidays: days.map((holiday_date) => ({ holiday_date, description: "Holiday" })),
      })
    ).name as string;
    created.push({ doctype: HOLIDAYS, name: holidayList });
    const holiday = await insertRecord(api, "Holiday", week.map((workday) => ({ workday, start_time: "00:00:00", end_time: "00:00:00" })));
    await api.update(WORKING_HOURS, holiday, { holiday_list: holidayList });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");

    const alwaysRow = dialog.getByRole("listitem").filter({ hasText: always });
    await expect(alwaysRow.getByText("Active now", { exact: true })).toBeVisible();
    await expect(alwaysRow).toContainText("00:00–00:00");
    // the break shows only in the record's form
    await expect(alwaysRow).not.toContainText("Break");
    const laterRow = dialog.getByRole("listitem").filter({ hasText: later });
    await expect(laterRow).toContainText("09:00–10:00");
    await expect(laterRow.getByText("Active now", { exact: true })).toHaveCount(0);
    // the same hours, but today is a holiday: assignment skips it, so no badge
    const holidayRow = dialog.getByRole("listitem").filter({ hasText: holiday });
    await expect(holidayRow).toContainText("00:00–00:00");
    await expect(holidayRow.getByText("Active now", { exact: true })).toHaveCount(0);
    // one highlighted day of seven
    await expect(laterRow.locator("[aria-hidden] > .bg-surface-gray-3")).toHaveCount(1);
  });

  test(`delete says "1 agent uses" and "2 agents and 1 SLA policy use" (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const single = await createRecord(api, "Single", "Blue", "08:00:00", "17:00:00");
    const shared = await createRecord(api, "Shared", "Violet", "16:00:00", "00:00:00");
    const [first, second, third] = await agentIds(api, 3);
    await api.update("HD Agent", first, { is_active: 1, working_hours: [{ working_hours: single }] });
    for (const agent of [second, third]) {
      await api.update("HD Agent", agent, { is_active: 1, working_hours: [{ working_hours: shared }] });
    }
    await createSla(api, [shared]);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");

    await expectDeleteMessage(page, dialog, single, `1 agent uses "${single}". Move it to other working hours first.`);
    await expectDeleteMessage(
      page,
      dialog,
      shared,
      `2 agents and 1 SLA policy use "${shared}". Move them to other working hours first.`,
    );
  });

  test(`the SLA chart legend lists every record with its agent count (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const long = "with a long name for the legend";
    const morning = await createRecord(api, `Morning ${long}`, "Teal", "08:00:00", "17:00:00");
    const evening = await createRecord(api, `Evening ${long}`, "Purple", "16:00:00", "00:00:00");
    const [first, second, third] = await agentIds(api, 3);
    await api.update("HD Agent", first, { is_active: 1, working_hours: [{ working_hours: morning }] });
    for (const agent of [second, third]) {
      await api.update("HD Agent", agent, { is_active: 1, working_hours: [{ working_hours: evening }] });
    }
    const sla = await createSla(api, [morning, evening]);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");
    await dialog.locator("div.cursor-pointer").filter({ has: page.getByText(sla, { exact: true }) }).click();

    const chart = dialog.getByRole("region", { name: "Shift timings" });
    // the form shows the chart once the working hours list has loaded the new records
    await expect(chart).toBeAttached({ timeout: 30_000 });
    for (const [record, count] of [
      [morning, "1 agent"],
      [evening, "2 agents"],
    ]) {
      const item = chart.locator("[data-legend]").filter({ hasText: record });
      // the count first: the legend renders again when the agents load
      await expect(item).toContainText(`· ${count}`);
      const name = item.getByText(record, { exact: true });
      expect(await name.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
    }
    // under the chart, not beside the title
    const sunday = (await chart.locator('[data-day="Sunday"]').boundingBox())!;
    const legend = (await chart.locator("[data-legend]").first().boundingBox())!;
    expect(legend.y).toBeGreaterThanOrEqual(sunday.y + sunday.height);
    // the chart scrolls only sideways
    const box = chart.locator(".overflow-x-auto");
    expect(await box.evaluate((element) => element.scrollHeight - element.clientHeight)).toBe(0);
  });

  test(`a record named "new" opens as that record (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    if (await api.exists(WORKING_HOURS, { name: "new" })) await api.delete(WORKING_HOURS, "new");
    await api.insert(WORKING_HOURS, {
      working_hours_name: "new",
      color: "Green",
      hours: [{ workday: "Monday", start_time: "10:00:00", end_time: "14:00:00" }],
    });
    created.push({ doctype: WORKING_HOURS, name: "new" });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");

    await dialog.getByRole("button", { name: "new", exact: true }).click();
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("new");
    await expect(dialog.getByRole("button", { name: "Options" })).toBeVisible();
    // no policy, so the tab shows no count
    await dialog.getByRole("tab", { name: "SLA policies", exact: true }).click();
    const sla = dialog.getByRole("region", { name: "SLA policies" });
    await expect(sla.getByText("No SLA policy uses these hours.")).toBeVisible();
    await sla.getByRole("button", { name: "SLA Policies" }).click();
    await expect(dialog.getByText("Service Level Agreements (SLAs)")).toBeVisible();
  });
}

test("Settings › Agents on a phone keeps the agent name whole and the working hours under it", async ({ page, api }) => {
  await page.setViewportSize({ width: 640, height: 900 });
  const [agent] = await agentIds(api, 1);
  const name = `Polish Agent ${uid()}`;
  await api.update("HD Agent", agent, { is_active: 1, agent_name: name });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Agents");
  await dialog.getByPlaceholder("Search").fill(name);

  const nameText = dialog.getByText(name, { exact: true });
  await expect(nameText).toBeVisible();
  expect(await nameText.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  const hours = dialog.getByRole("group", { name: `Working hours of ${name}` });
  const [nameBox, hoursBox] = [await nameText.boundingBox(), await hours.boundingBox()];
  expect(hoursBox!.y).toBeGreaterThan(nameBox!.y + nameBox!.height);
});

test("Coverage on a phone opens at the hour of the earliest shift", async ({ page, api }) => {
  await page.setViewportSize({ width: 640, height: 900 });
  await createRecord(api, "Coverage", "Amber", "16:00:00", "00:00:00");
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Working Hours");
  await dialog.getByRole("radio", { name: "Coverage" }).click();

  const chart = dialog.getByRole("region", { name: "Shift timings" });
  // the legend scrolls too; the bars are buttons
  const scroller = chart.locator(".overflow-x-auto:has(button)");
  await expect(chart.getByRole("button").first()).toBeVisible();
  // other specs add records too, so the test reads the earliest bar from the screen
  await expect
    .poll(() =>
      scroller.evaluate((element) => {
        const lefts = [...element.querySelectorAll<HTMLElement>("button")].map((bar) => bar.getBoundingClientRect().left);
        // the day names take 48px and stay in place; the track scrolls under them
        const trackStart = element.getBoundingClientRect().left + 48;
        const hourWidth = (element.scrollWidth - 48) / 24;
        const offset = Math.min(...lefts) - trackStart;
        return offset >= -1 && offset < hourWidth;
      }),
    )
    .toBe(true);
});

async function expectDeleteMessage(page: Page, dialog: Locator, record: string, message: string) {
  await dialog.getByRole("button", { name: new RegExp(record) }).click();
  await dialog.getByRole("button", { name: "Options" }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  const confirm = page.getByRole("dialog", { name: "Cannot delete" });
  await expect(confirm).toContainText(message);
  await confirm.getByRole("button", { name: "OK" }).click();
  await expect(confirm).toBeHidden();
  // the back button carries the record's name
  await dialog.getByRole("button", { name: record, exact: true }).click();
  await expect(dialog.getByRole("button", { name: "New", exact: true })).toBeVisible();
}

async function createRecord(api: Api, prefix: string, color: string, start: string, end: string) {
  return insertRecord(api, prefix, [{ workday: "Monday", start_time: start, end_time: end }], color);
}

async function insertRecord(api: Api, prefix: string, hours: Record<string, string>[], color = "Blue") {
  const saved = await api.insert(WORKING_HOURS, { working_hours_name: `${prefix} ${uid()}`, color, hours });
  created.push({ doctype: WORKING_HOURS, name: saved.name as string });
  return saved.name as string;
}

/** Links `count` agents to a record; returns their names in the list's order (by name). */
async function linkAgents(api: Api, record: string, count: number) {
  const ids = await agentIds(api, count);
  const names: string[] = [];
  for (const [index, agent] of ids.entries()) {
    const name = `Polish ${String.fromCharCode(65 + index)} Longer Agent Name`;
    await api.update("HD Agent", agent, { is_active: 1, agent_name: name, working_hours: [{ working_hours: record }] });
    names.push(name);
  }
  return names;
}

/** The same agents every run: the site lets only 60 new users in an hour. */
async function agentIds(api: Api, count: number) {
  const ids: string[] = [];
  for (let index = 1; index <= count; index++) {
    const email = `wh-display-${index}@example.com`;
    const user = await api.exists("User", { email });
    ids.push(user ? user : ((await createThrowawayAgent(api, email)).name as string));
  }
  return ids;
}

async function agentNames(api: Api) {
  const rows = await api.list("User", { filters: { email: ["like", "wh-display-%@example.com"] } });
  return rows.map((row) => row.name as string);
}

async function createSla(api: Api, workingHours: string[]) {
  const name = `E2E SLA ${uid()}`;
  created.push({ doctype: SLA, name });
  await api.insert(SLA, {
    service_level: name,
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
  });
  return name;
}

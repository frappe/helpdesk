import type { Locator } from "@playwright/test";
import type { Api } from "../../helpers/api";
import { raiseTicket } from "../../helpers/factories";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { openSettings } from "../../helpers/settings";

const SLA = "HD Service Level Agreement";
const WORKING_HOURS = "HD Working Hours";
const HOLIDAYS = "HD Service Holiday List";
const TICKET = "HD Ticket";
const PRIORITIES = ["Low", "Medium", "High", "Urgent"];
const WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

usePersona("admin");

const created: { doctype: string; name: string }[] = [];

test.afterEach(async ({ api }) => {
  // Tickets link to SLAs, and SLAs link to working hours and holiday lists.
  const order = [TICKET, SLA, WORKING_HOURS, HOLIDAYS];
  const records = created.splice(0).sort((a, b) => order.indexOf(a.doctype) - order.indexOf(b.doctype));
  for (const { doctype, name } of records) {
    if (await api.exists(doctype, { name })) await api.delete(doctype, name);
  }
});

test("an SLA on one working hours record copies it, and writing its days unlinks it", async ({ apiAs }) => {
  const manager = await apiAs("manager");
  const record = await createWorkingHours(manager, [["Monday", "09:00:00", "17:00:00"]]);
  const sla = await createSla(manager, [record]);

  expect(daysOf(await manager.get(SLA, sla))).toEqual([["Monday", "9:00:00", "17:00:00"]]);

  await manager.update(WORKING_HOURS, record, {
    hours: [
      { workday: "Monday", start_time: "08:00:00", end_time: "16:00:00" },
      { workday: "Tuesday", start_time: "10:00:00", end_time: "12:00:00" },
    ],
  });
  const synced = await manager.get(SLA, sla);
  expect(daysOf(synced)).toEqual([
    ["Monday", "8:00:00", "16:00:00"],
    ["Tuesday", "10:00:00", "12:00:00"],
  ]);
  expect(synced.working_hours.map((row) => row.working_hours)).toEqual([record]);

  await manager.update(SLA, sla, {
    support_and_resolution: [{ workday: "Friday", start_time: "09:00:00", end_time: "11:00:00" }],
  });
  const unlinked = await manager.get(SLA, sla);
  expect(unlinked.working_hours).toEqual([]);
  expect(daysOf(unlinked)).toEqual([["Friday", "9:00:00", "11:00:00"]]);
});

test("a ticket's response is due in the union of the SLA's working hours", async ({ api, apiAs }) => {
  // Morning and Evening together cover every hour, so a 1 hour response is due 1 hour later.
  const morning = await createWorkingHours(api, WEEK.map((day) => [day, "00:00:00", "12:00:00"]));
  const evening = await createWorkingHours(api, WEEK.map((day) => [day, "12:00:00", "00:00:00"]));
  const subject = `E2E shift ticket ${uid()}`;
  await createSla(api, [morning, evening], { condition: `doc.subject == "${subject}"`, rank: 1 });

  const raised = await raiseTicket(await apiAs("customer"), subject);
  created.push({ doctype: TICKET, name: String(raised.name) });
  const ticket = await api.get(TICKET, String(raised.name));

  expect(time(ticket.response_by) - time(ticket.service_level_agreement_creation)).toBe(3600 * 1000);
});

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal), so "phone" is the narrowest width it opens at.
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`turning an SLA off in the policy list keeps its working hours (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const record = await createWorkingHours(api, [["Wednesday", "09:00:00", "13:00:00"]]);
    const sla = await createSla(api, [record]);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");

    await listRow(dialog, sla).getByRole("switch").click();

    await expect.poll(async () => (await api.get(SLA, sla)).enabled).toBe(0);
    const saved = await api.get(SLA, sla);
    expect(saved.working_hours.map((row) => row.working_hours)).toEqual([record]);
    expect(daysOf(saved)).toEqual([["Wednesday", "9:00:00", "13:00:00"]]);
  });
}

async function createWorkingHours(api: Api, days: [string, string, string][]) {
  const saved = await api.insert(WORKING_HOURS, {
    working_hours_name: `E2E Hours ${uid()}`,
    hours: days.map(([workday, start_time, end_time]) => ({ workday, start_time, end_time })),
  });
  created.push({ doctype: WORKING_HOURS, name: saved.name });
  return saved.name as string;
}

async function createSla(api: Api, workingHours: string[], overrides: Record<string, unknown> = {}) {
  const holidayList = `E2E Holidays ${uid()}`;
  created.push({ doctype: HOLIDAYS, name: holidayList });
  await api.insert(HOLIDAYS, {
    holiday_list_name: holidayList,
    from_date: "2027-01-01",
    to_date: "2027-12-31",
    holidays: [{ holiday_date: "2027-01-26", description: "Republic Day", weekly_off: 0 }],
  });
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
    ...overrides,
  });
  return name;
}

function daysOf(sla: { support_and_resolution: Record<string, string>[] }) {
  return sla.support_and_resolution.map((row) => [row.workday, row.start_time, row.end_time]);
}

function time(value: string) {
  return Date.parse(value.replace(" ", "T"));
}

/** A row of the SLA list, found by its exact name. */
function listRow(dialog: Locator, name: string) {
  return dialog.locator("div.cursor-pointer").filter({ has: dialog.page().getByText(name, { exact: true }) });
}

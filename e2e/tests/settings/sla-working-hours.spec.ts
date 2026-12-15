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

test("an SLA needs working hours, and a script that sends day rows only is refused", async ({ api, apiAs }) => {
  const manager = await apiAs("manager");
  const days = [{ workday: "Monday", start_time: "09:00:00", end_time: "17:00:00" }];
  await expect(createSla(manager, [], { support_and_resolution: days })).rejects.toThrow("Select at least one working hours.");

  // A script that edits an SLA sets its working hours instead.
  const record = await createWorkingHours(manager, [["Monday", "09:00:00", "17:00:00"]]);
  const sla = await createSla(manager, [record]);
  await expect(manager.update(SLA, sla, { working_hours: [] })).rejects.toThrow("Select at least one working hours.");
  const saved = await api.get(SLA, sla);
  expect(saved.working_hours.map((row) => row.working_hours)).toEqual([record]);
  expect(saved).not.toHaveProperty("support_and_resolution");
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

function time(value: string) {
  return Date.parse(value.replace(" ", "T"));
}

/** A row of the SLA list, found by its exact name. */
function listRow(dialog: Locator, name: string) {
  return dialog.locator("div.cursor-pointer").filter({ has: dialog.page().getByText(name, { exact: true }) });
}

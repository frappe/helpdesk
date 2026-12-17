import type { Locator } from "@playwright/test";
import type { Api } from "../../helpers/api";
import { raiseTicket } from "../../helpers/factories";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { createThrowawayAgent, openSettings, useAgentShifts } from "../../helpers/settings";

const SLA = "HD Service Level Agreement";
const WORKING_HOURS = "HD Working Hours";
const HOLIDAYS = "HD Service Holiday List";
const TICKET = "HD Ticket";
const PRIORITIES = ["Low", "Medium", "High", "Urgent"];
const WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

usePersona("admin");
useAgentShifts();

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

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`a chart bar and "Create working hours" ask before they drop unsaved SLA edits (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const first = await createWorkingHours(api, [["Wednesday", "09:00:00", "13:00:00"]]);
    const second = await createWorkingHours(api, [["Wednesday", "14:00:00", "18:00:00"]]);
    const sla = await createSla(api, [first]);
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");
    await listRow(dialog, sla).getByText(sla, { exact: true }).click();
    const field = dialog.getByRole("group", { name: "Working hours" });
    await field.getByRole("button", { name: "+ Add" }).click();
    await page.getByRole("menuitem", { name: second }).click();

    const bar = dialog.locator('[data-day="Wednesday"]').getByRole("button", { name: `${first} · 09:00–13:00` });
    // the settings modal's own "Unsaved changes" confirm, as for its sidebar tabs
    const confirm = page.getByText("Unsaved changes", { exact: true });
    const confirmButton = page.getByRole("button", { name: "Confirm" });
    await bar.click();
    await expect(confirm).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(confirm).toBeHidden();
    await expect(field).toContainText(second);

    await bar.click();
    await confirmButton.click();
    await expect(dialog.getByLabel("Name")).toHaveValue(first);

    // With no working hours on the site, the picker offers to create the first one.
    await page.route(/frappe\.client\.get_list/, (route) => {
      const request = route.request();
      const body = decodeURIComponent(`${request.url()}${request.postData() ?? ""}`).replaceAll("+", " ");
      return body.includes(WORKING_HOURS) ? route.fulfill({ json: { message: [] } }) : route.fallback();
    });
    await page.reload();
    const fresh = await openSettings(page, "SLA Policies");
    await fresh.getByRole("button", { name: "New", exact: true }).click();
    await fresh.getByRole("group", { name: "Working hours" }).getByRole("button", { name: "Select working hours" }).click();
    await page.getByRole("menuitem", { name: "Create working hours" }).click();
    await expect(confirm).toBeVisible();
    await confirmButton.click();
    await expect(fresh.getByText("New working hours")).toBeVisible();
  });

  test(`Back from a holiday list opened in the SLA form asks once (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const record = await createWorkingHours(api, [["Wednesday", "09:00:00", "13:00:00"]]);
    const sla = await createSla(api, [record]);
    const holidayList = (await api.get(SLA, sla)).holiday_list as string;
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");
    await listRow(dialog, sla).getByText(sla, { exact: true }).click();
    await dialog.getByRole("button", { name: holidayList }).click();
    await page.locator("div.cursor-pointer").filter({ hasText: holidayList }).getByRole("button").click();
    await dialog.getByLabel("Name").fill(`${holidayList} edited`);

    await dialog.getByRole("button", { name: `${holidayList} edited` }).first().click();
    await page.getByRole("button", { name: "Confirm" }).click();

    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
    await expect(dialog.getByRole("group", { name: "Working hours" })).toBeVisible();
    expect((await api.get(HOLIDAYS, holidayList)).holiday_list_name).toBe(holidayList);
  });

  test(`working hours linked twice show once, and the picker leaves out picked ones (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const record = await createWorkingHours(api, [["Wednesday", "09:00:00", "13:00:00"]]);
    const other = await createWorkingHours(api, [["Wednesday", "14:00:00", "18:00:00"]]);
    const sla = await createSla(api, [record, record]);
    const warnings: string[] = [];
    page.on("console", (message) => {
      if (message.text().includes("Duplicate keys")) warnings.push(message.text());
    });
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "SLA Policies");
    await listRow(dialog, sla).getByText(sla, { exact: true }).click();

    const field = dialog.getByRole("group", { name: "Working hours" });
    await expect(field.getByRole("button", { name: `Remove ${record}` })).toHaveCount(1);
    await expect(dialog.locator('[data-day="Wednesday"]').getByRole("button")).toHaveCount(1);
    // desktop: the legend stays in the right 60% of the chart card; phone: it may use the full width
    const card = (await dialog.getByRole("region", { name: "Shift timings" }).boundingBox())!;
    const legend = (await dialog.getByRole("region", { name: "Shift timings" }).locator("h2 + div").boundingBox())!;
    expect(legend.x + legend.width).toBeLessThanOrEqual(card.x + card.width - 16 + 1);
    if (!viewport) {
      expect(legend.x).toBeGreaterThanOrEqual(card.x + card.width * 0.4 - 1);
      expect(legend.width).toBeLessThanOrEqual(card.width * 0.6);
    }
    const add = field.getByRole("button", { name: "+ Add" });
    await add.click();
    await expect(page.getByRole("menuitem", { name: other })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: record })).toHaveCount(0);
    // Escape gives the focus back to "+ Add"
    await page.keyboard.press("Escape");
    await expect(add).toBeFocused();
    await add.click();
    await page.getByRole("menuitem", { name: other }).click();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();

    await expect
      .poll(async () => (await api.get(SLA, sla)).working_hours.map((row) => row.working_hours))
      .toEqual([record, other]);
    expect(warnings).toEqual([]);
  });

  test(`a new working hours record whose agents fail to save is updated on the next Save, not inserted again (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const agent = (await createThrowawayAgent(api, `retry-${uid()}@example.com`)) as { name: string; agent_name: string };
    const name = `E2E Hours ${uid()}`;
    try {
      await page.goto("/helpdesk/tickets");
      const dialog = await openSettings(page, "Working Hours");
      await dialog.getByRole("button", { name: "New", exact: true }).click();
      await dialog.getByLabel("Name").fill(name);
      await dialog.getByRole("button", { name: "Add agents" }).click();
      const add = page.getByRole("dialog", { name: "Add agents" });
      await add.getByLabel("Search agents").fill(agent.agent_name);
      await add.getByRole("checkbox", { name: new RegExp(agent.agent_name) }).check();
      await add.getByRole("button", { name: /^Add 1 agent/ }).click();
      await expect(add).toBeHidden();

      let failed = false;
      await page.route(/hd_working_hours\.update_agents/, (route) => {
        if (failed) return route.fallback();
        failed = true;
        const message = JSON.stringify({ message: "Agents not saved" });
        return route.fulfill({ status: 417, json: { exc_type: "ValidationError", _server_messages: JSON.stringify([message]) } });
      });
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Agents not saved")).toBeVisible();
      expect(await api.exists(WORKING_HOURS, { name })).toBe(name);
      // the form now shows the saved record, so Back would not claim it is dropped
      await expect(dialog.getByText("New working hours")).toBeHidden();
      await expect(dialog.getByRole("button", { name: "Options" })).toBeVisible();

      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Working hours saved.")).toBeVisible();
      await expect
        .poll(async () => (await api.get("HD Agent", agent.name)).working_hours.map((row) => row.working_hours))
        .toEqual([name]);
      expect(await api.list(WORKING_HOURS, { filters: { working_hours_name: ["like", `${name}%`] } })).toHaveLength(1);
    } finally {
      // inactive and unlinked, so other specs never assign to it and the record can go
      await api.update("HD Agent", agent.name, { is_active: 0, working_hours: [] });
      if (await api.exists(WORKING_HOURS, { name })) await api.delete(WORKING_HOURS, name);
    }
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

import type { Api } from "../../helpers/api";
import { raiseTicket } from "../../helpers/factories";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { PASSWORD } from "../../helpers/personas";
import { snapshotSettings } from "../../helpers/settings";
import { createTeam, openTicket } from "../../helpers/ticket";

const WEEK = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

usePersona("admin");

const created: { doctype: string; name: string }[] = [];
let restoreSettings: (() => Promise<unknown>) | undefined;

// The switch is off by default, and every test here needs it on.
test.beforeEach(async ({ api }) => {
  restoreSettings = await snapshotSettings(api, ["enable_agent_shifts"]);
  await api.update("HD Settings", "HD Settings", { enable_agent_shifts: 1 });
});

test.afterEach(async ({ api }) => {
  await restoreSettings?.();
  // Tickets stay: deleting the newest ticket gives its number to the next one, and the
  // background cleanup of the deleted ticket then removes the new ticket's assignments.
  // Clear the team so the team can go. Agents link to working hours.
  const order = ["HD Ticket", "HD Team", "HD Agent", "HD Working Hours", "User"];
  const records = created.splice(0).sort((a, b) => order.indexOf(a.doctype) - order.indexOf(b.doctype));
  for (const { doctype, name } of records) {
    if (!(await api.exists(doctype, { name }))) continue;
    if (doctype === "HD Ticket") await api.update(doctype, name, { agent_group: null });
    // A new user's background setup jobs can still lock it for a moment.
    else await expect(() => api.delete(doctype, name)).toPass({ timeout: 30_000 });
  }
});

async function createWorkingHours(api: Api, days: string[], start: string, end: string) {
  const record = await api.insert("HD Working Hours", {
    working_hours_name: `E2E Shift ${uid()}`,
    hours: days.map((workday) => ({ workday, start_time: start, end_time: end })),
  });
  created.push({ doctype: "HD Working Hours", name: record.name });
  return record.name;
}

async function createAgent(api: Api, firstName: string, workingHours: string) {
  const email = `e2e-shift-${uid()}@example.com`;
  const user = await api.insert("User", {
    email,
    first_name: firstName,
    send_welcome_email: 0,
    new_password: PASSWORD,
    roles: [{ role: "Agent" }],
  });
  const agent = await api.insert("HD Agent", {
    user: user.name,
    agent_name: firstName,
    availability: "Active",
    working_hours: [{ working_hours: workingHours }],
  });
  created.push({ doctype: "User", name: user.name }, { doctype: "HD Agent", name: agent.name });
  return { email, user: user.name, name: firstName };
}

// REST reads drop `_assign`, so ask for the column directly.
async function assignees(api: Api, ticket: string): Promise<string[]> {
  const { _assign } = await api.call("frappe.client.get_value", {
    doctype: "HD Ticket",
    filters: { name: ticket },
    fieldname: "_assign",
  });
  return JSON.parse(_assign || "[]");
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 390, height: 844 }],
] as const) {
  test(`a new team ticket goes to the agent on shift, not the one first in the rule (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    // A weekday 3 days from today never works now, whatever the site's time zone.
    const offDay = WEEK[(new Date().getUTCDay() + 3) % 7];
    const offShift = await createWorkingHours(api, [offDay], "09:00:00", "10:00:00");
    const allDay = await createWorkingHours(api, WEEK, "00:00:00", "00:00:00");
    const off = await createAgent(api, `Off ${uid()}`, offShift);
    const on = await createAgent(api, `On ${uid()}`, allDay);

    const team = `E2E Shift Team ${uid()}`;
    // the off-shift agent first, so Round Robin alone would pick them
    await createTeam(api, team, [off.email, on.email]);
    created.push({ doctype: "HD Team", name: team });

    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    await api.update("HD Ticket", ticket.name, { agent_group: team });
    await expect.poll(() => assignees(api, ticket.name)).toEqual([on.user]);

    await openTicket(page, ticket.name);
    await expect(page.getByText(on.name).first()).toBeVisible();
    await expect(page.getByText(off.name)).toHaveCount(0);
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 390, height: 844 }],
] as const) {
  test(`a team ticket still gets an agent when nobody of the team is on shift (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    const offDay = WEEK[(new Date().getUTCDay() + 3) % 7];
    const offShift = await createWorkingHours(api, [offDay], "09:00:00", "10:00:00");
    const first = await createAgent(api, `Off ${uid()}`, offShift);
    const second = await createAgent(api, `Off ${uid()}`, offShift);
    const team = `E2E Off Shift Team ${uid()}`;
    await createTeam(api, team, [first.email, second.email]);
    created.push({ doctype: "HD Team", name: team });

    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    await api.update("HD Ticket", ticket.name, { agent_group: team });
    await expect.poll(() => assignees(api, ticket.name)).toHaveLength(1);
    const [assignee] = await assignees(api, ticket.name);
    const agent = [first, second].find(({ user }) => user === assignee);
    expect(agent).toBeTruthy();

    await openTicket(page, ticket.name);
    await expect(page.getByText(agent!.name).first()).toBeVisible();
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 390, height: 844 }],
] as const) {
  test(`when two agents are on shift, the one whose shift lasts until the ticket is due gets it (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    const { time_zone } = await api.get("System Settings", "System Settings");
    const now = new Date();
    const today = new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: time_zone }).format(now);
    const todayDate = new Intl.DateTimeFormat("en-CA", { timeZone: time_zone }).format(now);
    // Both work now; the first one stops at midnight tonight
    const ending = await createAgent(api, `Ending ${uid()}`, await createWorkingHours(api, [today], "00:00:00", "00:00:00"));
    const staying = await createAgent(api, `Staying ${uid()}`, await createWorkingHours(api, WEEK, "00:00:00", "00:00:00"));
    const team = `E2E Overlap Team ${uid()}`;
    // the ending agent first, so Round Robin alone would pick them
    await createTeam(api, team, [ending.email, staying.email]);
    created.push({ doctype: "HD Team", name: team });

    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    // Low: the first response falls due after today
    await api.update("HD Ticket", ticket.name, { priority: "Low" });
    const { response_by } = await api.get("HD Ticket", ticket.name);
    expect(response_by.slice(0, 10) > todayDate).toBe(true);
    await api.update("HD Ticket", ticket.name, { agent_group: team });
    await expect.poll(() => assignees(api, ticket.name)).toEqual([staying.user]);

    await openTicket(page, ticket.name);
    await expect(page.getByText(staying.name).first()).toBeVisible();
    await expect(page.getByText(ending.name)).toHaveCount(0);
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 390, height: 844 }],
] as const) {
  test(`when nobody is on shift, the agent back before the ticket is due gets it (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    // Low: the first response falls due on a later day
    await api.update("HD Ticket", ticket.name, { priority: "Low" });
    const { response_by } = await api.get("HD Ticket", ticket.name);
    const { time_zone } = await api.get("System Settings", "System Settings");
    const todayDate = new Intl.DateTimeFormat("en-CA", { timeZone: time_zone }).format(new Date());
    const day = (date: string) => new Date(`${date}T00:00:00Z`).getTime() / 86_400_000;
    const daysToDue = day(response_by.slice(0, 10)) - day(todayDate);
    // Both shift days must be later than today and before today comes round again
    expect(daysToDue).toBeGreaterThanOrEqual(1);
    expect(daysToDue).toBeLessThanOrEqual(5);
    const dueDay = new Date(`${response_by.slice(0, 10)}T00:00:00Z`).getUTCDay();

    // Neither works now. "Late" starts the day after the due date, "Back" on the due date.
    const late = await createAgent(api, `Late ${uid()}`, await createWorkingHours(api, [WEEK[(dueDay + 1) % 7]], "00:00:00", "00:00:00"));
    const back = await createAgent(api, `Back ${uid()}`, await createWorkingHours(api, [WEEK[dueDay]], "00:00:00", "00:00:00"));
    const team = `E2E Back Team ${uid()}`;
    // Late first, so Round Robin alone would pick them
    await createTeam(api, team, [late.email, back.email]);
    created.push({ doctype: "HD Team", name: team });

    await api.update("HD Ticket", ticket.name, { agent_group: team });
    await expect.poll(() => assignees(api, ticket.name)).toEqual([back.user]);

    await openTicket(page, ticket.name);
    await expect(page.getByText(back.name).first()).toBeVisible();
    await expect(page.getByText(late.name)).toHaveCount(0);
  });
}

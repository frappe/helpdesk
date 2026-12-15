import { runScheduledJob, type Api } from "../../helpers/api";
import { raiseTicket } from "../../helpers/factories";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { PASSWORD } from "../../helpers/personas";
import { snapshotSettings } from "../../helpers/settings";
import { createTeam, openTicket, runTicketMethod } from "../../helpers/ticket";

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
  // Tickets link to teams, agents link to working hours.
  const order = ["HD Ticket", "HD Team", "Assignment Rule", "HD Agent", "HD Working Hours", "User"];
  const records = created.splice(0).sort((a, b) => order.indexOf(a.doctype) - order.indexOf(b.doctype));
  for (const { doctype, name } of records) {
    if (await api.exists(doctype, { name })) await api.delete(doctype, name);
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
  test(`the shift-end job moves a ticket due before the agent's next shift to a teammate on shift (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    // Yesterday in the site's time zone: the off agent's next shift is about 6 days away.
    const { time_zone } = await api.get("System Settings", "System Settings");
    const today = new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: time_zone }).format(new Date());
    const yesterday = WEEK[(WEEK.indexOf(today) + 6) % 7];
    const off = await createAgent(api, `Off ${uid()}`, await createWorkingHours(api, [yesterday], "09:00:00", "10:00:00"));
    const on = await createAgent(api, `On ${uid()}`, await createWorkingHours(api, WEEK, "00:00:00", "00:00:00"));
    const team = `E2E Shift End Team ${uid()}`;
    await createTeam(api, team, [off.email, on.email]);
    created.push({ doctype: "HD Team", name: team });

    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    // Urgent: the first response falls due within days, before the off agent is back
    await api.update("HD Ticket", ticket.name, { priority: "Urgent" });
    await runTicketMethod(api, ticket.name, "assign_agent", { agent: off.user });
    await api.update("HD Ticket", ticket.name, { agent_group: team });
    expect(await assignees(api, ticket.name)).toContain(off.user);

    await runScheduledJob(api, "helpdesk.helpdesk.shift_assignment.move_tickets_due_before_next_shift");
    await expect.poll(() => assignees(api, ticket.name), { timeout: 30_000 }).toContain(on.user);
    expect(await assignees(api, ticket.name)).not.toContain(off.user);

    await openTicket(page, ticket.name);
    if (viewport) await page.getByRole("tab", { name: "Activity" }).click();
    await expect(
      page
        .getByRole("tabpanel", { name: "Activity" })
        .getByText(
          `moved from ${off.name} to ${on.name}: ${off.name}'s shift ended and the ticket is due before their next shift.`
        )
    ).toBeVisible();
  });
}

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 390, height: 844 }],
] as const) {
  test(`the shift-end job moves a ticket with no team by the rule that assigned it (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    const { time_zone } = await api.get("System Settings", "System Settings");
    const today = new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: time_zone }).format(new Date());
    const yesterday = WEEK[(WEEK.indexOf(today) + 6) % 7];
    const off = await createAgent(api, `Off ${uid()}`, await createWorkingHours(api, [yesterday], "09:00:00", "10:00:00"));
    const on = await createAgent(api, `On ${uid()}`, await createWorkingHours(api, WEEK, "00:00:00", "00:00:00"));
    // A rule tied to no team, as Settings > Assignment Rules makes it
    const rule = await api.insert("Assignment Rule", {
      name: `E2E No Team Rule ${uid()}`,
      document_type: "HD Ticket",
      description: "Not tied to a team",
      assign_condition: "subject == 'never matches'",
      rule: "Round Robin",
      priority: 0,
      assignment_days: WEEK.map((day) => ({ day })),
      users: [{ user: off.user }, { user: on.user }],
    });
    created.push({ doctype: "Assignment Rule", name: rule.name });

    const ticket = await raiseTicket(await apiAs("customer"));
    created.push({ doctype: "HD Ticket", name: ticket.name });
    await api.update("HD Ticket", ticket.name, { priority: "Urgent", agent_group: null });
    // The site's own rules may have assigned it: leave only the off agent, assigned by the rule
    await api.call("frappe.desk.form.assign_to.remove_multiple", {
      doctype: "HD Ticket",
      names: JSON.stringify([ticket.name]),
    });
    await api.call("frappe.desk.form.assign_to.add", {
      doctype: "HD Ticket",
      name: ticket.name,
      assign_to: JSON.stringify([off.user]),
      assignment_rule: rule.name,
    });
    expect(await assignees(api, ticket.name)).toEqual([off.user]);

    await runScheduledJob(api, "helpdesk.helpdesk.shift_assignment.move_tickets_due_before_next_shift");
    await expect.poll(() => assignees(api, ticket.name), { timeout: 30_000 }).toEqual([on.user]);

    await openTicket(page, ticket.name);
    if (viewport) await page.getByRole("tab", { name: "Activity" }).click();
    await expect(
      page
        .getByRole("tabpanel", { name: "Activity" })
        .getByText(
          `moved from ${off.name} to ${on.name}: ${off.name}'s shift ended and the ticket is due before their next shift.`
        )
    ).toBeVisible();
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

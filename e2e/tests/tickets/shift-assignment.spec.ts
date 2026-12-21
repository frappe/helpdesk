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
  test(`a team ticket waits in the team when nobody of the team is on shift (${label})`, async ({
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
    // assignment runs in the save, so the ticket is already settled when the update returns
    await api.update("HD Ticket", ticket.name, { agent_group: team });
    expect(await assignees(api, ticket.name)).toEqual([]);

    await openTicket(page, ticket.name);
    await expect(page.getByText(first.name)).toHaveCount(0);
    await expect(page.getByText(second.name)).toHaveCount(0);
  });
}

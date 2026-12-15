import type { Api } from "../../helpers/api";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { createThrowawayAgent, openSettings } from "../../helpers/settings";

const WORKING_HOURS = "HD Working Hours";

usePersona("manager");

const records: string[] = [];
// One agent per first name for the whole file: the site throttles new users to 60 an hour.
const agents = new Map<string, { name: string; agent_name: string }>();

test.afterEach(async ({ api }) => {
  // inactive and unlinked, so other specs never assign to them and the records can go
  for (const agent of agents.values()) {
    await api.update("HD Agent", agent.name, { is_active: 0, working_hours: [] });
  }
  for (const name of records.splice(0)) {
    if (await api.exists(WORKING_HOURS, { name })) await api.delete(WORKING_HOURS, name);
  }
});

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal).
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`two agents added to working hours show in the count, avatars and coverage (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const morning = await createRecord(api, "Morning", "08:00:00", "17:00:00");
    const evening = await createRecord(api, "Evening", "16:00:00", "00:00:00");
    const ravi = await createAgent(api, "Ravi");
    const asha = await createAgent(api, "Asha");
    await api.update("HD Agent", ravi.name, { working_hours: [{ working_hours: evening }] });

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Working Hours");
    await dialog.getByRole("button", { name: new RegExp(morning) }).click();
    const heading = dialog.getByRole("heading", { name: /^Agents/ });
    await expect(heading).toContainText("· 0");

    await dialog.getByRole("button", { name: "Add agents" }).click();
    const add = page.getByRole("dialog", { name: "Add agents" });
    for (const agent of [ravi, asha]) {
      await add.getByLabel("Search agents").fill(agent.agent_name);
      await add.getByRole("checkbox", { name: new RegExp(agent.agent_name) }).check();
    }
    const note = add.getByRole("status");
    await expect(note).toContainText(`${ravi.agent_name} is also on ${evening}.`);
    await expect(note).toContainText("They keep those hours.");
    await expect(note).not.toContainText(asha.agent_name);
    await add.getByRole("button", { name: "Add 2 agents" }).click();
    await expect(add).toBeHidden();
    await expect(heading).toContainText("· 2");
    await expect(dialog.getByRole("button", { name: `Remove ${asha.agent_name}` })).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();

    await expect.poll(() => linkedHours(api, ravi.name)).toEqual([evening, morning].sort());
    expect(await linkedHours(api, asha.name)).toEqual([morning]);

    await dialog.getByRole("button", { name: morning, exact: true }).click();
    const row = dialog.getByRole("listitem").filter({ hasText: morning });
    await expect(row).toContainText(`${asha.agent_name}, ${ravi.agent_name}`);
    await expect(row.locator(".user-avatar")).toHaveCount(2);

    await dialog.getByRole("radio", { name: "Coverage" }).click();
    await expect(dialog.getByTitle(`${asha.agent_name}, ${ravi.agent_name}`)).toContainText("· 2 agents");
    await expect(dialog.getByTitle(ravi.agent_name, { exact: true })).toContainText("· 1 agent");
  });

  test(`an agent gets two working hours from Settings › Agents (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const morning = await createRecord(api, "Morning", "08:00:00", "17:00:00");
    const evening = await createRecord(api, "Evening", "16:00:00", "00:00:00");
    const nina = await createAgent(api, "Nina");

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Agents");
    await dialog.getByPlaceholder("Search", { exact: true }).fill(nina.agent_name);
    const hours = dialog.getByRole("group", { name: `Working hours of ${nina.agent_name}` });
    await expect(hours).toContainText("Any time");

    for (const record of [morning, evening]) {
      await hours.getByRole("button", { name: "+ Add" }).click();
      await page.getByRole("menuitem", { name: record }).click();
    }
    await expect(hours).not.toContainText("Any time");
    await expect.poll(() => linkedHours(api, nina.name)).toEqual([morning, evening].sort());

    await hours.getByRole("button", { name: `Remove ${morning}` }).click();
    await expect.poll(() => linkedHours(api, nina.name)).toEqual([evening]);

    // linked elsewhere while this list is stale: removing Evening here keeps Morning
    await api.update("HD Agent", nina.name, {
      working_hours: [{ working_hours: evening }, { working_hours: morning }],
    });
    await hours.getByRole("button", { name: `Remove ${evening}` }).click();
    await expect.poll(() => linkedHours(api, nina.name)).toEqual([morning]);
  });
}

async function createRecord(api: Api, prefix: string, start: string, end: string) {
  const saved = await api.insert(WORKING_HOURS, {
    working_hours_name: `${prefix} ${uid()}`,
    hours: [{ workday: "Monday", start_time: start, end_time: end }],
  });
  records.push(saved.name as string);
  return saved.name as string;
}

async function createAgent(api: Api, firstName: string) {
  let agent = agents.get(firstName);
  if (agent) {
    await api.update("HD Agent", agent.name, { is_active: 1 });
  } else {
    agent = (await createThrowawayAgent(api, `${firstName.toLowerCase()}-${uid()}@example.com`)) as { name: string; agent_name: string };
    agents.set(firstName, agent);
  }
  return agent;
}

async function linkedHours(api: Api, agent: string) {
  const doc = await api.get("HD Agent", agent);
  return (doc.working_hours as { working_hours: string }[]).map((row) => row.working_hours).sort();
}

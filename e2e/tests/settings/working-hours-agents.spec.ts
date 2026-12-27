import type { Api } from "../../helpers/api";
import { expect, test, uid, usePersona } from "../../helpers/fixtures";
import { createThrowawayAgent, openSettings, useAgentShifts } from "../../helpers/settings";

const WORKING_HOURS = "HD Working Hours";

usePersona("manager");
useAgentShifts();

const records: string[] = [];
// One agent per first name for the whole file: the site throttles new users to 60 an hour.
const agents = new Map<string, { name: string; agent_name: string; email: string }>();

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
    await dialog.getByRole("tab", { name: /^Agents/ }).click();
    const removeButtons = dialog.getByRole("region", { name: "Agents" }).getByRole("button", { name: /^Remove / });
    await expect(removeButtons).toHaveCount(0);
    // no agents: no search, and the only Add agents button sits in the empty state
    await expect(dialog.getByLabel("Search agents")).toHaveCount(0);
    await expect(dialog.getByRole("button", { name: "Add agents" })).toHaveCount(1);
    await expect(dialog.getByRole("region", { name: "Agents" }).locator(".border-dashed")).toContainText("No agents work these hours.");
    await expect(dialog.getByText("Agents who work these hours.")).toHaveCount(0);

    await dialog.getByRole("button", { name: "Add agents" }).click();
    const add = page.getByRole("dialog", { name: "Add agents" });
    for (const agent of [ravi, asha]) {
      await add.getByLabel("Search agents").fill(agent.agent_name);
      await add.getByRole("checkbox", { name: new RegExp(agent.agent_name) }).check();
    }
    await expect(add.getByText(/is also on/)).toHaveCount(0);
    await add.getByRole("button", { name: "Add 2 agents" }).click();
    await expect(add).toBeHidden();
    await expect(removeButtons).toHaveCount(2);
    await expect(dialog.getByLabel("Search agents")).toBeVisible();
    await expect(dialog.getByText("Agents who work these hours.")).toBeVisible();
    await expect(dialog.getByRole("button", { name: `Remove ${asha.agent_name}` })).toBeVisible();
    // the list starts under the tab bar, shows each row with its email under the name, not the agent's id
    const region = dialog.getByRole("region", { name: "Agents" });
    const tabsBottom = (await dialog.getByRole("tablist").boundingBox())!;
    const regionTop = (await region.boundingBox())!;
    expect(regionTop.y - (tabsBottom.y + tabsBottom.height)).toBeLessThan(40);
    for (const agent of [ravi, asha]) {
      await expect(dialog.getByRole("button", { name: `Remove ${agent.agent_name}` })).toBeInViewport();
      const name = region.getByText(agent.agent_name, { exact: true });
      const email = region.getByText(agent.email, { exact: true });
      await expect(email).toBeVisible();
      expect((await email.boundingBox())!.y).toBeGreaterThan((await name.boundingBox())!.y);
    }
    // the adds wait for Save
    await expect(dialog.getByRole("tab", { name: /^Agents/ })).toContainText("2");
    expect(await linkedHours(api, asha.name)).toEqual([]);
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Working hours saved.")).toBeVisible();
    // the saved state is the new baseline: nothing left to save
    await expect(dialog.getByRole("button", { name: "Save", exact: true })).toBeDisabled();

    await expect.poll(() => linkedHours(api, ravi.name)).toEqual([evening, morning].sort());
    expect(await linkedHours(api, asha.name)).toEqual([morning]);

    await dialog.getByRole("button", { name: morning, exact: true }).click();
    const row = dialog.getByRole("listitem").filter({ hasText: morning });
    await expect(row).not.toContainText(asha.agent_name);
    await expect(row).toContainText("2 agents");

    await dialog.getByRole("radio", { name: "Coverage" }).click();
    const legend = dialog.locator("[data-legend]");
    await expect(legend.filter({ hasText: morning })).toContainText("· 2 agents");
    await expect(legend.filter({ hasText: evening })).toContainText("· 1 agent");
  });

  test(`Settings › Agents shows the first name and "+2", lists all hours on hover (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const names = [
      await createRecord(api, "Morning", "08:00:00", "17:00:00"),
      await createRecord(api, "Evening", "16:00:00", "00:00:00"),
      await createRecord(api, "Weekend", "10:00:00", "18:00:00"),
    ];
    const kenji = await createAgent(api, "Kenji");
    await api.update("HD Agent", kenji.name, { working_hours: names.map((working_hours) => ({ working_hours })) });

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Agents");
    await dialog.getByPlaceholder("Search", { exact: true }).fill(kenji.agent_name);
    const cell = dialog.getByRole("group", { name: `Working hours of ${kenji.agent_name}` });
    await expect(cell).toContainText(names[0]);
    await expect(cell).toContainText("+2");
    await expect(cell).not.toContainText(names[1]);

    await cell.getByRole("button").hover();
    // reka hides its role="tooltip" copy from the a11y tree, so read the visible popper
    const tooltip = page.locator("[data-reka-popper-content-wrapper]");
    for (const name of names) await expect(tooltip).toContainText(name);
    await expect(tooltip).toContainText("Mon 08:00–17:00");
  });

  test(`Settings › Agents filters by working hours, and "Any time" lists agents with none (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const morning = await createRecord(api, "Morning", "08:00:00", "17:00:00");
    const asha = await createAgent(api, "Asha");
    const ravi = await createAgent(api, "Ravi");
    await api.update("HD Agent", asha.name, { working_hours: [{ working_hours: morning }] });

    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Agents");
    const row = (agent: { agent_name: string }) => dialog.getByRole("group", { name: `Working hours of ${agent.agent_name}` });
    const pick = async (from: string, to: string) => {
      await dialog.getByRole("button", { name: from, exact: true }).click();
      await page.getByRole("combobox").last().fill(to);
      await page.getByRole("option", { name: to, exact: true }).click();
    };

    await pick("All working hours", morning);
    await expect(row(asha)).toBeVisible();
    await expect(dialog.getByRole("group", { name: /^Working hours of / })).toHaveCount(1);

    await pick(morning, "Any time");
    const search = dialog.getByPlaceholder("Search", { exact: true });
    await search.fill(ravi.agent_name);
    await expect(row(ravi)).toBeVisible();
    await search.fill(asha.agent_name);
    await expect(dialog.getByText("No matching records")).toBeVisible();

    await pick("Any time", "All working hours");
    await expect(row(asha)).toBeVisible();
  });

  test(`Settings › Agents adds and removes working hours from the checkbox list (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const morning = await createRecord(api, "Morning", "08:00:00", "17:00:00");
    const evening = await createRecord(api, "Evening", "16:00:00", "00:00:00");
    const nina = await createAgent(api, "Nina");

    await page.goto("/helpdesk/tickets");
    let dialog = await openSettings(page, "Agents");
    await dialog.getByPlaceholder("Search", { exact: true }).fill(nina.agent_name);
    // the search reloads after a debounce: a late reload would undo the clicks below
    await expect(dialog.getByRole("group", { name: /^Working hours of / })).toHaveCount(1);
    let cell = dialog.getByRole("group", { name: `Working hours of ${nina.agent_name}` });
    await expect(cell).toContainText("Any time");

    await cell.getByRole("button").click();
    await page.getByRole("checkbox", { name: morning }).check();
    await page.getByRole("checkbox", { name: evening }).check();
    await expect.poll(() => linkedHours(api, nina.name)).toEqual([morning, evening].sort());
    await page.getByRole("checkbox", { name: morning }).uncheck();
    await expect.poll(() => linkedHours(api, nina.name)).toEqual([evening]);
    await expect(page.getByRole("button", { name: "New working hours" })).toBeVisible();
    await page.keyboard.press("Escape");

    await page.reload();
    dialog = await openSettings(page, "Agents");
    await dialog.getByPlaceholder("Search", { exact: true }).fill(nina.agent_name);
    await expect(dialog.getByRole("group", { name: /^Working hours of / })).toHaveCount(1);
    cell = dialog.getByRole("group", { name: `Working hours of ${nina.agent_name}` });
    await expect(cell).toContainText(evening);
    await expect(cell).not.toContainText("Any time");
    await expect(cell).not.toContainText(morning);

    // linked elsewhere while this list is stale: removing Evening here keeps Morning
    await api.update("HD Agent", nina.name, {
      working_hours: [{ working_hours: evening }, { working_hours: morning }],
    });
    await cell.getByRole("button").click();
    await page.getByRole("checkbox", { name: evening }).uncheck();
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
    const email = `${firstName.toLowerCase()}-${uid()}@example.com`;
    agent = { ...((await createThrowawayAgent(api, email)) as { name: string; agent_name: string }), email };
    agents.set(firstName, agent);
  }
  return agent;
}

async function linkedHours(api: Api, agent: string) {
  const doc = await api.get("HD Agent", agent);
  return (doc.working_hours as { working_hours: string }[]).map((row) => row.working_hours).sort();
}

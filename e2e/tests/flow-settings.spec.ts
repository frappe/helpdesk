import type { Locator, Page } from "@playwright/test";
import {
  expect,
  skipGettingStarted,
  test,
  uid,
  usePersona,
} from "../helpers/fixtures";
import { openSettings } from "../helpers/settings";
import { siteHeader } from "../helpers/site";

// Flow is on only with an enabled provider and chat model: each run adds its own model, with a
// fake key, so a parallel run that removes its model can't turn Flow off; both go after the run.
const PROVIDER = "cerebras";
const MODEL = `Helpdesk flow settings spec model ${uid()}`;
const ITEMS = [
  { label: "Models", heading: "Models" },
  { label: "AI agents", heading: "AI agents" },
  { label: "Knowledge", heading: "Knowledge" },
  { label: "Advanced", heading: "Advanced" },
];
const NARROW = { width: 640, height: 800 };
const added: [string, string][] = [];

usePersona("admin");

test.beforeAll(async ({ api }) => {
  if (!(await api.exists("Flow Provider", { name: PROVIDER }))) {
    await api.insert("Flow Provider", {
      provider: PROVIDER,
      api_key: "fake",
      enabled: 1,
    });
    added.unshift(["Flow Provider", PROVIDER]);
  }
  await api.insert("Flow Model", {
    title: MODEL,
    provider: PROVIDER,
    model_id: "cerebras/llama3.1-8b",
    // Own key: Flow counts the model even when an existing provider is disabled
    api_key: "fake",
    enabled: 1,
  });
  added.unshift(["Flow Model", MODEL]);
  expect(await api.callGet<boolean>("frappe.flow.api.is_enabled")).toBe(true);
});

test.afterAll(async ({ api }) => {
  // Flow's own agent may take the added model as its default, which blocks the delete:
  // then disable it, so Flow is off after the run
  for (const [doctype, name] of added)
    await api
      .delete(doctype, name)
      .catch(() => api.update(doctype, name, { enabled: 0 }));
});

// SHOTS=<folder> saves screenshots there
async function shot(page: Page, name: string) {
  if (process.env.SHOTS)
    await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
}

// Frappe Cloud's group has an Advanced item too, so find items in Flow AI's group
function flowItem(dialog: Locator, label: string) {
  return dialog
    .locator("[data-settings-group]")
    .filter({ hasText: "Flow AI" })
    .getByRole("button", { name: label, exact: true });
}

async function openFlowSettings(page: Page, label: string) {
  const dialog = await openSettings(page, "Models");
  await flowItem(dialog, label).click();
  return dialog;
}

test("a System Manager sees the Flow AI group, and each item opens its page", async ({
  page,
}) => {
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Models");
  await expect(dialog.getByText("Flow AI", { exact: true })).toBeVisible();

  for (const { label, heading } of ITEMS) {
    await flowItem(dialog, label).click();
    await expect(
      dialog.getByRole("heading", { name: heading, exact: true }),
    ).toBeVisible();
    await expect(flowItem(dialog, label)).toHaveAttribute(
      "aria-current",
      "page",
    );
    await shot(page, label.replace(" ", "-").toLowerCase());
  }
});

test("Advanced switches between its tabs, and the open tab's text sits under the heading", async ({
  page,
}) => {
  await page.goto("/helpdesk/tickets");
  const dialog = await openFlowSettings(page, "Advanced");
  await expect(
    dialog.getByRole("heading", { name: "Advanced", exact: true }),
  ).toBeVisible();

  const tabs: [string, string | RegExp][] = [
    ["Tools", "Actions agents can take."],
    ["Triggers", "Run an agent when a document changes or on a schedule."],
    ["Memories", "What agents have remembered."],
    ["Chat preferences", "Your preferences and site settings."],
    ["Skills", "Instructions agents can use for specific tasks."],
  ];
  for (const [name, text] of tabs) {
    const tab = dialog.getByRole("tab", { name, exact: true });
    await tab.click();
    await expect(tab).toHaveAttribute("aria-selected", "true");
    // one line of text, between the heading and the tabs
    const line = dialog.getByText(text);
    await expect(line).toHaveCount(1);
    const lineBox = await line.boundingBox();
    const tabBox = await tab.boundingBox();
    expect(lineBox!.y + lineBox!.height).toBeLessThan(tabBox!.y);
  }

  // Helpdesk shows who is signed in, so Chat preferences leaves it out
  await dialog
    .getByRole("tab", { name: "Chat preferences", exact: true })
    .click();
  await expect(
    dialog.getByRole("switch", { name: "Show each step separately" }),
  ).toBeVisible();
  await expect(dialog.getByText("Signed in as")).toHaveCount(0);
});

test("unsaved changes in a Flow form keep Settings open, and switching items asks first", async ({
  page,
}) => {
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "AI agents");
  await dialog.getByRole("button", { name: /^New / }).first().click();
  await dialog
    .getByRole("textbox", { name: "Title" })
    .fill("Unsaved spec agent");

  await page.keyboard.press("Escape");
  await page.mouse.click(5, 5);
  await expect(dialog.getByRole("textbox", { name: "Title" })).toHaveValue(
    "Unsaved spec agent",
  );

  await dialog.getByRole("button", { name: "Models", exact: true }).click();
  // SettingsModal's always-mounted confirm stays under the aria-hidden that opening Settings set
  const confirm = page.getByRole("dialog", {
    name: "Unsaved changes",
    includeHidden: true,
  });
  await expect(confirm).toContainText("Unsaved changes will be lost.");
  await confirm
    .getByRole("button", { name: "Confirm", includeHidden: true })
    .click();
  await expect(confirm).toBeHidden();
  await expect(
    dialog.getByRole("heading", { name: "Models", exact: true }),
  ).toBeVisible();
});

test("an Agent Manager does not see the Flow AI group", async ({ pageAs }) => {
  const page = await pageAs("manager");
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Agents");
  await expect(
    dialog.getByRole("button", { name: "SLA Policies", exact: true }),
  ).toBeVisible();
  for (const label of ["AI agents", "Models", "Knowledge"])
    await expect(
      dialog.getByRole("button", { name: label, exact: true }),
    ).toHaveCount(0);
});

// Below 640px Helpdesk swaps to its phone layout, which has no Settings: this is the narrowest
test("each Flow item opens its page in the narrowest window that has Settings", async ({
  page,
}) => {
  await page.setViewportSize(NARROW);
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "Models");
  for (const { label, heading } of ITEMS) {
    await flowItem(dialog, label).click();
    await expect(
      dialog.getByRole("heading", { name: heading, exact: true }),
    ).toBeVisible();
    await shot(page, `narrow-${label.replace(" ", "-").toLowerCase()}`);
  }
});

test.describe("Flow settings for a user who reads German", () => {
  const USER = `hd-flow-de-${uid()}@example.com`;
  const PASSWORD = "Flow-settings-de-7q!"; // the site refuses a common one
  // neither app's de.po has these, so the spec adds them as site translations
  const TRANSLATIONS = [
    ["AI agents", "KI-Agenten"],
    ["Helper model", "Hilfsmodell"],
  ];
  const cleanup: [string, string][] = [];
  // a new user's name is a random ID, not its email
  let userName = "";

  test.beforeAll(async ({ api }) => {
    const user = await api.insert("User", {
      email: USER,
      first_name: "HD DE",
      language: "de",
      new_password: PASSWORD,
      send_welcome_email: 0,
      roles: [{ role: "System Manager" }, { role: "Agent" }],
    });
    cleanup.unshift(["User", user.name]);
    userName = user.name;
    const agent = await api.insert("HD Agent", {
      user: user.name,
      agent_name: "HD DE",
      is_active: 1,
    });
    cleanup.unshift(["HD Agent", agent.name]);
    for (const [source_text, translated_text] of TRANSLATIONS) {
      const row = await api.insert("Translation", {
        language: "de",
        source_text,
        translated_text,
      });
      cleanup.unshift(["Translation", row.name]);
    }
  });

  test.afterAll(async ({ api }) => {
    for (const [doctype, name] of cleanup) await api.delete(doctype, name);
  });

  test("the Flow headings, tabs and field labels show in German", async ({
    browser,
    baseURL,
  }) => {
    const context = await browser.newContext({
      baseURL,
      extraHTTPHeaders: siteHeader(),
    });
    try {
      const login = await context.request.post("/api/method/login", {
        form: { usr: USER, pwd: PASSWORD },
      });
      expect(login.ok()).toBeTruthy();
      const page = await context.newPage();
      await skipGettingStarted(page, userName);
      await page.goto("/helpdesk/tickets");
      await page.getByRole("button", { name: "Helpdesk", exact: true }).click();
      await page.getByRole("menuitem", { name: "Einstellungen" }).click();
      const dialog = page.getByRole("dialog");

      await dialog
        .getByRole("button", { name: "KI-Agenten", exact: true })
        .click();
      await expect(
        dialog.getByRole("heading", { name: "KI-Agenten", exact: true }),
      ).toBeVisible();
      // the shared list's own label, from frappe's de.po
      await expect(
        dialog.getByRole("button", { name: "Neu agent" }),
      ).toBeVisible();
      await shot(page, "german-agents");

      await flowItem(dialog, "Fortgeschritten").click();
      for (const name of ["Fertigkeiten", "Werkzeuge"])
        await expect(
          dialog.getByRole("tab", { name, exact: true }),
        ).toBeVisible();
      // Chat preferences, last: Crowdin has no German for its name yet
      await dialog.getByRole("tab").last().click();
      await expect(
        dialog.getByText("Hilfsmodell", { exact: true }),
      ).toBeVisible();
      await expect(
        dialog.getByText("Helper model", { exact: true }),
      ).toHaveCount(0);
      await shot(page, "german-general");
    } finally {
      await context.close();
    }
  });
});

test.describe("Flow records in Helpdesk", () => {
  const run = uid();
  const HELPDESK_AGENT = `Spec helpdesk agent ${run}`;
  const SITE_AGENT = `Spec site agent ${run}`;
  const FRAPPE_AGENT = `Spec frappe agent ${run}`;
  const OTHER_AGENT = `Spec other app agent ${run}`;

  test.beforeAll(async ({ api }) => {
    for (const [title, app] of [
      [HELPDESK_AGENT, "helpdesk"],
      [SITE_AGENT, ""],
      [FRAPPE_AGENT, "frappe"],
      [OTHER_AGENT, "whatsapp"],
    ]) {
      // named by title, so the title is the record's name too
      await api.insert("Flow Agent", {
        title,
        model: MODEL,
        instructions: "Answer in the spec.",
        enabled: 1,
      });
      // only an app's own code may insert a row with an app; a later write may set it
      if (app) await api.update("Flow Agent", title, { app });
    }
  });

  test.afterAll(async ({ api }) => {
    // the delete test removes one already
    for (const name of [HELPDESK_AGENT, SITE_AGENT, FRAPPE_AGENT, OTHER_AGENT])
      if (await api.exists("Flow Agent", { name }))
        await api.delete("Flow Agent", name);
  });

  async function openAgents(page: Page) {
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "AI agents");
    await expect(
      dialog.getByRole("button", { name: "New agent" }),
    ).toBeVisible();
    return dialog;
  }

  test("AI agents shows one loader in one place while Flow and the list load", async ({
    page,
  }) => {
    await page.goto("/helpdesk/tickets");
    // each request waits until the test lets it through
    const gates = new Map<string, () => void>();
    for (const method of [
      "frappe.flow.api.api.boot",
      "frappe.client.get_list",
    ]) {
      const held = new Promise<void>((resolve) => gates.set(method, resolve));
      await page.route(`**/api/method/${method}`, async (route) => {
        await held;
        await route.continue();
      });
    }
    const dialog = await openSettings(page, "AI agents");
    const loader = dialog.getByText("Loading…");
    await expect(
      dialog.getByRole("heading", { name: "AI agents" }),
    ).toBeVisible();
    await expect(loader).toHaveCount(1);
    // in the middle of the whole page, as Helpdesk's EmptyState, not at its top
    const middle = await loader.evaluate((el) => {
      const page = (
        el.parentElement!.offsetParent as HTMLElement
      ).getBoundingClientRect();
      const box = el.getBoundingClientRect();
      return (box.top + box.bottom) / 2 - (page.top + 22 + page.bottom) / 2;
    });
    expect(Math.abs(middle)).toBeLessThan(4);
    const top = (await loader.boundingBox())!.y;
    // Flow is in, the list is not: the same heading and loader stay
    gates.get("frappe.flow.api.api.boot")!();
    await expect(
      dialog.getByRole("button", { name: "New agent" }),
    ).toBeVisible();
    await expect(loader).toHaveCount(1);
    expect((await loader.boundingBox())!.y).toBe(top);
    gates.get("frappe.client.get_list")!();
    await expect(
      dialog.getByText(HELPDESK_AGENT, { exact: true }),
    ).toBeVisible();
  });

  async function openAgent(page: Page, title: string) {
    const dialog = await openAgents(page);
    await dialog.getByText(title, { exact: true }).click();
    await expect(dialog.getByRole("heading", { name: title })).toBeVisible();
    return dialog;
  }

  test("the agent list shows Helpdesk's, Frappe's and the site's agents, not another app's, and no note about them", async ({
    page,
  }) => {
    const dialog = await openAgents(page);
    await expect(
      dialog.getByText(HELPDESK_AGENT, { exact: true }),
    ).toBeVisible();
    await expect(dialog.getByText(SITE_AGENT, { exact: true })).toBeVisible();
    await expect(dialog.getByText(FRAPPE_AGENT, { exact: true })).toBeVisible();
    await expect(dialog.getByText(OTHER_AGENT, { exact: true })).toHaveCount(0);
    await expect(dialog.getByText("show in Flow")).toHaveCount(0);
  });

  test("a list row's switch asks before it turns off, saves, and a reload keeps it", async ({
    page,
    api,
  }) => {
    let dialog = await openAgents(page);
    const toggle = () =>
      dialog.getByRole("switch", { name: `${SITE_AGENT} on` });
    const confirm = page.getByRole("dialog").filter({
      has: page.getByRole("heading", { name: `Turn off ${SITE_AGENT}` }),
    });
    await expect(toggle()).toHaveAttribute("aria-checked", "true");

    await toggle().click();
    await expect(confirm).toContainText(
      "This agent stops answering until you turn it on again.",
    );
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await expect(confirm).toHaveCount(0);
    await expect(toggle()).toHaveAttribute("aria-checked", "true");
    expect((await api.get("Flow Agent", SITE_AGENT)).enabled).toBe(1);

    await toggle().click();
    await shot(page, "turn-off-confirm");
    await confirm.getByRole("button", { name: "Turn off" }).click();
    await expect(confirm).toHaveCount(0);
    await expect
      .poll(async () => (await api.get("Flow Agent", SITE_AGENT)).enabled)
      .toBe(0);

    await page.reload();
    dialog = await openAgents(page);
    await expect(toggle()).toHaveAttribute("aria-checked", "false");

    // turning on asks nothing
    await toggle().click();
    await expect
      .poll(async () => (await api.get("Flow Agent", SITE_AGENT)).enabled)
      .toBe(1);
    await expect(confirm).toHaveCount(0);
  });

  test("an agent's change saves and survives a reload, and Delete asks above Settings", async ({
    page,
    api,
  }) => {
    const name = HELPDESK_AGENT;
    let dialog = await openAgent(page, HELPDESK_AGENT);
    const description = () =>
      dialog.getByRole("textbox", { name: "Description" });
    await description().fill("Changed in the spec.");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved", { exact: true })).toBeVisible();
    expect((await api.get("Flow Agent", name)).description).toBe(
      "Changed in the spec.",
    );

    await page.reload();
    dialog = await openAgent(page, HELPDESK_AGENT);
    await expect(description()).toHaveValue("Changed in the spec.");

    await dialog.getByRole("button", { name: "More actions" }).click();
    await page.getByRole("menuitem", { name: "Delete" }).click();
    // a click lands only on the top element, so the confirm must sit above Settings
    await page
      .getByRole("button", { name: "Delete", exact: true })
      .last()
      .click();
    await expect(page.getByText("Deleted", { exact: true })).toBeVisible();
    await expect(dialog.getByText(HELPDESK_AGENT, { exact: true })).toHaveCount(
      0,
    );
    expect(await api.exists("Flow Agent", { name })).toBeUndefined();
  });

  test("a new script tool loads its code editor", async ({ page }) => {
    await page.goto("/helpdesk/tickets");
    const dialog = await openFlowSettings(page, "Advanced");
    await dialog.getByRole("tab", { name: "Tools", exact: true }).click();
    await dialog.getByRole("button", { name: "New tool" }).click();
    await dialog.getByRole("combobox", { name: "Type", exact: true }).click();
    await page.getByRole("option", { name: "Script", exact: true }).click();
    await expect(dialog.locator(".cm-editor")).toBeVisible();
    // a second @codemirror/language copy leaves the code without colour spans
    await dialog.locator(".cm-content").click();
    await page.keyboard.type("def f(): return 1");
    await expect(
      dialog.locator(".cm-line span[class]", { hasText: "def" }),
    ).toBeVisible();
  });

  test("a saved script tool shows Unavailable on the list with no reload", async ({
    page,
    api,
  }) => {
    test.skip(
      !(
        await api.call<string[]>(
          "frappe.flow.doctype.flow_tool.flow_tool.unavailable_tools",
        )
      ).length,
      "Server scripts are on, so a script tool can run and shows no badge",
    );
    const title = `Spec script tool ${run}`;
    const slug = `spec_script_tool_${run}`;
    try {
      await page.goto("/helpdesk/tickets");
      const dialog = await openFlowSettings(page, "Advanced");
      await dialog.getByRole("tab", { name: "Tools", exact: true }).click();
      await dialog.getByRole("button", { name: "New tool" }).click();
      await dialog.getByRole("textbox", { name: "Title" }).fill(title);
      await dialog.getByRole("textbox", { name: "Function name" }).fill(slug);
      await dialog.getByRole("combobox", { name: "Type", exact: true }).click();
      await page.getByRole("option", { name: "Script", exact: true }).click();
      await dialog
        .getByRole("textbox", { name: "Description (for the model)" })
        .fill("Returns one.");
      await dialog.locator(".cm-content").click();
      await page.keyboard.type("def main(): return 1");
      await dialog.getByRole("button", { name: "Create", exact: true }).click();
      await expect(
        page
          .getByRole("region", { name: /^Notifications/ })
          .getByText("Created", { exact: true }),
      ).toBeVisible();

      await dialog.getByRole("button", { name: /^Back:/ }).click();
      const row = dialog.getByRole("listitem").filter({ hasText: title });
      await expect(row.getByText("Unavailable", { exact: true })).toBeVisible();
      await shot(page, "tool-unavailable");
    } finally {
      if (await api.exists("Flow Tool", { name: slug }))
        await api.delete("Flow Tool", slug);
    }
  });

  test("the provider menu and the connect flow sit above Settings, and a typed key keeps it open", async ({
    page,
  }) => {
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Models");
    await dialog
      .getByRole("button", { name: / settings$/ })
      .first()
      .click();
    const item = page.getByRole("menuitem").first();
    await expect(item).toBeVisible();
    // checks the menu takes the click, without running the item
    await item.click({ trial: true });
    await page.keyboard.press("Escape");
    await expect(item).toBeHidden();

    await dialog
      .getByRole("button", { name: "Connect provider" })
      .first()
      .click();
    const tile = dialog.getByRole("button", { name: /^Mistral/ });
    await expect(tile).toBeVisible();
    const icons = await dialog
      .locator("button img")
      .evaluateAll((images) =>
        images.map((image) => (image as HTMLImageElement).naturalWidth),
      );
    expect(icons.length).toBeGreaterThan(5);
    expect(icons.every((width) => width > 0)).toBe(true);
    await shot(page, "connect-tiles");

    await tile.click();
    const key = dialog.getByLabel("API key", { exact: true });
    await key.fill("spec-unsaved-key");
    await page.mouse.click(5, 5);
    await expect(key).toHaveValue("spec-unsaved-key");
  });

  test("Show each step separately saves to the user's prefs and survives a reload, with no Theme", async ({
    page,
    api,
  }) => {
    async function openGeneral() {
      await page.goto("/helpdesk/tickets");
      const dialog = await openFlowSettings(page, "Advanced");
      await dialog
        .getByRole("tab", { name: "Chat preferences", exact: true })
        .click();
      return dialog;
    }
    let dialog = await openGeneral();
    const toggle = () =>
      dialog.getByRole("switch", { name: "Show each step separately" });
    const was = (await toggle().getAttribute("aria-checked")) === "true";
    await expect(dialog.getByText("Theme", { exact: true })).toHaveCount(0);

    try {
      const saved = page.waitForResponse(
        (response) =>
          response.url().includes("frappe.flow.api.api.set_prefs") &&
          response.ok(),
      );
      await toggle().click();
      await saved;

      await page.reload();
      dialog = await openGeneral();
      await expect(toggle()).toHaveAttribute("aria-checked", String(!was));
    } finally {
      await api.call("frappe.flow.api.api.set_prefs", {
        prefs: { separateToolCalls: was },
      });
    }
  });
});

// Flow's lists and record headers match Helpdesk's SLA Policies
test.describe("Flow settings look in Helpdesk", () => {
  const run = uid();
  // 10 rows: the search shows only on a list longer than 9
  const SKILLS = Array.from(
    { length: 10 },
    (_, i) => `Look spec skill ${run} ${String(i + 1).padStart(2, "0")}`,
  );
  const AGENT = `Look spec agent ${run}`;

  test.beforeAll(async ({ api }) => {
    for (const title of SKILLS) {
      await api.insert("Flow Skill", {
        title,
        description: "Used by the look spec.",
        instructions: "Say hello.",
        enabled: 1,
      });
      await api.update("Flow Skill", title, { app: "helpdesk" });
    }
    await api.insert("Flow Agent", {
      title: AGENT,
      model: MODEL,
      instructions: "Answer in the spec.",
      enabled: 1,
    });
    await api.update("Flow Agent", AGENT, { app: "helpdesk" });
  });

  test.afterAll(async ({ api }) => {
    // a partial seed leaves gaps; the agent goes first so it never blocks the model delete
    if (await api.exists("Flow Agent", { name: AGENT }))
      await api.delete("Flow Agent", AGENT);
    for (const name of SKILLS)
      if (await api.exists("Flow Skill", { name }))
        await api.delete("Flow Skill", name);
  });

  async function openSkills(page: Page) {
    await page.goto("/helpdesk/tickets");
    const dialog = await openFlowSettings(page, "Advanced");
    await dialog.getByRole("tab", { name: "Skills", exact: true }).click();
    await expect(dialog.getByText(SKILLS[0], { exact: true })).toBeVisible();
    return dialog;
  }

  async function openAgents(page: Page) {
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "AI agents");
    await expect(dialog.getByText(AGENT, { exact: true })).toBeVisible();
    return dialog;
  }

  const fontSize = (locator: Locator) =>
    locator.evaluate((el) => getComputedStyle(el).fontSize);

  // Helpdesk's badge empty state: a 58px circle, in the middle of the whole page, 22px down from
  // its top, as Helpdesk's own EmptyState
  async function expectEmptyBadge(dialog: Locator) {
    const empty = dialog.locator("[data-empty-state]");
    const circle = empty.locator("> div").first();
    await expect(circle).toHaveCSS("border-top-left-radius", "9999px");
    await expect(circle).toHaveCSS("width", "58px");
    const at = await empty.evaluate((el) => {
      const page = (
        el.parentElement!.offsetParent as HTMLElement
      ).getBoundingClientRect();
      const kids = [...el.children].map((kid) => kid.getBoundingClientRect());
      return {
        top: page.top,
        bottom: page.bottom,
        first: kids[0].top,
        last: kids[kids.length - 1].bottom,
      };
    });
    expect(
      Math.abs((at.first + at.last) / 2 - (at.top + 22 + at.bottom) / 2),
    ).toBeLessThan(4);
    expect(at.first).toBeGreaterThanOrEqual(at.top);
    expect(at.last).toBeLessThanOrEqual(at.bottom);
  }

  for (const [viewport, size] of [
    ["desktop", { width: 1440, height: 900 }],
    ["narrow", NARROW],
  ] as const) {
    test.describe(viewport, () => {
      test.use({ viewport: size });

      test("an empty list says so, and has no search", async ({
        page,
        api,
      }) => {
        test.skip(
          (await api.list("Flow Trigger", { limit: 1 })).length > 0,
          "the site has triggers, so the list is not empty",
        );
        await page.goto("/helpdesk/tickets");
        const dialog = await openFlowSettings(page, "Advanced");
        await dialog
          .getByRole("tab", { name: "Triggers", exact: true })
          .click();
        await expect(
          dialog.getByText("No triggers found", { exact: true }),
        ).toBeVisible();
        await expect(
          dialog.getByText("Add one to get started.", { exact: true }),
        ).toBeVisible();
        await expect(dialog.getByPlaceholder("Search")).toHaveCount(0);
        await expectEmptyBadge(dialog);
        await shot(page, `look-empty-${viewport}`);
      });

      test("before Flow is set up, the group has only Set up, the chat's first run, and Models once a model answers", async ({
        page,
      }) => {
        // Flow stays on only while a model exists, so Flow off and the server's side of the
        // first run are stubbed; adding the model turns Flow on
        let on = false;
        await page.route("**/api/method/frappe.flow.api.is_enabled*", (route) =>
          route.fulfill({ json: { message: on } }),
        );
        await page.route(
          "**/api/method/frappe.flow.api.api.boot*",
          async (route) => {
            const boot = (await (await route.fetch()).json()).message;
            if (!on)
              Object.assign(boot, {
                models: [],
                providers: [],
                site_key: false,
              });
            await route.fulfill({ json: { message: boot } });
          },
        );
        await page.route(
          "**/api/method/frappe.flow.api.setup.connect*",
          (route) => route.fulfill({ json: { message: { ok: true } } }),
        );
        await page.route("**/*.get_provider_models*", (route) =>
          route.fulfill({ json: { message: ["openai/gpt-test"] } }),
        );
        await page.route(
          "**/api/method/frappe.flow.api.setup.add_model*",
          (route) => {
            on = true;
            return route.fulfill({
              json: { message: { check: { ok: true } } },
            });
          },
        );
        await page.goto("/helpdesk/tickets");
        await page.getByRole("button", { name: "Helpdesk", exact: true }).click();
        await page.getByRole("menuitem", { name: "Settings" }).click();
        const dialog = page.getByRole("dialog");
        for (const label of ["Models", "AI agents", "Knowledge"])
          await expect(
            dialog.getByRole("button", { name: label, exact: true }),
          ).toHaveCount(0);
        await dialog
          .getByRole("button", { name: "Set up", exact: true })
          .click();
        await expect(
          dialog.getByRole("heading", {
            name: /^(Hello|Good (morning|afternoon|evening)), /,
          }),
        ).toBeVisible();
        await expect(
          dialog.getByText("Connect a provider to get started.", {
            exact: true,
          }),
        ).toBeVisible();
        await expect(dialog.getByText("Choose a provider")).toBeVisible();
        await shot(page, `set-up-${viewport}`);

        // a custom provider is a server's address, with a way back to the list
        await dialog.getByRole("button", { name: "More providers" }).click();
        await dialog.getByRole("button", { name: "Custom provider" }).click();
        await expect(dialog.getByLabel("Server URL")).toBeVisible();
        await dialog.getByRole("button", { name: "Back", exact: true }).click();

        await dialog.getByRole("button", { name: /^ChatGPT/ }).click();
        await dialog.locator('input[type="password"]').fill("sk-proj-test");
        await dialog
          .getByRole("button", { name: "Connect", exact: true })
          .click();
        await expect(dialog.getByText("Pick a ChatGPT model")).toBeVisible();
        await shot(page, `set-up-pick-model-${viewport}`);
        await dialog.getByRole("combobox").click();
        await page.getByRole("option", { name: /gpt-test/ }).click();

        await expect(
          dialog.getByRole("heading", { name: "Models", level: 2 }),
        ).toBeVisible();
        await expect(
          dialog.getByRole("button", { name: "Set up", exact: true }),
        ).toHaveCount(0);
        await expect(
          dialog.getByRole("button", { name: "AI agents", exact: true }),
        ).toBeVisible();
      });

      test("a long list searches at full width, says when nothing matches, and clears with its x", async ({
        page,
      }) => {
        const dialog = await openSkills(page);
        const search = dialog.getByPlaceholder("Search");
        await expect(search).toBeVisible();
        const box = (await search.boundingBox())!;
        const row = (await dialog
          .getByRole("listitem")
          .filter({ hasText: SKILLS[0] })
          .boundingBox())!;
        // the row's hover background runs 8px past the text edges on each side
        expect(Math.abs(box.x - (row.x + 8))).toBeLessThan(2);
        expect(
          Math.abs(box.x + box.width - (row.x + row.width - 8)),
        ).toBeLessThan(2);
        await shot(page, `look-search-${viewport}`);

        await search.fill("zz-no-such-skill");
        await expect(
          dialog.getByText("No skills found", { exact: true }),
        ).toBeVisible();
        await expect(
          dialog.getByText("Try a different search.", { exact: true }),
        ).toBeVisible();
        await shot(page, `look-no-match-${viewport}`);

        await dialog.getByRole("button", { name: "Clear search" }).click();
        await expect(search).toHaveValue("");
        await expect(
          dialog.getByText(SKILLS[0], { exact: true }),
        ).toBeVisible();

        // a long search stops before the x, and the x clears by keyboard back into the search
        await search.fill(`zz ${"a long search ".repeat(12)}`);
        const clear = dialog.getByRole("button", { name: "Clear search" });
        const end = await search.evaluate(
          (el) =>
            el.getBoundingClientRect().right -
            parseFloat(getComputedStyle(el).paddingRight),
        );
        const x = (await clear.boundingBox())!;
        expect(end).toBeLessThanOrEqual(x.x + 1);
        // the x's hover and focus ring leave the field's border showing on every side
        const field = (await search.boundingBox())!;
        expect(x.y).toBeGreaterThan(field.y + 1);
        expect(x.y + x.height).toBeLessThan(field.y + field.height - 1);
        expect(x.x + x.width).toBeLessThan(field.x + field.width - 1);
        await shot(page, `look-long-search-${viewport}`);
        await clear.focus();
        await clear.press("Enter");
        await expect(search).toHaveValue("");
        await expect(search).toBeFocused();
      });

      test("an agent's back title is as big as the list title", async ({
        page,
      }) => {
        const dialog = await openAgents(page);
        const listSize = await fontSize(
          dialog.getByRole("heading", { name: "AI agents", exact: true }),
        );
        await dialog.getByText(AGENT, { exact: true }).click();
        const back = dialog.getByRole("button", { name: `Back: ${AGENT}` });
        await expect(back).toBeVisible();
        expect(await fontSize(back)).toBe(listSize);
      });

      test("an agent's Enabled is a header switch, Unsaved follows the heading, and Save keeps it off", async ({
        page,
        api,
      }) => {
        try {
          let dialog = await openAgents(page);
          await dialog.getByText(AGENT, { exact: true }).click();
          const back = () =>
            dialog.getByRole("button", { name: `Back: ${AGENT}` });
          const enabled = () =>
            dialog.getByRole("switch", { name: "Enabled", exact: true });
          const save = dialog.getByRole("button", {
            name: "Save",
            exact: true,
          });
          await expect(enabled()).toHaveAttribute("aria-checked", "true");
          await expect(save).toBeDisabled();
          expect((await enabled().boundingBox())!.x).toBeLessThan(
            (await save.boundingBox())!.x,
          );
          await expect(
            dialog.locator("form").getByText("Enabled", { exact: true }),
          ).toHaveCount(0);
          await shot(page, `look-record-${viewport}`);

          await enabled().click();
          const unsaved = dialog.getByText("Unsaved", { exact: true });
          await expect(unsaved).toBeVisible();
          const title = (await back().boundingBox())!;
          const badge = (await unsaved.boundingBox())!;
          expect(badge.x).toBeGreaterThan(title.x + title.width - 1);
          expect(badge.x - (title.x + title.width)).toBeLessThan(24);
          expect(
            Math.abs(badge.y + badge.height / 2 - (title.y + title.height / 2)),
          ).toBeLessThan(3);
          await shot(page, `look-record-dirty-${viewport}`);

          await page.mouse.click(5, 5);
          await expect(back()).toBeVisible();

          await save.click();
          await expect(unsaved).toHaveCount(0);
          await expect
            .poll(async () => (await api.get("Flow Agent", AGENT)).enabled)
            .toBe(0);

          await page.reload();
          dialog = await openAgents(page);
          await dialog.getByText(AGENT, { exact: true }).click();
          await expect(enabled()).toHaveAttribute("aria-checked", "false");
        } finally {
          await api.update("Flow Agent", AGENT, { enabled: 1 });
        }
      });
    });
  }
});

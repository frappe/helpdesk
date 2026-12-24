import type { Page } from "@playwright/test";
import type { Api } from "../../../helpers/api";
import { expect, test, usePersona } from "../../../helpers/fixtures";
import { raiseTicket } from "../../../helpers/factories";
import { openTicket, runTicketMethod } from "../../../helpers/ticket";

// The merge and split dialogs say when a summary will be updated. Rows are seeded
// over REST and no dialog is confirmed, so no run starts and no model is called.
usePersona("agent");

const SETTINGS = "HD AI Settings";
const SUMMARY = "HD Ticket Summary";
const FIELDS = ["summary_enabled", "autogenerate_summary", "summary_on_resolve"];
const PHONE = { width: 390, height: 844 };

async function withSummaries(api: Api, enabled: number, body: () => Promise<void>) {
  const before = await api.get(SETTINGS, SETTINGS);
  try {
    // no trigger may start a run while the spec seeds tickets
    await api.update(SETTINGS, SETTINGS, {
      summary_enabled: enabled,
      autogenerate_summary: 0,
      summary_on_resolve: 0,
    });
    await body();
  } finally {
    await api.update(SETTINGS, SETTINGS, Object.fromEntries(FIELDS.map((f) => [f, before[f]])));
  }
}

const seedSummary = (api: Api, ticket: string) =>
  api.insert(SUMMARY, { ticket, state: "Ready", summary: "Cora waits for a refund.", emails_read: 1 });

// the dialog line waits on this read, so a missing line is checked only after it
const summaryRead = (page: Page) =>
  page.waitForResponse((r) => r.url().includes("helpdesk.ai.summary.api.get_summary"));

async function openMergeDialog(page: Page, source: string, target: { name: string; subject: string }) {
  await openTicket(page, source);
  await page.getByRole("banner").getByRole("button", { name: "More actions" }).click();
  await page.getByRole("menuitem", { name: "Merge Ticket" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Move into ticket", exact: true }).click();
  await page.getByRole("combobox", { name: "Select Ticket" }).fill(target.subject);
  const read = summaryRead(page);
  await page.getByRole("option", { name: `${target.subject} ${target.name},` }).click();
  await read;
  await expect(dialog.getByRole("button", { name: `Merge into #${target.name}` })).toBeVisible();
  return dialog;
}

async function openSplitDialog(page: Page, api: Api, ticket: string) {
  const email = (
    await api.list("Communication", {
      fields: ["name", "content"],
      filters: { reference_doctype: "HD Ticket", reference_name: ticket },
    })
  ).find((c) => c.content.includes("separate problem"))!;
  await openTicket(page, ticket);
  // a phone opens on Details
  await page.getByRole("tab", { name: "Activity" }).click();
  await page.locator(`[id="email:${email.name}"]`).getByRole("button").last().click();
  const read = summaryRead(page);
  await page.getByRole("menuitem", { name: "Split Ticket" }).click();
  await read;
  const dialog = page.getByRole("dialog", { name: "Split ticket" });
  await expect(dialog.getByRole("button", { name: "Split into new ticket" })).toBeVisible();
  return dialog;
}

async function ticketWithTwoEmails(customer: Api) {
  const ticket = await raiseTicket(customer);
  await runTicketMethod(customer, ticket.name, "create_communication_via_contact", {
    message: "<p>Also, a separate problem</p>",
  });
  return ticket;
}

test("the merge dialog says the target's summary will be updated, only when it has one", async ({
  page,
  api,
  apiAs,
}) => {
  const customer = await apiAs("customer");
  const source = await raiseTicket(customer);
  const target = await raiseTicket(customer);
  const line = `The summary on #${target.name} will be updated.`;

  await withSummaries(api, 1, async () => {
    let dialog = await openMergeDialog(page, source.name, target);
    await expect(dialog.getByText("will be updated")).toHaveCount(0);

    await seedSummary(api, target.name);
    dialog = await openMergeDialog(page, source.name, target);
    await expect(dialog.getByText(line)).toBeVisible();
  });
  // the feature is off: nothing says a summary changes
  await withSummaries(api, 0, async () => {
    const dialog = await openMergeDialog(page, source.name, target);
    await expect(dialog.getByText("will be updated")).toHaveCount(0);
  });
  expect((await api.get("HD Ticket", source.name)).is_merged).toBe(0);
});

test("the merge dialog drops the last target's summary line when the target changes", async ({
  page,
  api,
  apiAs,
}) => {
  const customer = await apiAs("customer");
  const source = await raiseTicket(customer);
  const summarized = await raiseTicket(customer);
  const plain = await raiseTicket(customer);

  await withSummaries(api, 1, async () => {
    await seedSummary(api, summarized.name);
    const dialog = await openMergeDialog(page, source.name, summarized);
    await expect(dialog.getByText(`The summary on #${summarized.name} will be updated.`)).toBeVisible();

    // the next read hangs, then fails
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route("**/helpdesk.ai.summary.api.get_summary*", async (route) => {
      await held;
      await route.abort();
    });
    await dialog.getByRole("button", { name: "Move into ticket", exact: true }).click();
    await page.getByRole("combobox", { name: "Select Ticket" }).fill(plain.subject);
    const failed = page.waitForEvent("requestfailed", (r) => r.url().includes("get_summary"));
    await page.getByRole("option", { name: `${plain.subject} ${plain.name},` }).click();
    await expect(dialog.getByRole("button", { name: `Merge into #${plain.name}` })).toBeVisible();
    await expect(dialog.getByText("will be updated")).toHaveCount(0);
    release();
    await failed;
    await expect(dialog.getByText("will be updated")).toHaveCount(0);

    // a fast change: the last target's late reply must not land under the new one
    await page.unroute("**/helpdesk.ai.summary.api.get_summary*");
    let releaseLate = () => {};
    const late = new Promise<void>((resolve) => (releaseLate = resolve));
    let lateRequest: unknown;
    const lateEnd = new Promise<string>((resolve) => {
      page.on("requestfinished", (r) => r === lateRequest && resolve("finished"));
      page.on("requestfailed", (r) => r === lateRequest && resolve("failed"));
    });
    await page.route("**/helpdesk.ai.summary.api.get_summary*", async (route) => {
      if (lateRequest) return route.continue();
      lateRequest = route.request();
      await late;
      // the page aborted it, so there is nothing to continue
      await route.continue().catch(() => {});
    });
    const pick = async (target: { name: string; subject: string }) => {
      await dialog.getByRole("button", { name: "Move into ticket", exact: true }).click();
      await page.getByRole("combobox", { name: "Select Ticket" }).fill(target.subject);
      await page.getByRole("option", { name: `${target.subject} ${target.name},` }).click();
    };
    await pick(summarized);
    const read = summaryRead(page);
    await pick(plain);
    await read;
    releaseLate();
    expect(await lateEnd).toBe("failed");
    await expect(dialog.getByRole("button", { name: `Merge into #${plain.name}` })).toBeVisible();
    await expect(dialog.getByText("will be updated")).toHaveCount(0);
  });
});

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", PHONE],
] as const) {
  test(`the split dialog says both summaries will be updated, only when there is one (${label})`, async ({
    page,
    api,
    apiAs,
  }) => {
    if (viewport) await page.setViewportSize(viewport);
    const customer = await apiAs("customer");
    const ticket = await ticketWithTwoEmails(customer);
    const line = "The summary will be updated on both tickets.";

    await withSummaries(api, 1, async () => {
      let dialog = await openSplitDialog(page, api, ticket.name);
      await expect(dialog.getByText("will be updated")).toHaveCount(0);

      await seedSummary(api, ticket.name);
      dialog = await openSplitDialog(page, api, ticket.name);
      await expect(dialog.getByText(line)).toBeVisible();
    });
    await withSummaries(api, 0, async () => {
      const dialog = await openSplitDialog(page, api, ticket.name);
      await expect(dialog.getByText("will be updated")).toHaveCount(0);
    });
  });
}

import type { Page } from "@playwright/test";
import type { Api } from "../helpers/api";
import { raiseTicket } from "../helpers/factories";
import { expect, test, usePersona } from "../helpers/fixtures";
import { openTicket, runTicketMethod } from "../helpers/ticket";

// The summary card on the ticket page. Rows are seeded over REST and summarize is
// stubbed, so no run starts and no model is called.
usePersona("agent");

const SETTINGS = "HD AI Settings";
const SUMMARY = "HD Ticket Summary";
const FIELDS = [
  "summary_enabled",
  "summary_after_messages",
  "summary_message_count",
  "summary_on_resolve",
];
const PHONE = { width: 390, height: 844 };
const TEXT = [
  "Cora waits for a refund of the double charge.",
  "1. **Issue:** she paid twice for one order.",
  "2. **Where it stands:** billing has not replied.",
].join("\n\n");

// Tickets are made before this turns the feature on, so no trigger starts a run.
async function withSummaries(api: Api, body: () => Promise<void>, auto = 0) {
  const before = await api.get(SETTINGS, SETTINGS);
  try {
    await api.update(SETTINGS, SETTINGS, {
      summary_enabled: 1,
      summary_after_messages: auto,
      summary_message_count: 3,
      summary_on_resolve: 0,
    });
    await body();
  } finally {
    await api.update(SETTINGS, SETTINGS, Object.fromEntries(FIELDS.map((f) => [f, before[f]])));
  }
}

/** A ticket with `count` customer emails. */
async function ticketWithEmails(customer: Api, count: number) {
  const ticket = await raiseTicket(customer);
  for (let i = 1; i < count; i++)
    await runTicketMethod(customer, ticket.name, "create_communication_via_contact", {
      message: `<p>Follow-up ${i}</p>`,
    });
  return ticket;
}

const emails = (api: Api, ticket: string) =>
  api.list("Communication", {
    fields: ["name"],
    filters: { reference_doctype: "HD Ticket", reference_name: ticket },
    order_by: "creation asc",
  });

const card = (page: Page) => page.getByTestId("ticket-summary").locator("visible=true");

async function moreActions(page: Page) {
  await page.getByRole("banner").getByRole("button", { name: "More actions" }).click();
}

test("a ready summary is the last item, collapses to its lead and copies", async ({
  page,
  api,
  apiAs,
}) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 3);
  await withSummaries(api, async () => {
    await api.insert(SUMMARY, {
      ticket: ticket.name,
      state: "Ready",
      summary: TEXT,
      emails_read: 3,
      generated_on: "2026-01-01 10:00:00",
    });
    await openTicket(page, ticket.name);
    const summary = card(page);
    await expect(summary.getByText("Cora waits for a refund")).toBeVisible();
    // the last row of the feed
    await expect(
      page.locator(".activity").locator("visible=true").last().getByTestId("ticket-summary")
    ).toBeVisible();
    await expect(summary.getByRole("button", { name: "Out of date" })).toHaveCount(0);
    await expect(summary.getByRole("button", { name: "Copy summary" })).toHaveCount(0);
    await expect(page.getByRole("separator", { name: /not in the summary/ })).toHaveCount(0);

    await summary.getByRole("button", { name: "See more" }).click();
    await expect(summary.getByText("billing has not replied")).toBeVisible();
    await expect(summary.getByText(/^Updated /)).toBeVisible();
    await summary.getByRole("button", { name: "Copy summary" }).click();
    await expect(page.getByText("Summary copied")).toBeVisible();
    await summary.getByRole("button", { name: "See less" }).click();
    await expect(summary.getByRole("button", { name: "See more" })).toBeVisible();

    // the ⋯ item offers to redo it; Comments never shows the card
    await moreActions(page);
    await expect(page.getByRole("menuitem", { name: "Regenerate summary" })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByRole("tab", { name: "Comments" }).click();
    await expect(card(page)).toHaveCount(0);

    // feature off: nothing anywhere, the row stays
    await api.update(SETTINGS, SETTINGS, { summary_enabled: 0 });
    await openTicket(page, ticket.name);
    await page.getByRole("tab", { name: "Activity" }).click();
    await expect(page.locator('[id^="email:"]').locator("visible=true")).toHaveCount(3);
    await expect(card(page)).toHaveCount(0);
    await moreActions(page);
    await expect(page.getByRole("menuitem", { name: /summary/ })).toHaveCount(0);
    expect((await api.get(SUMMARY, ticket.name)).summary).toBe(TEXT);
  });
});

test("an out of date summary says why and marks the first email it missed", async ({
  page,
  api,
  apiAs,
}) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 3);
  const [, second] = await emails(api, ticket.name);
  await withSummaries(api, async () => {
    await api.insert(SUMMARY, {
      ticket: ticket.name,
      state: "Ready",
      summary: "Cora asked for a refund.",
      emails_read: 1,
      generated_on: "2026-01-01 10:00:00",
    });
    await openTicket(page, ticket.name);
    const stale = card(page).getByRole("button", { name: /^Out of date/ });
    await expect(stale).toHaveAccessibleName(
      "Out of date. 2 new messages since this summary. Click to update."
    );
    // a short summary has no See more, so its footer shows at once
    await expect(card(page).getByRole("button", { name: "Regenerate summary" })).toBeVisible();
    await expect(
      page
        .locator(`[id="email:${second.name}"]`)
        .getByRole("separator", { name: "Messages below are not in the summary" })
    ).toBeVisible();
    await expect(page.getByRole("separator", { name: /not in the summary/ })).toHaveCount(1);
  });
});

test("a failed summary offers Try again and keeps the old text", async ({ page, api, apiAs }) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 3);
  await withSummaries(api, async () => {
    await api.insert(SUMMARY, { ticket: ticket.name, state: "Failed", emails_read: 0 });
    await openTicket(page, ticket.name);
    await expect(card(page).getByText("Couldn't create a summary.")).toBeVisible();

    await api.update(SUMMARY, ticket.name, {
      summary: "Cora asked for a refund.",
      emails_read: 3,
    });
    await openTicket(page, ticket.name);
    await expect(card(page).getByText("Couldn't update. Showing the last summary.")).toBeVisible();
    await expect(card(page).getByText("Cora asked for a refund.")).toBeVisible();

    const calls = await stubSummarize(page, 3);
    await card(page).getByRole("button", { name: "Try again" }).click();
    await expect(card(page).getByText("Reading 3 messages…")).toBeVisible();
    await expect(card(page).getByText("Cora asked for a refund.")).toHaveCount(0);
    expect(calls).toEqual([ticket.name]);
  });
});

test("with auto on, a ticket of N emails and no summary shows the card", async ({
  page,
  api,
  apiAs,
}) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 3);
  await withSummaries(
    api,
    async () => {
      await openTicket(page, ticket.name);
      await expect(card(page).getByText("No summary yet.")).toBeVisible();
      await expect(card(page).getByRole("button", { name: "Summarize" })).toBeVisible();
    },
    1
  );
});

test("manual only shows a Summarize row from N emails, and nothing under N", async ({
  page,
  api,
  apiAs,
}) => {
  const customer = await apiAs("customer");
  const short = await ticketWithEmails(customer, 1);
  const long = await ticketWithEmails(customer, 3);
  await withSummaries(api, async () => {
    await openTicket(page, short.name);
    await expect(page.locator('[id^="email:"]').locator("visible=true")).toHaveCount(1);
    await expect(page.getByRole("button", { name: "Summarize", exact: true })).toHaveCount(0);
    await expect(card(page)).toHaveCount(0);

    await openTicket(page, long.name);
    const calls = await stubSummarize(page, 3);
    await page.getByRole("button", { name: "Summarize", exact: true }).locator("visible=true").click();
    await expect(card(page).getByText("Reading 3 messages…")).toBeVisible();
    expect(calls).toEqual([long.name]);
  });
});

test("Generate summary in the ⋯ menu and Ctrl+K starts a run on a short ticket", async ({
  page,
  api,
  apiAs,
}) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 1);
  await withSummaries(api, async () => {
    await openTicket(page, ticket.name);
    const calls = await stubSummarize(page, 1);

    await page.keyboard.press("Control+k");
    await page.getByRole("textbox", { name: /Search commands/ }).fill("summary");
    await page.getByRole("option", { name: /Generate summary/ }).click();
    await expect(card(page).getByText("Reading 1 message…")).toBeVisible();

    await moreActions(page);
    await page.getByRole("menuitem", { name: "Generate summary" }).click();
    await expect(card(page).getByText("Reading 1 message…")).toBeVisible();
    expect(calls).toEqual([ticket.name, ticket.name]);
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: PHONE });

  test("the summary card collapses and expands", async ({ page, api, apiAs }) => {
    const ticket = await ticketWithEmails(await apiAs("customer"), 3);
    await withSummaries(api, async () => {
      await api.insert(SUMMARY, {
        ticket: ticket.name,
        state: "Ready",
        summary: TEXT,
        emails_read: 3,
        generated_on: "2026-01-01 10:00:00",
      });
      await openTicket(page, ticket.name);
      await page.getByRole("tab", { name: "Activity" }).click();
      await card(page).getByRole("button", { name: "See more" }).click();
      await expect(card(page).getByText("billing has not replied")).toBeVisible();
      await expect(card(page).getByRole("button", { name: "Regenerate summary" })).toBeVisible();
      const box = await card(page).boundingBox();
      expect(box!.x + box!.width).toBeLessThanOrEqual(PHONE.width);
    });
  });
});

/** Answer summarize with a Generating row instead of starting a run. */
async function stubSummarize(page: Page, emailCount: number) {
  const calls: string[] = [];
  await page.route("**/api/method/helpdesk.ai.summary.summarize", (route) => {
    calls.push(route.request().postDataJSON().ticket);
    return route.fulfill({
      json: {
        message: {
          enabled: true,
          auto: false,
          after: 3,
          summary: { state: "Generating", emails_read: 0 },
          new_emails: emailCount,
        },
      },
    });
  });
  return calls;
}

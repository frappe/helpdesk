import type { Page } from "@playwright/test";
import type { Api } from "../helpers/api";
import { raiseTicket } from "../helpers/factories";
import { expect, test, uid, usePersona } from "../helpers/fixtures";
import { openTicket, runTicketMethod } from "../helpers/ticket";

// The summary card on the ticket page. Rows are seeded over REST and summarize is
// stubbed, so no run starts and no model is called.
usePersona("agent");
// text spacing in headless Chromium shots is off without it
test.use({ launchOptions: { args: ["--font-render-hinting=none"] } });

const SETTINGS = "HD AI Settings";
const SUMMARY = "HD Ticket Summary";
const FIELDS = [
  "summary_enabled",
  "autogenerate_summary",
  "autogenerate_summary_after",
  "summary_on_resolve",
];
const PHONE = { width: 390, height: 844 };
const AGENT = "helpdesk/Summarizer";
const FEEDBACK = "helpdesk.ai.summary.api";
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
      autogenerate_summary: auto,
      autogenerate_summary_after: 3,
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

// oldest first; api.list takes no order
const emails = async (api: Api, ticket: string) =>
  (
    await api.list<{ name: string; creation: string }>("Communication", {
      fields: ["name", "creation"],
      filters: { reference_doctype: "HD Ticket", reference_name: ticket },
    })
  ).sort((a, b) => a.creation.localeCompare(b.creation));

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
  const [first, second] = await emails(api, ticket.name);
  // a Notification rule's email: in the feed, but not counted as a message
  await api.insert("Communication", {
    communication_type: "Automated Message",
    communication_medium: "Email",
    sent_or_received: "Sent",
    subject: "We got your ticket",
    content: "<p>We got your ticket</p>",
    reference_doctype: "HD Ticket",
    reference_name: ticket.name,
  });
  await withSummaries(api, async () => {
    await api.insert(SUMMARY, {
      ticket: ticket.name,
      state: "Ready",
      summary: "Cora asked for a refund.",
      emails_read: 1,
      last_email_read: first.name,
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

for (const [device, viewport] of [
  ["desktop", undefined],
  ["phone", PHONE],
] as const) {
  test.describe(`the Out of date hover on ${device}`, () => {
    if (viewport) test.use({ viewport });

    const hover = async (page: Page, hint: string) => {
      const stale = card(page).getByRole("button", { name: /^Out of date/ });
      await expect(stale).toHaveAccessibleName(`Out of date. ${hint}`);
      await stale.hover();
      // the bubble has no tooltip role; the button's name is not page text
      await expect(page.getByText(hint, { exact: true }).first()).toBeVisible();
    };

    test("a reopened ticket says it was reopened", async ({ page, api, apiAs }) => {
      const ticket = (await raiseTicket(await apiAs("customer"))).name as string;
      await withSummaries(api, async () => {
        await api.update("HD Ticket", ticket, { status: "Resolved" });
        await api.insert(SUMMARY, {
          ticket,
          state: "Ready",
          summary: "Cora asked for a refund.",
          emails_read: 1,
          generated_on: "2026-01-01 10:00:00",
        });
        await api.update("HD Ticket", ticket, { status: "Open" });
        await openTicket(page, ticket);
        await page.getByRole("tab", { name: "Activity" }).click();
        await hover(page, "Reopened since this summary. Click to update.");
        await shots(page, `Summary card / out of date, reopened / ${device}`);
      });
    });

    test("a merge names the merged ticket and shows no Not in summary line", async ({
      page,
      api,
      apiAs,
    }) => {
      const customer = await apiAs("customer");
      const source = (await raiseTicket(customer)).name as string;
      const target = (await raiseTicket(customer)).name as string;
      await withSummaries(api, async () => {
        await api.insert(SUMMARY, {
          ticket: target,
          state: "Ready",
          summary: "Cora asked for a refund.",
          emails_read: 1,
          generated_on: "2026-01-01 10:00:00",
        });
        // with the feature on, a merge starts a new run; off, the row stays Ready
        await api.update(SETTINGS, SETTINGS, { summary_enabled: 0 });
        await api.call("helpdesk.helpdesk.doctype.hd_ticket.api.merge_ticket", {
          source,
          target,
        });
        await api.update(SETTINGS, SETTINGS, { summary_enabled: 1 });
        await openTicket(page, target);
        await page.getByRole("tab", { name: "Activity" }).click();
        await hover(page, `Emails merged in from #${source}`);
        await expect(page.getByRole("separator", { name: /not in the summary/ })).toHaveCount(0);
        await shots(page, `Summary card / out of date, merged / ${device}`);
      });
    });
  });
}

test("a summary never loads an image from its text", async ({ page, api, apiAs }) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 3);
  const leak = "http://127.0.0.1:5999/leak.png?d=internal-note";
  const requests: string[] = [];
  page.on("request", (r) => r.url().startsWith("http://127.0.0.1:5999") && requests.push(r.url()));
  await withSummaries(api, async () => {
    await api.insert(SUMMARY, {
      ticket: ticket.name,
      state: "Ready",
      summary: `Cora waits for a refund. ![x](${leak}) <img src="${leak}">`,
      emails_read: 3,
      generated_on: "2026-01-01 10:00:00",
    });
    await openTicket(page, ticket.name);
    await expect(card(page).getByText("Cora waits for a refund")).toBeVisible();
    await expect(card(page).locator("img")).toHaveCount(0);
    expect(requests).toEqual([]);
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

test("Generate summary from the Comments tab opens Activity and shows the card", async ({
  page,
  api,
  apiAs,
}) => {
  const ticket = await ticketWithEmails(await apiAs("customer"), 1);
  await withSummaries(api, async () => {
    await openTicket(page, ticket.name);
    const calls = await stubSummarize(page, 1);
    await page.getByRole("tab", { name: "Comments" }).click();
    await moreActions(page);
    await page.getByRole("menuitem", { name: "Generate summary" }).click();
    await expect(page.getByRole("tab", { name: "Activity" })).toHaveAttribute("aria-selected", "true");
    await expect(card(page).getByText("Reading 1 message…")).toBeVisible();
    expect(calls).toEqual([ticket.name]);

    // Ctrl+K gives focus back to the Comments tab on close; Activity must stay
    await page.getByRole("tab", { name: "Comments" }).click();
    await page.keyboard.press("Control+k");
    await page.getByRole("textbox", { name: /Search commands/ }).fill("summary");
    await page.getByRole("option", { name: /Generate summary/ }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Activity" })).toHaveAttribute("aria-selected", "true");
    await expect(card(page).getByText("Reading 1 message…")).toBeVisible();
    expect(calls).toEqual([ticket.name, ticket.name]);
  });
});

test("a summary that arrives on another tab keeps its footer", async ({ page, api, apiAs }) => {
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
    await expect(card(page).getByText("Cora waits for a refund")).toBeVisible();
    await page.getByRole("tab", { name: "Comments" }).click();
    await fireSummaryEvent(page, ticket.name);
    await page.getByRole("tab", { name: "Activity" }).click();
    await card(page).getByRole("button", { name: "See more" }).click();
    await expect(card(page).getByRole("button", { name: "Copy summary" })).toBeVisible();
  });
});

/** Runs the page's realtime handler as if the server sent the Ready event. */
async function fireSummaryEvent(page: Page, ticket: string) {
  await page.evaluate((id) => {
    const app = (document.querySelector("#app") as any).__vue_app__;
    const socket = app.config.globalProperties.$socket;
    for (const handler of socket.listeners("helpdesk:ticket-summary"))
      handler({ ticket_id: id, state: "Ready" });
  }, ticket);
}

/** A finished Summarizer run to rate. A run goes only with its chat, so both stay. */
async function finishedRun(api: Api) {
  // a chat needs an enabled model; it is off again right after
  const { default_model } = await api.get("Flow Settings", "Flow Settings");
  const model = await api.insert("Flow Model", {
    title: `Summary rating spec ${uid()}`,
    model_id: "openai/gpt-4o-mini",
    enabled: 1,
  });
  try {
    const session = await api.insert("Flow Session", { agent: AGENT, model: model.name });
    return (
      await api.insert("Flow Run", { session: session.name, source: "Manual", status: "Completed" })
    ).name as string;
  } finally {
    await api.update("Flow Model", model.name, { enabled: 0 });
    // on a site with no default, Flow made this model the default: a disabled default turns Flow off
    await api.update("Flow Settings", "Flow Settings", { default_model: default_model ?? "" });
  }
}

/** A ticket whose summary is one paragraph, so the footer shows at once. */
async function ratedTicket(api: Api, customer: Api) {
  const ticket = await ticketWithEmails(customer, 3);
  const run = await finishedRun(api);
  return { ticket: ticket.name as string, run };
}

async function seedReady(api: Api, ticket: string, run: string) {
  await api.insert(SUMMARY, {
    ticket,
    state: "Ready",
    summary: "Cora asked for a refund of the double charge.",
    emails_read: 3,
    generated_on: "2026-01-01 10:00:00",
    run,
  });
}

const feedback = async (api: Api, run: string) => {
  const doc = await api.get("Flow Run", run);
  return [doc.feedback_rating || "", doc.feedback_comment ?? null];
};

test("👍 is one click and locks the rating for everyone", async ({ page, api, apiAs }) => {
  const { ticket, run } = await ratedTicket(api, await apiAs("customer"));
  await withSummaries(api, async () => {
    await seedReady(api, ticket, run);
    await openTicket(page, ticket);
    const summary = card(page);
    await summary.getByRole("button", { name: "Good summary" }).focus();
    await page.keyboard.press("Enter");
    await expect(summary.getByRole("status").getByText("Thanks for the feedback")).toBeVisible();
    await expect(summary.getByRole("button", { name: "Good summary" })).toBeFocused();
    await expect(summary.getByRole("button", { name: "Good summary" })).toBeDisabled();
    await expect(summary.getByRole("button", { name: "Bad summary" })).toBeDisabled();
    // the thumb not picked looks locked too: dimmed, no hand cursor
    const up = summary.getByRole("button", { name: "Good summary" });
    const down = summary.getByRole("button", { name: "Bad summary" });
    await expect(down).toHaveCSS("cursor", "default");
    expect(await down.evaluate((el) => getComputedStyle(el).color)).not.toBe(
      await up.evaluate((el) => getComputedStyle(el).color)
    );
    await expect.poll(() => feedback(api, run)).toEqual(["Up", null]);

    // another agent, or a later visit, finds it locked
    await openTicket(page, ticket);
    await expect(card(page).getByText("Feedback already given")).toBeVisible();
    await expect(card(page).getByRole("button", { name: "Good summary" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    await expect(card(page).getByRole("button", { name: "Bad summary" })).toBeDisabled();
    const agent = await apiAs("agent");
    await expect(agent.call(`${FEEDBACK}.rate`, { ticket, run, rating: "Down" })).rejects.toThrow();
    expect(await feedback(api, run)).toEqual(["Up", null]);
  });
});

test("a summary whose run is gone shows no 👍/👎", async ({ page, api, apiAs }) => {
  const ticket = (await ticketWithEmails(await apiAs("customer"), 3)).name as string;
  await withSummaries(api, async () => {
    // a run Flow deleted with its idle chat
    await seedReady(api, ticket, `gone-run-${uid()}`);
    // a page read before the run went still offers the thumbs once
    await page.route(
      "**/api/method/helpdesk.ai.summary.api.get_summary",
      async (route) => {
        const response = await route.fetch();
        const json = await response.json();
        json.message.summary.can_rate = true;
        await route.fulfill({ response, json });
      },
      { times: 1 }
    );
    await openTicket(page, ticket);
    const up = card(page).getByRole("button", { name: "Good summary" });
    const refused = page.waitForResponse((r) => r.url().includes(`${FEEDBACK}.rate`));
    await up.click();
    // the message itself is checked in helpdesk/ai/summary/test_api.py
    expect((await refused).ok()).toBe(false);
    await expect(up).toHaveCount(0);

    await openTicket(page, ticket);
    await expect(card(page).getByText("Cora asked for a refund")).toBeVisible();
    await expect(card(page).getByRole("button", { name: "Copy summary" })).toBeVisible();
    for (const name of ["Good summary", "Bad summary"])
      await expect(card(page).getByRole("button", { name })).toHaveCount(0);
  });
});

test("👎 saves on click, then takes reasons and a note once", async ({ page, api, apiAs }) => {
  const { ticket, run } = await ratedTicket(api, await apiAs("customer"));
  await withSummaries(api, async () => {
    await seedReady(api, ticket, run);
    await openTicket(page, ticket);
    await card(page).getByRole("button", { name: "Bad summary" }).click();
    const reasons = page.getByTestId("summary-reasons");
    await expect(reasons.getByText("What was wrong?")).toBeVisible();
    await expect.poll(() => feedback(api, run)).toEqual(["Down", null]);

    const submit = reasons.getByRole("button", { name: "Submit" });
    await expect(submit).toBeDisabled();
    await reasons.getByRole("button", { name: "Too long" }).click();
    await reasons.getByRole("button", { name: "Wrong facts" }).click();
    await expect(reasons.getByRole("button", { name: "Too long" })).toHaveAttribute("aria-pressed", "true");
    await reasons.getByRole("textbox", { name: "Note" }).fill("Says 18%, she wrote 12%.");
    await shots(page, "Summary card / reasons popover / desktop");
    await submit.click();
    await expect(reasons).toBeHidden();
    await expect(card(page).getByText("Feedback saved")).toBeVisible();
    await expect
      .poll(() => feedback(api, run))
      .toEqual(["Down", "Reasons: Wrong facts, Too long\nSays 18%, she wrote 12%."]);
    await shots(page, "Summary card / rated / desktop");
    await card(page).getByRole("button", { name: "Good summary" }).hover();
    await shots(page, "Summary card / rated, hover on locked 👍 / desktop");

    const agent = await apiAs("agent");
    await expect(
      agent.call(`${FEEDBACK}.add_reason`, { ticket, run, reasons: ["Unclear"] })
    ).rejects.toThrow();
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
  test("the ⋯ menu has Generate summary on a short ticket", async ({ page, api, apiAs }) => {
    const ticket = await ticketWithEmails(await apiAs("customer"), 1);
    await withSummaries(api, async () => {
      await openTicket(page, ticket.name);
      const calls = await stubSummarize(page, 1);
      await page.getByRole("tab", { name: "Comments" }).click();
      await page.getByRole("button", { name: "More actions" }).click();
      await shots(page, "Ticket header / more actions, Generate summary / phone");
      await page.getByRole("menuitem", { name: "Generate summary" }).click();
      await expect(card(page).getByText("Reading 1 message…")).toBeVisible();
      expect(calls).toEqual([ticket.name]);
    });
  });
  test("👎 then Esc keeps the bare 👎", async ({ page, api, apiAs }) => {
    const { ticket, run } = await ratedTicket(api, await apiAs("customer"));
    await withSummaries(api, async () => {
      await seedReady(api, ticket, run);
      await openTicket(page, ticket);
      await page.getByRole("tab", { name: "Activity" }).click();
      await card(page).getByRole("button", { name: "Bad summary" }).click();
      const reasons = page.getByTestId("summary-reasons");
      await expect(reasons).toBeVisible();
      const box = await reasons.boundingBox();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(PHONE.width);
      await shots(page, "Summary card / reasons popover / phone");
      await page.keyboard.press("Escape");
      await expect(reasons).toBeHidden();
      await expect(card(page).getByText("Feedback saved")).toBeVisible();
      await expect(card(page).getByRole("button", { name: "Bad summary" })).toBeDisabled();
      await expect(card(page).getByRole("button", { name: "Bad summary" })).toBeFocused();
      await shots(page, "Summary card / rated / phone");
      expect(await feedback(api, run)).toEqual(["Down", null]);

      // a later visit reads the whole note, not a cut one
      await openTicket(page, ticket);
      await page.getByRole("tab", { name: "Activity" }).click();
      const note = card(page).getByRole("status");
      await expect(note).toHaveText("Feedback already given");
      expect(await note.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      await shots(page, "Summary card / rated by someone else / phone");
    });
  });
});

/** A WhatsApp ticket; the e2e site has no whatsapp app to offer the source. */
async function whatsAppTicket(api: Api): Promise<string> {
  const options = "Email\nPortal\nWhatsApp";
  const setter = await api.insert("Property Setter", {
    doctype_or_field: "DocField",
    doc_type: "HD Ticket",
    field_name: "source",
    property: "options",
    property_type: "Text",
    value: options,
  });
  let ticket = "";
  try {
    // a concurrent read can re-cache the meta without the option; a save clears it again
    await expect
      .poll(async () => {
        const doc = { subject: `WhatsApp summary ${uid()}`, source: "WhatsApp" };
        ticket = (await api.insert("HD Ticket", doc).catch(() => null))?.name ?? "";
        if (!ticket) await api.update("Property Setter", setter.name, { value: options });
        return Boolean(ticket);
      })
      .toBe(true);
    return ticket;
  } finally {
    await api.delete("Property Setter", setter.name);
  }
}

for (const [device, viewport] of [
  ["desktop", undefined],
  ["phone", PHONE],
] as const) {
  test.describe(`a WhatsApp ticket on ${device}`, () => {
    if (viewport) test.use({ viewport });

    test("shows no summary and offers no Generate summary", async ({ page, api, apiAs }) => {
      const ticket = await whatsAppTicket(api);
      // a row left from before: the card would show it on an email ticket
      await api.insert(SUMMARY, { ticket, state: "Ready", summary: TEXT, emails_read: 0 });
      await withSummaries(api, async () => {
        const read = page.waitForResponse("**/api/method/helpdesk.ai.summary.api.get_summary");
        await openTicket(page, ticket);
        expect((await (await read).json()).message.enabled).toBe(false);
        await page.getByRole("tab", { name: "Activity" }).click();
        await expect(card(page)).toHaveCount(0);

        // summary was its only item here, so the ⋯ button goes too
        await expect(page.getByRole("button", { name: "More actions" })).toHaveCount(0);
        await shots(page, `Ticket page / WhatsApp ticket, no summary / ${device}`);

        if (!viewport) {
          await page.keyboard.press("Control+k");
          await page.getByRole("textbox", { name: /Search commands/ }).fill("summary");
          await expect(page.getByRole("option", { name: /Generate summary/ })).toHaveCount(0);
          await page.keyboard.press("Escape");
        }
        const agent = await apiAs("agent");
        await expect(agent.call("helpdesk.ai.summary.api.summarize", { ticket })).rejects.toThrow(
          /A WhatsApp ticket has no summary/
        );
      });
    });
  });
}

/** Answer summarize with a Generating row instead of starting a run. */
async function stubSummarize(page: Page, emailCount: number) {
  const calls: string[] = [];
  await page.route("**/api/method/helpdesk.ai.summary.api.summarize", (route) => {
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

/** SHOTS=<folder> saves a light and a dark shot, named after the caption. */
async function shots(page: Page, caption: string) {
  if (!process.env.SHOTS) return;
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => {
      document.documentElement.setAttribute("data-theme", t);
      // the theme fades in; a shot mid fade mixes both
      document.getAnimations().forEach((a) => a.finish());
    }, theme);
    const name = `${caption} / ${theme}`.replaceAll(" / ", "__").replaceAll(" ", "-");
    await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

/** A run that never ends and never sends its event: get_summary answers each of
 * `summaries` in turn, then repeats the last. */
async function lostRun(page: Page, ...summaries: object[]) {
  const sent = { calls: 0 };
  await page.route("**/api/method/helpdesk.ai.summary.api.get_summary", (route) => {
    const summary = summaries[Math.min(sent.calls++, summaries.length - 1)];
    return route.fulfill({
      json: { message: { enabled: true, auto: false, after: 3, summary, new_emails: 3 } },
    });
  });
  return sent;
}

const generating = (stuck_in: number) => ({ state: "Generating", emails_read: 0, stuck_in });
const FAILED = { state: "Failed", emails_read: 0 };

for (const [device, viewport] of [
  ["desktop", undefined],
  ["phone", PHONE],
] as const) {
  test.describe(`on ${device}`, () => {
    if (viewport) test.use({ viewport });

    async function openReading(page: Page, customer: Api) {
      const ticket = (await ticketWithEmails(customer, 3)).name as string;
      await page.clock.install();
      await openTicket(page, ticket);
      await page.getByRole("tab", { name: "Activity" }).click();
      await expect(card(page).getByText("Reading 3 messages…")).toBeVisible();
    }

    test("a lost run turns to Try again once the server calls it stuck", async ({
      page,
      apiAs,
    }) => {
      const sent = await lostRun(page, generating(300), FAILED);
      await openReading(page, await apiAs("customer"));
      const before = sent.calls;

      // the server says stuck in 300 s; the page waits 10 s more
      await page.clock.fastForward("05:05");
      // real time, so a request the timer sent would have arrived
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before);
      await page.clock.fastForward("00:06");
      await expect(card(page).getByRole("button", { name: "Try again" })).toBeVisible();
      await shots(page, `Summary card / lost run, Try again / ${device}`);
      await page.clock.fastForward("30:00");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before + 1);
    });

    test("a reload that is still Generating waits again for the server's new limit", async ({
      page,
      apiAs,
    }) => {
      // the agent's clock is ahead, so the server still has 60 s to go at the reload
      const sent = await lostRun(page, generating(300), generating(60), FAILED);
      await openReading(page, await apiAs("customer"));
      const before = sent.calls;

      await page.clock.fastForward("05:11");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before + 1);
      await expect(card(page).getByText("Reading 3 messages…")).toBeVisible();
      await page.clock.fastForward("01:05");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before + 1);
      await page.clock.fastForward("00:06");
      await expect(card(page).getByRole("button", { name: "Try again" })).toBeVisible();
      await page.clock.fastForward("30:00");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before + 2);
    });

    test("a lost run sends no reload once the ticket page closes", async ({ page, apiAs }) => {
      const sent = await lostRun(page, generating(300), FAILED);
      await openReading(page, await apiAs("customer"));
      const before = sent.calls;

      // an in-app link, so the store is dropped and not the whole page
      await page.getByRole("link", { name: "Tickets", exact: true }).first().click();
      await expect(page).toHaveURL(/\/helpdesk\/tickets\/?(\?.*)?$/);
      await expect(card(page)).toHaveCount(0);
      await page.clock.fastForward("30:00");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before);
    });

    test("a run that ends before the server calls it stuck sends no extra reload", async ({
      page,
      apiAs,
    }) => {
      const ready = {
        state: "Ready",
        summary: "Cora asked for a refund of the double charge.",
        emails_read: 3,
        generated_on: "2026-01-01 10:00:00",
      };
      const sent = await lostRun(page, generating(300), ready);
      await openReading(page, await apiAs("customer"));
      const before = sent.calls;

      await page.clock.fastForward("02:00");
      const ticket = page.url().split("/tickets/")[1].split(/[?#]/)[0];
      await fireSummaryEvent(page, ticket);
      await expect(card(page).getByText("Cora asked for a refund")).toBeVisible();
      expect(sent.calls).toBe(before + 1);
      await page.clock.fastForward("30:00");
      await page.waitForTimeout(500);
      expect(sent.calls).toBe(before + 1);
    });
  });
}

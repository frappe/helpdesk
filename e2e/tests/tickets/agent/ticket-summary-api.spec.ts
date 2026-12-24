import { expectDenied } from "../../../helpers/api";
import { expect, test } from "../../../helpers/fixtures";

// The ticket page's summary APIs; ai-ticket-summary.spec.ts covers the card. Rows are
// seeded over REST, so no run starts and no model is called.
const API = "helpdesk.ai.summary.api";
const SETTINGS = "HD AI Settings";
const SUMMARY = "HD Ticket Summary";

test("agents read and start a ticket's summary, customers are refused", async ({
  api,
  apiAs,
  ticket,
}) => {
  const before = await api.get(SETTINGS, SETTINGS);
  const agent = await apiAs("agent");
  const customer = await apiAs("customer");
  try {
    await api.update(SETTINGS, SETTINGS, {
      summary_enabled: 1,
      autogenerate_summary: 1,
      autogenerate_summary_after: 3,
    });
    await api.insert(SUMMARY, {
      ticket: ticket.name,
      state: "Ready",
      summary: "Cora waits for a refund.",
      run: "e2e-run",
      emails_read: 0,
    });

    const read = await agent.call(`${API}.get_summary`, { ticket: ticket.name });
    expect(read).toMatchObject({
      enabled: true,
      auto: true,
      after: 3,
      summary: { state: "Ready", summary: "Cora waits for a refund.", run: "e2e-run" },
    });
    // the ticket's first email is not in the summary yet
    expect(read.new_emails).toBeGreaterThan(0);

    for (const method of ["get_summary", "summarize"]) {
      await expectDenied(customer.raw(`${API}.${method}`, { ticket: ticket.name }));
    }
    await expect(customer.get(SUMMARY, ticket.name)).rejects.toThrow(/403|Permission/);
    await expect(agent.update(SUMMARY, ticket.name, { summary: "Edited" })).rejects.toThrow(
      /403|Permission/
    );

    // a run is pending, so summarize starts nothing new
    await api.update(SUMMARY, ticket.name, { state: "Generating" });
    const started = await agent.call(`${API}.summarize`, { ticket: ticket.name });
    expect(started.summary).toMatchObject({ state: "Generating", run: "e2e-run" });
    const pending = await api.get(SUMMARY, ticket.name);
    expect([pending.state, pending.pending_run]).toEqual(["Generating", undefined]);

    // off: nothing shows and no run starts, but the row stays
    await api.update(SETTINGS, SETTINGS, { summary_enabled: 0 });
    expect(await agent.call(`${API}.get_summary`, { ticket: ticket.name })).toMatchObject({
      enabled: false,
      summary: null,
    });
    await expect(agent.call(`${API}.summarize`, { ticket: ticket.name })).rejects.toThrow(
      /turned off/
    );
    expect((await api.get(SUMMARY, ticket.name)).summary).toBe("Cora waits for a refund.");

    await api.delete("HD Ticket", ticket.name);
    expect(await api.exists(SUMMARY, { ticket: ticket.name })).toBeUndefined();
  } finally {
    await api.update(SETTINGS, SETTINGS, {
      summary_enabled: before.summary_enabled,
      autogenerate_summary: before.autogenerate_summary,
      autogenerate_summary_after: before.autogenerate_summary_after,
    });
  }
});

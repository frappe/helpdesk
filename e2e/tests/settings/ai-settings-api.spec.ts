import { expectDenied } from "../../helpers/api";
import { expect, test } from "../../helpers/fixtures";

// The AI Features page is built on these APIs; ai-features.spec.ts covers the page itself.
const API = "helpdesk.ai.summary.api";
const FEATURES = "helpdesk.ai.features";
const AGENT = "helpdesk/Summarizer";

test("only a System Manager reads and saves the ticket summary settings", async ({
  api,
  apiAs,
}) => {
  const before = await api.callGet(`${API}.get_summary_settings`);
  try {
    const saved = await api.call(`${API}.save_summary_settings`, {
      summary_enabled: 1,
      autogenerate_summary: 1,
      autogenerate_summary_after: 4,
      summary_on_resolve: 0,
      model: null,
      instructions: "Write the story as short bullet points.",
    });
    expect(saved).toMatchObject({ autogenerate_summary_after: 4, summary_on_resolve: 0 });
    expect(await api.get("HD AI Settings", "HD AI Settings")).toMatchObject({
      summary_enabled: 1,
      autogenerate_summary_after: 4,
    });
    expect((await api.get("Flow Agent", AGENT)).additional_instructions).toBe(
      "Write the story as short bullet points."
    );
    const [feature] = await api.callGet(`${FEATURES}.get_features`);
    expect(feature).toMatchObject({ name: "ticket_summary", enabled: true });

    for (const persona of ["manager", "agent"] as const) {
      const user = await apiAs(persona);
      await expect(user.callGet(`${FEATURES}.get_features`)).rejects.toThrow(/PermissionError/);
      await expect(user.callGet(`${API}.get_summary_settings`)).rejects.toThrow(/PermissionError/);
      await expectDenied(user.raw(`${FEATURES}.set_feature_enabled`, { feature: "ticket_summary", enabled: 0 }));
      await expectDenied(user.raw(`${API}.save_summary_settings`, { ...before }));
    }
  } finally {
    await api.call(`${API}.save_summary_settings`, before);
  }
});

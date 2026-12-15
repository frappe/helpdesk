import { expect, test, usePersona } from "../helpers/fixtures";
import { personas } from "../helpers/personas";

usePersona("agent");

test("an away status picked from the user menu to last forever gets no timer", async ({ page, api }) => {
  const agent = (await api.exists("HD Agent", { user: await api.userId(personas.agent.email) }))!;
  await api.update("HD Agent", agent, { availability: "Active" });

  try {
    await page.goto("/helpdesk/tickets");
    await page.getByRole("button", { name: `${personas.agent.firstName} E2E`, exact: true }).click();
    await expect(page.getByRole("menu").getByText(personas.agent.email)).toBeVisible();
    await page.getByRole("menuitem", { name: "Status" }).click();
    await page.getByRole("menuitem", { name: "Away" }).click();
    await page.getByRole("menuitem", { name: "Never" }).click();

    await expect
      .poll(async () => {
        const { availability, availability_expires_on } = await api.get("HD Agent", agent);
        return [availability, availability_expires_on ?? null];
      })
      .toEqual(["Away", null]);
  } finally {
    await api.update("HD Agent", agent, { availability: "Active" });
  }
});

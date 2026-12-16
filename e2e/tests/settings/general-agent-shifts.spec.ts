import { expect, test, usePersona } from "../../helpers/fixtures";
import { openSettings, snapshotSettings } from "../../helpers/settings";

// Settings › General shows only to admins.
usePersona("admin");

// Settings has no entry point below 640px (MobileLayout mounts no SettingsModal), so "phone" is the narrowest width it opens at.
for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`agent shifts stay on when the confirmation is closed, turn off after it, stay off after a reload and turn on (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const restore = await snapshotSettings(api, ["enable_agent_shifts"]);
    const saved = async () => (await api.get("HD Settings", "HD Settings")).enable_agent_shifts;
    try {
      await api.update("HD Settings", "HD Settings", { enable_agent_shifts: 1 });
      await page.goto("/helpdesk/tickets");
      let dialog = await openSettings(page, "General");
      let toggle = dialog.getByRole("switch", { name: "Enable agent shifts" });
      await expect(toggle).toBeChecked();
      await expect(dialog.getByRole("heading", { name: "Agent shift settings" })).toBeVisible();
      await expect(dialog).toContainText(
        "Assign tickets to agents on shift first, preferring agents who work when the ticket is due. At shift end, a ticket due before its agent is back moves to a teammate on shift. Agents with no working hours get tickets at any time.",
      );

      const confirm = page.getByRole("dialog", { name: "Turn off agent shifts" });
      await toggle.click();
      await confirm.getByRole("button", { name: /close/i }).click();
      await expect(confirm).toBeHidden();
      await expect(toggle).toBeChecked();
      expect(await saved()).toBe(1);

      await toggle.click();
      await expect(confirm).toContainText(
        "Tickets will be assigned without agent working hours, and the shift-end job stops.",
      );
      await confirm.getByRole("button", { name: "Confirm" }).click();
      await expect(confirm).toBeHidden();
      await expect(toggle).not.toBeChecked();
      await expect.poll(saved).toBe(0);

      await page.reload();
      dialog = await openSettings(page, "General");
      toggle = dialog.getByRole("switch", { name: "Enable agent shifts" });
      await expect(toggle).not.toBeChecked();

      // turning on stops nothing, so it asks no confirmation
      await toggle.click();
      await expect(toggle).toBeChecked();
      await expect(confirm).toBeHidden();
      await expect.poll(saved).toBe(1);
    } finally {
      await restore();
    }
  });
}

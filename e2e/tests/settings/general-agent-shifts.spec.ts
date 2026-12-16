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
        "Assign tickets only to agents on shift, and hand them over when a shift ends.",
      );

      const confirm = page.getByRole("dialog", { name: "Disable agent shifts" });
      await toggle.click();
      await confirm.getByRole("button", { name: /close/i }).click();
      await expect(confirm).toBeHidden();
      await expect(toggle).toBeChecked();
      expect(await saved()).toBe(1);

      await toggle.click();
      await expect(confirm).toContainText(
        "New tickets can go to agents who are off shift, and open tickets are no longer handed over when a shift ends.",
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

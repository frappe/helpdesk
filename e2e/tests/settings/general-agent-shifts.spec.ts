import { expect, test, uid, usePersona } from "../../helpers/fixtures";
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
      await expect(dialog).toContainText("Assign new tickets only to agents on shift.");

      const confirm = page.getByRole("dialog", { name: "Disable agent shifts" });
      await toggle.click();
      await confirm.getByRole("button", { name: /close/i }).click();
      await expect(confirm).toBeHidden();
      await expect(toggle).toBeChecked();
      expect(await saved()).toBe(1);

      await toggle.click();
      await expect(confirm).toContainText("New tickets can go to agents who are off shift.");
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

for (const [label, viewport] of [
  ["desktop", null],
  ["phone", { width: 640, height: 900 }],
] as const) {
  test(`with agent shifts off, Agents and Working Hours hide each other, and turning them on shows them without a reload (${label})`, async ({ page, api }) => {
    if (viewport) await page.setViewportSize(viewport);
    const restore = await snapshotSettings(api, ["enable_agent_shifts"]);
    const record = (
      await api.insert("HD Working Hours", {
        working_hours_name: `Shifts ${uid()}`,
        hours: [{ workday: "Monday", start_time: "09:00:00", end_time: "17:00:00" }],
      })
    ).name as string;
    try {
      await api.update("HD Settings", "HD Settings", { enable_agent_shifts: 0 });
      await page.goto("/helpdesk/tickets");
      const dialog = await openSettings(page, "Agents");
      // the modal stays open, so the next pages open from its own tabs
      const showTab = (tab: string) => dialog.getByRole("button", { name: tab, exact: true }).click();
      const hoursCells = dialog.getByRole("group", { name: /^Working hours of / });
      // the list is loaded once an agent row shows
      await expect(dialog.getByRole("button", { name: /^More for / }).first()).toBeVisible();
      await expect(hoursCells).toHaveCount(0);
      await expect(dialog.getByText("Working hours", { exact: true })).toHaveCount(0);
      await expect(dialog.getByRole("button", { name: "All working hours" })).toHaveCount(0);
      await expect(dialog).toContainText("Add agents and set their roles.");

      await showTab("Working Hours");
      await expect(dialog.getByRole("radio", { name: "Coverage" })).toHaveCount(0);
      await dialog.getByRole("button", { name: "New", exact: true }).click();
      await expect(dialog.getByRole("textbox", { name: "Name" })).toBeVisible();
      // a new record with shifts off has one tab, so no tab bar
      await expect(dialog.getByRole("tab", { name: /^Agents/ })).toBeHidden();
      await expect(dialog.getByRole("button", { name: "Add agents" })).toHaveCount(0);

      await showTab("General");
      await dialog.getByRole("switch", { name: "Enable agent shifts" }).click();
      await expect.poll(async () => (await api.get("HD Settings", "HD Settings")).enable_agent_shifts).toBe(1);

      await showTab("Agents");
      await expect(hoursCells.first()).toBeVisible();
      if (!viewport) await expect(dialog.getByText("Working hours", { exact: true })).toBeVisible();
      await expect(dialog.getByRole("button", { name: "All working hours" })).toBeVisible();

      await showTab("Working Hours");
      await expect(dialog.getByRole("radio", { name: "Coverage" })).toBeVisible();
      // agents save at once, so they need a saved record: a new one has no Agents tab
      await dialog.getByRole("button", { name: "New", exact: true }).click();
      await expect(dialog.getByRole("textbox", { name: "Name" })).toBeVisible();
      await expect(dialog.getByRole("tab", { name: /^Agents/ })).toHaveCount(0);
      await dialog.getByRole("button", { name: "New working hours" }).click();
      await dialog.getByRole("button", { name: new RegExp(record) }).click();
      await dialog.getByRole("tab", { name: /^Agents/ }).click();
      await expect(dialog.getByRole("region", { name: "Agents" })).toBeVisible();
    } finally {
      await restore();
      await api.delete("HD Working Hours", record);
    }
  });
}

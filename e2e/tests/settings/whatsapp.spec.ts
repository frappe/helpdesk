import { expect, skipGettingStarted, test, uid, usePersona } from "../../helpers/fixtures";
import { expectDenied } from "../../helpers/api";
import { openSettings } from "../../helpers/settings";

usePersona("admin");

test.beforeEach(({ page }) => skipGettingStarted(page, "Administrator"));

test("a new account creates tickets until an admin unticks Create tickets", async ({ page, api }) => {
  const name = `E2E Sales ${uid()}`;
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "WhatsApp");
  // a site with no account shows the setup screen, which has its own New button and no tabs
  const accountsTab = dialog.getByRole("tab", { name: "Accounts" });
  await expect(accountsTab.or(dialog.getByText("Connect a WhatsApp number"))).toBeVisible();
  if (await accountsTab.isVisible()) await accountsTab.click();
  await dialog.getByRole("button", { name: "New", exact: true }).click();
  await dialog.getByLabel("Account name").fill(name);
  await dialog.getByLabel("Phone ID").fill(`${Date.now()}`);
  await expect(dialog.getByLabel("Create tickets")).toBeChecked();
  await expect(dialog.getByText("Append Actions")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByText("Account created")).toBeVisible();
  try {
    expect((await api.get("WA Account", name)).append_actions.map((action) => action.append_to)).toEqual(["HD Ticket"]);

    await dialog.getByText(name, { exact: true }).click();
    await dialog.getByLabel("Create tickets").uncheck();
    // unsaved edits keep the settings modal open on Escape
    await page.keyboard.press("Escape");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Account updated")).toBeVisible();
    expect((await api.get("WA Account", name)).append_actions).toEqual([]);
  } finally {
    await api.delete("WA Account", name).catch(() => {});
  }
});

test.describe("as an agent manager", () => {
  usePersona("manager");

  test("the WhatsApp tab is hidden and accounts and settings refuse writes", async ({ page, apiAs }) => {
    await page.goto("/helpdesk/tickets");
    const dialog = await openSettings(page, "Preferences");
    await expect(dialog.getByRole("button", { name: "WhatsApp", exact: true })).toHaveCount(0);
    const manager = await apiAs("manager");
    await expectDenied(
      manager.raw("frappe.client.insert", {
        doc: { doctype: "WA Account", account_name: `E2E ${uid()}` },
      })
    );
    await expectDenied(
      manager.raw("frappe.client.set_value", {
        doctype: "WA Settings",
        name: "WA Settings",
        fieldname: "webhook_verify_token",
        value: "x",
      })
    );
  });
});

import { expect, skipGettingStarted, test, uid, usePersona } from "../../helpers/fixtures";
import { expectDenied } from "../../helpers/api";
import { openSettings } from "../../helpers/settings";
import { FakeMeta, makeWhatsAppAccount } from "../../helpers/whatsapp";

usePersona("admin");

test.beforeEach(({ page }) => skipGettingStarted(page, "Administrator"));

test("a new account creates tickets until an admin unticks Create tickets", async ({ page, api }) => {
  const name = `E2E Sales ${uid()}`;
  // a new account with a Messaging ID subscribes the app at Meta when it is saved
  const meta = new FakeMeta();
  await api.update("WA Settings", "WA Settings", { whatsapp_api_url: await meta.start() });
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "WhatsApp");
  // a site with no account shows the setup screen, which has its own New button and no tabs
  const accountsTab = dialog.getByRole("tab", { name: "Accounts" });
  await expect(accountsTab.or(dialog.getByText("Connect a WhatsApp number"))).toBeVisible();
  if (await accountsTab.isVisible()) await accountsTab.click();
  await dialog.getByRole("button", { name: "New", exact: true }).click();
  await dialog.getByLabel("Account name").fill(name);
  await dialog.getByLabel("App ID").fill("987654321012345");
  await dialog.getByLabel("Messaging ID").fill("112233445566778");
  await dialog.getByLabel("Phone ID").fill(`${Date.now()}`);
  await dialog.getByLabel("Access token").fill("e2e-token");
  await expect(dialog.getByLabel("Create tickets")).toBeChecked();
  await expect(dialog.getByText("Append action")).toHaveCount(0);
  // the first account of a site has a second step, for Meta's webhook
  const create = dialog.getByRole("button", { name: "Create", exact: true });
  const next = dialog.getByRole("button", { name: "Next", exact: true });
  await expect(create.or(next)).toBeVisible();
  if (await next.isVisible()) {
    await next.click();
    await dialog.getByPlaceholder("Paste the App Secret").fill("e2e-webhook-secret");
  }
  await create.click();
  // the save waits for the app's subscription at Meta
  await expect(page.getByText("Account created")).toBeVisible({ timeout: 30_000 });
  try {
    expect(await api.get("WA Account", name)).toMatchObject({ app: "helpdesk", append_to: "HD Ticket" });

    await dialog.getByText(name, { exact: true }).click();
    await dialog.getByLabel("Create tickets").uncheck();
    // unsaved edits keep the settings modal open on Escape
    await page.keyboard.press("Escape");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Account updated")).toBeVisible();
    expect((await api.get("WA Account", name)).append_to).toBeFalsy();
  } finally {
    await api.delete("WA Account", name).catch(() => {});
    meta.stop();
  }
});

test("an admin changes an automated message and resets it to the default", async ({ page, api }) => {
  const field = "helpdesk_no_ticket_button";
  // the tabs only show once the site has an account
  const meta = new FakeMeta();
  const account = await makeWhatsAppAccount(api, await meta.start());
  await page.goto("/helpdesk/tickets");
  const dialog = await openSettings(page, "WhatsApp");
  await dialog.getByRole("tab", { name: "Automated messages" }).click();
  const text = dialog.getByLabel("Button: no", { exact: true });
  await expect(text).toHaveValue("No, thanks");
  const reset = dialog.locator(`[data-name="${field}"]`).getByRole("button", { name: "Reset" });
  await expect(reset).toBeDisabled();
  try {
    await text.fill("Not now");
    await expect(reset).toBeEnabled();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Settings saved")).toBeVisible();
    expect((await api.get("WA Settings", "WA Settings"))[field]).toBe("Not now");

    // the default is never stored, so a later language or wording change still reaches the site
    await reset.click();
    await expect(text).toHaveValue("No, thanks");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(reset).toBeDisabled();
    expect((await api.get("WA Settings", "WA Settings"))[field]).toBeFalsy();
  } finally {
    await api.update("WA Settings", "WA Settings", { [field]: null }).catch(() => {});
    await api.delete("WA Account", account).catch(() => {});
    meta.stop();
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

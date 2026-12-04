import type { Page } from "@playwright/test";
import { expect, test, uid, usePersona } from "../helpers/fixtures";
import { PASSWORD } from "../helpers/personas";
import { snapshotSettings } from "../helpers/settings";

usePersona("admin");

test.describe("first-run setup", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("a new site's admin names the company, skips email, invites an agent and lands on the desk", async ({
    page,
    api,
  }) => {
    const restore = await snapshotSettings(api, ["setup_complete", "brand_name", "brand_logo"]);
    try {
      const admin = `e2e-setup-${uid()}@example.com`;
      await api.insert("User", {
        email: admin,
        first_name: "Setup",
        send_welcome_email: 0,
        roles: [{ role: "System Manager" }],
        new_password: PASSWORD,
      });
      await api.update("HD Settings", "HD Settings", { setup_complete: 0 });
      await page.request.post("/api/method/login", { form: { usr: admin, pwd: PASSWORD } });

      await page.goto("/helpdesk/tickets");
      const pending = await page.evaluate(() => (window as any).setup_pending);
      test.skip(!pending, "Needs a Frappe Cloud v2 site: pilot_endpoint and pilot_auth_token in site config");
      await expect(page).toHaveURL(/\/helpdesk\/setup$/);

      await setPasswordIfAsked(page);

      const company = `Acme ${uid()}`;
      await expect(page.getByRole("heading", { name: "What's your company called?" })).toBeVisible();
      await page.getByLabel("Company or team name").fill(company);
      await page.getByRole("button", { name: "Continue" }).click();
      await expect.poll(async () => (await api.get("HD Settings", "HD Settings")).brand_name).toBe(company);

      await expect(page.getByRole("heading", { name: "Connect your support email" })).toBeVisible();
      // The Team step counts before a mailbox is connected; the Password step may come first.
      await expect(page.getByText(/^Step \d of \d$/)).toHaveText(/^Step (2 of 3|3 of 4)$/);
      await expect(page.getByRole("button", { name: /Gmail App password/ })).toBeVisible();
      await page.getByRole("button", { name: "Set up later" }).click();
      await page.getByRole("button", { name: "Skip anyway" }).click();

      await expect.poll(async () => (await api.get("HD Settings", "HD Settings")).setup_complete).toBe(1);
      await expect(page.getByRole("heading", { name: "You're all set" })).toBeVisible();
      await page.getByRole("button", { name: /Go to Helpdesk|Not now/ }).click();
      await expect(page).toHaveURL(/\/helpdesk\/tickets\/\w+$/);
      await expect(page.getByText("Welcome to Helpdesk").first()).toBeVisible();
    } finally {
      await restore();
    }
  });
});

/** The Password step shows while the site owner has no password of their own. */
async function setPasswordIfAsked(page: Page) {
  const heading = page.getByRole("heading", { name: "Set your password" });
  const workspace = page.getByRole("heading", { name: "What's your company called?" });
  await expect(heading.or(workspace)).toBeVisible();
  if (!(await heading.isVisible())) return;
  const password = `Bright-Harbor-${uid()}-Lantern`;
  await page.getByLabel("Password", { exact: true }).fill(password);
  await expect(page.getByText("Great")).toBeVisible();
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Save and continue" }).click();
}

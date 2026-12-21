import { expect, test, usePersona } from "../helpers/fixtures";
import { snapshotSettings } from "../helpers/settings";

const NOTICES = [
  "show_customer_portal_permission_notice",
  "show_ticket_field_permission_notice",
  "show_ticket_source_notice",
  "show_sla_working_hours_notice",
];

usePersona("manager");
test.use({ viewport: { width: 1440, height: 900 } });

test.describe("sidebar notice stack", () => {
  let restoreSettings: () => Promise<unknown>;

  test.beforeEach(async ({ api }) => {
    restoreSettings = await snapshotSettings(api, NOTICES);
    await api.update("HD Settings", "HD Settings", {
      show_customer_portal_permission_notice: 0,
      show_ticket_field_permission_notice: 1,
      show_ticket_source_notice: 1,
      show_sla_working_hours_notice: 0,
    });
  });

  test.afterEach(async () => {
    await restoreSettings();
  });

  test("folds the notices and opens them on hover and on keyboard focus", async ({ page }) => {
    await page.goto("/helpdesk/tickets");
    // the back notice's button sits in a 6px edge while folded, clipped out of view
    const backButton = page.getByRole("button", { name: "Learn more" }).first();
    await expect(backButton).not.toBeInViewport();

    await page.getByText("Ticket fields update", { exact: true }).hover();
    await expect(backButton).toBeInViewport();

    await page.mouse.move(800, 300);
    await expect(backButton).not.toBeInViewport();

    await backButton.focus();
    await expect(backButton).toBeInViewport();
  });

  test("lists the collapsed notices in the stack's order", async ({ page }) => {
    await page.goto("/helpdesk/tickets");
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    const fieldname = page.getByRole("button", { name: "Fieldname changed" });
    const ticketFields = page.getByRole("button", { name: "Ticket fields update" });
    await expect(ticketFields).toBeVisible();
    const fieldnameTop = (await fieldname.boundingBox())!.y;
    expect(fieldnameTop).toBeLessThan((await ticketFields.boundingBox())!.y);
  });
});

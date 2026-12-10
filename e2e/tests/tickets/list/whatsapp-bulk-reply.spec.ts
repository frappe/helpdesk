import { join } from "node:path";
import type { Page } from "@playwright/test";
import { raiseTicket } from "../../../helpers/factories";
import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { TicketList, resetDefaultTicketView } from "../../../helpers/list";
import { personas } from "../../../helpers/personas";
import {
  FakeMeta,
  makeWhatsAppAccount,
  newWhatsAppNumber,
  receiveWhatsApp,
} from "../../../helpers/whatsapp";

usePersona("manager");

const SCREENS = process.env.SCREENS_DIR;
const meta = new FakeMeta();
let metaUrl: string;

test.beforeAll(async () => {
  metaUrl = await meta.start();
});
test.afterAll(() => meta.stop());

test.beforeEach(async ({ api }) => {
  await resetDefaultTicketView(api, personas.manager.email);
});

for (const viewport of [
  { name: "desktop", width: 1280, height: 800 },
  { name: "phone", width: 390, height: 760 },
]) {
  test.describe(viewport.name, () => {
    test.use({ viewport });

    test("rows show their source, and bulk reply is disabled while a WhatsApp ticket is selected", async ({
      page,
      context,
      api,
      apiAs,
    }) => {
      await context.grantPermissions(["clipboard-read", "clipboard-write"]);
      const id = uid();
      const email = await raiseTicket(await apiAs("customer"), `${id} email`);
      const account = await makeWhatsAppAccount(api, metaUrl);
      const whatsapp = (await receiveWhatsApp(api, account, newWhatsAppNumber())).reference_docname;
      await api.update("HD Ticket", whatsapp, { subject: `${id} whatsapp` });

      const list = new TicketList(page);
      await list.goto();
      await narrowTo(page, list, [email.name, whatsapp]);
      await expect(list.rows().filter({ hasText: id })).toHaveCount(2);
      await expect(list.row(`${id} whatsapp`).locator("[data-source]")).toHaveAttribute("data-source", "WhatsApp");
      await expect(list.row(`${id} email`).locator("[data-source]")).toHaveAttribute("data-source", "Portal");
      if (SCREENS) await shoot(page, `ticket-list-source-icons-${viewport.name}`);
      await list.select(`${id} email`, `${id} whatsapp`);
      const bar = list.selectionBar();
      await expect(bar.getByRole("button", { name: "Reply", exact: true })).toBeDisabled();

      const info = bar.getByRole("button", { name: "Bulk reply is unavailable for tickets raised via WhatsApp." });
      const blocked = page.getByText(`#${whatsapp}`, { exact: true });
      await info.hover();
      await expect(blocked).toBeVisible();
      // a click after the hover opened the card keeps it open
      await info.click();
      await expect(blocked).toBeVisible();
      await expect(page.getByText(`#${email.name}`, { exact: true })).toHaveCount(0);
      if (SCREENS) await shoot(page, `bulk-reply-whatsapp-${viewport.name}`);

      await page.keyboard.press("Escape");
      await list.row(`${id} whatsapp`).getByRole("checkbox").uncheck();
      await expect(bar.getByRole("button", { name: "Reply", exact: true })).toBeEnabled();
      await expect(info).toHaveCount(0);
    });
  });
}

// phone has no Subject quick filter, so filter by ID through the popover
async function narrowTo(page: Page, list: TicketList, names: string[]) {
  await list.chooseFilterField("ID");
  await list.chooseFilterOperator("In");
  await page.evaluate((text) => navigator.clipboard.writeText(text), names.join(", "));
  await list.filterPopover().getByPlaceholder("Search...").press("ControlOrMeta+V");
  await page.keyboard.press("Escape");
}

async function shoot(page: Page, name: string) {
  // let the dialog and toast finish animating
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(SCREENS!, `${name}-light.png`) });
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(SCREENS!, `${name}-dark.png`) });
}

import { join } from "node:path";
import type { Page } from "@playwright/test";
import type { Api } from "../../../helpers/api";
import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";
import {
  FakeMeta,
  makeWhatsAppAccount,
  newWhatsAppNumber,
  pressPromptButton,
  receiveWhatsApp,
} from "../../../helpers/whatsapp";

usePersona("agent");

const SCREENS = process.env.SCREENS_DIR || join(process.cwd(), ".factory", "screens");

const meta = new FakeMeta();
let metaUrl: string;

test.beforeAll(async () => {
  metaUrl = await meta.start();
});
test.afterAll(() => meta.stop());

/** A customer writing to a Business Number through the webhook, the way Meta delivers it. */
class Customer {
  readonly number = newWhatsAppNumber();

  private constructor(private api: Api, private account: string) {}

  static async writingTo(api: Api) {
    return new Customer(api, await makeWhatsAppAccount(api, metaUrl));
  }

  text(message: string) {
    return receiveWhatsApp(this.api, this.account, this.number, { message });
  }

  press(ticket: string, button: "helpdesk_new_ticket" | "helpdesk_no_ticket") {
    return pressPromptButton(this.api, this.account, this.number, ticket, button);
  }
}

const bubble = (page: Page, text: string) =>
  page.getByTestId("whatsapp-thread").getByText(text).first();

// one shot per theme, so every scenario lands in the UI matrix
async function shoot(page: Page, scenario: string) {
  const device = (page.viewportSize()?.width ?? 1440) < 640 ? "phone" : "desktop";
  for (const theme of ["light", "dark"]) {
    await page.evaluate((value) => document.documentElement.setAttribute("data-theme", value), theme);
    await page.screenshot({ path: join(SCREENS, `inbound-${scenario}-${device}-${theme}.png`) });
  }
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));
}

async function seeConversation(page: Page, ticket: string, ...texts: string[]) {
  await openTicket(page, ticket, "#whatsapp");
  await page.getByRole("tab", { name: "WhatsApp" }).click();
  for (const text of texts) await expect(bubble(page, text)).toBeVisible();
}

/** Close the customer's ticket, then message again and answer the Closed-Ticket Prompt. */
async function reopenAfterClosing(api: Api, customer: Customer, closed: string, held: string) {
  await api.update("HD Ticket", closed, { status: "Closed" });
  const heldMessage = await customer.text(held);
  expect(heldMessage.reference_docname).toBeFalsy();
  const [prompt] = await api.list("WA Message", {
    filters: { reference_docname: closed, direction: "Outgoing", to: heldMessage.to },
  });
  const { interactive_buttons } = await api.get("WA Message", prompt.name);
  expect(interactive_buttons.map((button: any) => button.title)).toEqual(["Create new ticket", "No, thanks"]);
  const answer = await customer.press(closed, "helpdesk_new_ticket");
  // the answer stays under the prompt; the held message moves to the new ticket
  expect(answer.reference_docname).toBe(closed);
  const ticket = (await api.get("WA Message", heldMessage.name)).reference_docname;
  expect(ticket).not.toBe(closed);
  return ticket as string;
}

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 390, height: 800 },
]) {
  test.describe(`inbound at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("the first message opens a WhatsApp ticket and later messages join it", async ({ page, api }) => {
      const customer = await Customer.writingTo(api);
      const subject = `Order ${uid()} never arrived`;
      const first = await customer.text(subject);
      const second = await customer.text("It was due on Monday");

      expect(second.reference_docname).toBe(first.reference_docname);
      expect(await api.get("HD Ticket", first.reference_docname)).toMatchObject({ source: "WhatsApp", subject });
      await page.goto("/helpdesk/tickets");
      await expect(page.getByText(subject).first()).toBeVisible();
      await seeConversation(page, first.reference_docname, subject, "It was due on Monday");
      await shoot(page, "new-ticket");
    });

    test("a closed ticket asks first, then a new ticket takes the held message", async ({ page, api }) => {
      const customer = await Customer.writingTo(api);
      const closed = (await customer.text(`Refund ${uid()} please`)).reference_docname;
      const held = `Card ${uid()} charged twice`;
      // an admin's own text, without the default's "#", still links to the new ticket
      await api.update("WA Settings", "WA Settings", { helpdesk_new_ticket_reply: "Follow {{ new_ticket }} for updates" });
      const ticket = await reopenAfterClosing(api, customer, closed, held).finally(() =>
        api.update("WA Settings", "WA Settings", { helpdesk_new_ticket_reply: null }),
      );

      expect(await api.get("HD Ticket", ticket)).toMatchObject({ source: "WhatsApp", subject: held });
      expect((await api.get("HD Ticket", closed)).status).toBe("Closed");
      await seeConversation(
        page,
        closed,
        "is closed. Do you want to raise a new one?",
        "Create new ticket",
        `Follow ${ticket} for updates`,
      );
      await shoot(page, "closed-prompt");
      // agents answer on the new ticket, so the tab offers no reply box, Comment or bubble Reply here
      await expect(page.getByRole("button", { name: "Reply", exact: true })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Comment", exact: true })).toHaveCount(0);
      await expect(page.getByTestId("whatsapp-composer")).toHaveCount(0);
      const notice = page.getByTestId("whatsapp-thread").getByRole("listitem").filter({ hasText: `Follow ${ticket}` });
      // the actions show on hovering the bubble, not the empty side of its row
      await bubble(page, `Follow ${ticket}`).hover();
      await shoot(page, "new-ticket-link");
      await notice.getByRole("link", { name: `Open ticket #${ticket}` }).click();
      await expect(page).toHaveURL(new RegExp(`/tickets/${ticket}`));
      await seeConversation(page, ticket, held);
      await expect(bubble(page, "Create new ticket")).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Reply", exact: true }).first()).toBeVisible();
      await shoot(page, "held-message-ticket");
    });
  });
}

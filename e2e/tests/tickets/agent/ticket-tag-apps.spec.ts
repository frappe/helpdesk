import type { Api } from "../../../helpers/api";
import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";

usePersona("agent");

const VIEWPORTS = {
  desktop: { width: 1280, height: 800 },
  phone: { width: 390, height: 760 },
};

async function tagOf(api: Api, name: string) {
  const tag = await api.get("Tag", name);
  return { color: tag.color, apps: tag.apps.map((row: { app_name: string }) => row.app_name) };
}

async function commentsOf(api: Api, ticket: string, commentType: string) {
  const rows = await api.list("Comment", {
    fields: ["content"],
    filters: { reference_doctype: "HD Ticket", reference_name: ticket, comment_type: commentType },
  });
  return rows.map((row) => row.content);
}

for (const [size, viewport] of Object.entries(VIEWPORTS)) {
  test(`helpdesk tags join the helpdesk app and log one Tag comment each (${size})`, async ({
    page,
    api,
    apiAs,
    ticket,
  }) => {
    const [fresh, deskMade] = [`e2e-${uid()}`, `e2e-desk-${uid()}`];
    // a tag made in Desk first, with its own colour and no app
    await api.call("frappe.desk.doctype.tag.tag.add_tag", { tag: deskMade, dt: "HD Ticket", dn: ticket.name });
    await api.update("Tag", deskMade, { color: "Teal" });

    await (await apiAs("agent")).call("helpdesk.api.tags.update_tags", {
      doctype: "HD Ticket",
      name: ticket.name,
      added: [{ name: fresh, color: "Red" }, { name: deskMade, color: "Gray" }],
    });

    expect(await tagOf(api, fresh)).toEqual({ color: "Red", apps: ["helpdesk"] });
    expect(await tagOf(api, deskMade)).toEqual({ color: "Teal", apps: ["helpdesk"] });
    expect(await commentsOf(api, ticket.name, "Tag")).toEqual(expect.arrayContaining([fresh, deskMade]));
    const infos = await commentsOf(api, ticket.name, "Info");
    expect(infos.filter((content) => content.includes("tag"))).toEqual([]);

    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setViewportSize(viewport);
    await openTicket(page, ticket.name);
    await page.getByRole("tab", { name: "Activity" }).click();
    // each Tag comment draws a tag row; the Info check above rules out the old log row
    const tagRows = page.locator("span", { has: page.locator('[data-slot="tag"]') });
    for (const tag of [fresh, deskMade]) {
      await expect(tagRows.filter({ hasText: /added tag/ }).filter({ hasText: tag }).first()).toBeVisible();
    }
    expect(errors).toEqual([]);
  });
}

test("a requester's first ticket gets the blue First Ticket tag in the helpdesk app", async ({ api }) => {
  const ticket = await api.insert("HD Ticket", {
    subject: `E2E first ${uid()}`,
    description: "<p>first</p>",
    raised_by: `e2e-first-${uid()}@example.com`,
  });

  expect((await api.get("HD Ticket", ticket.name))._user_tags).toContain("First Ticket");
  const tag = await tagOf(api, "First Ticket");
  expect(tag.color).toBe("Blue");
  expect(tag.apps).toContain("helpdesk");
});

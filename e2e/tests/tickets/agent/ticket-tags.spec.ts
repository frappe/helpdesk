import type { Page } from "@playwright/test";
import type { Api } from "../../../helpers/api";
import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";

usePersona("agent");

const VIEWPORTS = {
  desktop: { width: 1280, height: 800 },
  phone: { width: 390, height: 760 },
};

async function tagsOn(api: Api, ticket: string): Promise<string[]> {
  const doc = await api.get("HD Ticket", ticket);
  return (doc._user_tags || "").split(",").filter(Boolean).sort();
}

/** The sidebar picker; on a phone it sits in the Details tab. */
async function openSidebar(page: Page, ticket: string, phone: boolean) {
  await openTicket(page, ticket);
  if (phone) await page.getByRole("tab", { name: "Details" }).click();
  return page.getByTestId("tag-picker");
}

for (const [size, viewport] of Object.entries(VIEWPORTS)) {
  const phone = size === "phone";

  test(`agents add, create and remove ticket tags and the timeline logs them (${size})`, async ({
    page,
    api,
    ticket,
  }) => {
    const [created, existing] = [`e2e-new-${uid()}`, `e2e-old-${uid()}`];
    await api.insert("Tag", { name: existing, color: "Teal", apps: [{ app_name: "helpdesk" }] });
    // a customer's first ticket is auto-tagged; start untagged
    await api.call("helpdesk.api.tags.update_tags", {
      doctype: "HD Ticket",
      name: ticket.name,
      removed: await tagsOn(api, ticket.name),
    });
    await page.setViewportSize(viewport);
    let picker = await openSidebar(page, ticket.name, phone);

    if (phone) await picker.getByRole("button", { name: "+ Add" }).click();
    else await page.keyboard.press("g");
    const search = page.getByPlaceholder("Search or create tags");
    await search.fill(existing);
    await page.getByRole("option", { name: existing, exact: true }).click();
    await search.fill(created);
    await page.getByRole("option", { name: `Create "${created}"` }).click();
    // Purple is the last colour, so on a phone it is off screen unless the list scrolls
    await page.getByRole("button", { name: "Purple" }).click();

    await expect.poll(() => tagsOn(api, ticket.name)).toEqual([existing, created].sort());
    expect((await api.get("Tag", created)).color).toBe("Purple");
    expect((await api.get("Tag", created)).apps.map((row: { app_name: string }) => row.app_name)).toEqual([
      "helpdesk",
    ]);

    picker = await openSidebar(page, ticket.name, phone);
    await expect(picker.getByTitle(created)).toBeVisible();
    await expect(picker.getByTitle(existing)).toBeVisible();
    await expect(picker.getByTitle(created).locator("xpath=preceding-sibling::span")).toHaveClass(
      /bg-surface-purple-6/
    );

    await picker.getByTitle(created).click();
    await page.getByRole("option", { name: created, exact: true }).click();
    await page.keyboard.press("Escape");
    await expect.poll(() => tagsOn(api, ticket.name)).toEqual([existing]);
    await expect(picker.getByTitle(created)).toHaveCount(0);

    if (phone) await page.getByRole("tab", { name: "Activity" }).click();
    // one author's adds and removes fold into one plain-text row; colours stay on the chips
    const rows = page.locator("span", { has: page.locator('[data-slot="tag"]') });
    const row = rows.filter({ hasText: /added tags/ }).filter({ hasText: created });
    await expect(row).toHaveText(
      new RegExp(`added tags (${existing}, ${created}|${created}, ${existing})\\s+& removed tag ${created}$`)
    );
    await expect(row.locator('[class*="bg-surface-"]')).toHaveCount(0);
  });

  test(`a tag that another agent adds shows on the open ticket with no reload (${size})`, async ({
    page,
    pageAs,
    api,
    ticket,
  }) => {
    const tag = `e2e-live-${uid()}`;
    await api.insert("Tag", { name: tag, color: "Teal", apps: [{ app_name: "helpdesk" }] });
    const watcher = await pageAs("agent2");
    await watcher.setViewportSize(viewport);
    const watched = await openSidebar(watcher, ticket.name, phone);
    await expect(watched).toBeVisible();

    await openTicket(page, ticket.name);
    await page.keyboard.press("g");
    await page.getByPlaceholder("Search or create tags").fill(tag);
    await page.getByRole("option", { name: tag, exact: true }).click();
    await page.keyboard.press("Escape");
    await expect.poll(() => tagsOn(api, ticket.name)).toContain(tag);

    await expect(watched.getByTitle(tag)).toBeVisible();
    if (!phone) {
      // the palette reads the ticket doc, whose tags follow live changes; the tick is its only svg
      await watcher.keyboard.press("Control+k");
      await watcher.getByRole("combobox", { name: /Search commands/ }).fill("Tags");
      await watcher.getByRole("option", { name: /^Tags/ }).click();
      await expect(watcher.getByRole("option", { name: tag, exact: true }).locator("svg")).toHaveCount(1);
      await watcher.keyboard.press("Escape");
    }
    if (phone) await watcher.getByRole("tab", { name: "Activity" }).click();
    const rows = watcher.locator("span", { has: watcher.locator('[data-slot="tag"]') });
    // the live row names the actor, who has no other row in this feed yet
    await expect(rows.filter({ hasText: /added tag/ }).filter({ hasText: tag })).toHaveText(
      new RegExp(`^Arjun E2E\\s+added tag ${tag}$`)
    );
  });

  test(`a tag read that answers after a newer save does not bring back old chips (${size})`, async ({
    page,
    api,
    ticket,
  }) => {
    const [first, second] = [`e2e-x-${uid()}`, `e2e-y-${uid()}`];
    for (const name of [first, second])
      await api.insert("Tag", { name, color: "Teal", apps: [{ app_name: "helpdesk" }] });
    await api.call("helpdesk.api.tags.update_tags", {
      doctype: "HD Ticket",
      name: ticket.name,
      added: [{ name: first }],
      removed: await tagsOn(api, ticket.name),
    });

    // Once the first save's doc_update is in, drop later ones: no newer read may start.
    // No websocket, so every socket event comes through the long-polling route below.
    let blockDocUpdates = false;
    await page.routeWebSocket(/\/socket\.io\//, (ws) => ws.close());
    await page.route(/\/socket\.io\/.*transport=polling/, async (route) => {
      if (route.request().method() !== "GET") return route.fallback();
      try {
        const response = await route.fetch({ timeout: 0 });
        const packets = (await response.text())
          .split("\x1e")
          .filter((packet) => !(blockDocUpdates && packet.includes('"doc_update"')));
        // "6" is the engine.io no-op packet: a poll answer may not be empty
        await route.fulfill({ response, body: packets.join("\x1e") || "6" });
      } catch {
        // the page closed during a long poll
      }
    });
    // Tag reads answer at once on the server but reach the page only on release.
    let holdReads = false;
    let release!: () => void;
    const released = new Promise<void>((resolve) => (release = resolve));
    await page.route("**/api/method/frappe.client.get_value", async (route) => {
      if (!holdReads || !route.request().postData()?.includes("_user_tags")) return route.continue();
      const response = await route.fetch();
      await released;
      await route.fulfill({ response });
    });

    await page.setViewportSize(viewport);
    const picker = await openSidebar(page, ticket.name, phone);
    await expect(picker.getByTitle(first)).toBeVisible();

    holdReads = true;
    const staleRead = page.waitForRequest(
      (request) => request.url().includes("get_value") && !!request.postData()?.includes("_user_tags")
    );
    await picker.getByTitle(first).click();
    await page.getByRole("option", { name: first, exact: true }).click();
    await page.keyboard.press("Escape");
    await staleRead;
    blockDocUpdates = true;

    if (phone) await picker.getByRole("button", { name: "+ Add" }).click();
    else await page.keyboard.press("g");
    await page.getByPlaceholder("Search or create tags").fill(second);
    await page.getByRole("option", { name: second, exact: true }).click();
    await page.keyboard.press("Escape");
    await expect.poll(() => tagsOn(api, ticket.name)).toEqual([second]);
    await expect(picker.getByTitle(second)).toBeVisible();

    const answered = page.waitForResponse((response) => response.url().includes("get_value"));
    release();
    await answered;
    // a stale read would drop the chip on its next render; give it that time
    await page.waitForTimeout(500);
    await expect(picker.getByTitle(second)).toBeVisible();
  });
}

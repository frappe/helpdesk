import { expect, test, uid, usePersona } from "../../../helpers/fixtures";

usePersona("customer");

test.describe("a prefilled new ticket link", () => {
  test("fills the subject and the description, as plain text", async ({ page, api }) => {
    const subject = `E2E prefilled ${uid()}`;
    const description = "Site returns 502.\nSince 11am.\n\n<b>Checked</b> the logs.";
    const query = new URLSearchParams({ q: subject, description, utm_source: "e2e" });

    await page.goto(`/help/my-tickets/new?${query}`);
    const editor = page.locator(".ProseMirror");
    await expect(page.getByPlaceholder("A short description")).toHaveValue(subject);
    await expect(editor.locator("p")).toHaveCount(2);
    await expect(editor).toContainText("<b>Checked</b> the logs.");
    await expect(editor.locator("b, strong")).toHaveCount(0);
    await page.getByRole("button", { name: "Create ticket" }).click();
    await expect(page).toHaveURL(/\/help\/my-tickets\/\d+$/);

    const [ticket] = await api.list("HD Ticket", {
      filters: { subject },
      fields: ["description"],
    });
    expect(ticket.description).toContain("Since 11am.");
    expect(ticket.description).toContain("&lt;b&gt;Checked&lt;/b&gt;");
  });
});

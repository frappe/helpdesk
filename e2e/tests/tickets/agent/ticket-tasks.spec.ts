import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";

usePersona("agent");

test("the parent task field shows only when the ticket has tasks to pick", async ({
  page,
  api,
  ticket,
}) => {
  await openTicket(page, ticket.name, "#task");
  await expect(page.getByText("No tasks yet")).toBeVisible();
  await page.getByRole("button", { name: "Add task" }).click();
  const modal = page.getByRole("dialog", { name: "New task" });
  await expect(modal.getByLabel("Title")).toBeVisible();
  await expect(modal.getByText("Parent task")).toHaveCount(0);
  await modal.getByRole("button", { name: "Cancel" }).click();

  const title = `E2E Task ${uid()}`;
  await api.insert("HD Ticket Task", { title, ticket: ticket.name });
  await page.reload();
  await page.getByRole("button", { name: "New task" }).click();
  const newTask = page.getByRole("dialog", { name: "New task" });
  await newTask.getByRole("combobox", { name: "Search tasks on this ticket" }).click();
  await expect(page.getByRole("option", { name: title })).toBeVisible();
});

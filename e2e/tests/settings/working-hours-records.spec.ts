import { expectDenied } from "../../helpers/api";
import { expect, test, uid } from "../../helpers/fixtures";

const WORKING_HOURS = "HD Working Hours";

function workingHours(hours: Record<string, string>[]) {
  return { doctype: WORKING_HOURS, working_hours_name: `Shift ${uid()}`, hours };
}

test("managers keep working hours, agents only read them", async ({ api, apiAs }) => {
  const manager = await apiAs("manager");
  const agent = await apiAs("agent");
  const evening = workingHours([{ workday: "Monday", start_time: "16:00:00", end_time: "00:00:00" }]);

  const saved = await manager.insert(WORKING_HOURS, evening);
  try {
    expect(saved.color).toBe("Blue");
    expect((await agent.get(WORKING_HOURS, saved.name)).hours[0].end_time).toMatch(/^0?0:00:00$/);
    await expectDenied(agent.raw("frappe.client.insert", { doc: workingHours(evening.hours) }));
    await expectDenied(agent.raw("frappe.client.delete", { doctype: WORKING_HOURS, name: saved.name }));
  } finally {
    await api.delete(WORKING_HOURS, saved.name);
  }
});

test("working hours that cross midnight are refused with a clear message", async ({ apiAs }) => {
  const manager = await apiAs("manager");
  const overnight = workingHours([{ workday: "Monday", start_time: "22:00:00", end_time: "06:00:00" }]);

  const response = await manager.raw("frappe.client.insert", { doc: overnight });

  expect(response.ok()).toBeFalsy();
  expect(await response.text()).toContain("A row cannot cross midnight");
  expect(await manager.exists(WORKING_HOURS, { name: overnight.working_hours_name })).toBeFalsy();
});

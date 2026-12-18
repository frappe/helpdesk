import { useNow, watchDebounced } from "@vueuse/core";
import {
  call,
  createListResource,
  createResource,
  dayjs,
  dialog,
  toast,
} from "frappe-ui";
import { computed, type Ref, ref, shallowRef, watch } from "vue";
import { useConfigStore } from "@/stores/config";
import { toEndMinutes, toMinutes } from "@/stores/sla";
import { __ } from "@/translation";

const DOCTYPE = "HD Working Hours";

export interface HoursRow {
  workday: string;
  start_time: string;
  end_time: string;
  break_start?: string | null;
  break_end?: string | null;
}

export interface WorkingHoursRecord {
  name: string;
  color: string;
  holiday_list?: string | null;
  hours: HoursRow[];
}

/** The open record on Settings › Working Hours: a name, "" for a new one (no name is empty), or null for the list. */
export const activeWorkingHours = ref<string | null>(null);

/** All records with their hours; one cached resource shared by every caller. */
export function useWorkingHoursList() {
  return createListResource({
    doctype: DOCTYPE,
    fields: [
      "name",
      "color",
      "holiday_list",
      {
        hours: [
          "workday",
          "start_time",
          "end_time",
          "break_start",
          "break_end",
        ],
      },
    ],
    cache: ["WorkingHoursList"],
    orderBy: "creation asc",
    pageLength: 999,
    auto: true,
  });
}

/** Copy a record as "<name> (copy)", "<name> (copy 2)"… with the same hours and color but no agents; returns its name. */
export async function duplicateWorkingHours(record: WorkingHoursRecord) {
  const rows: { name: string }[] = await call("frappe.client.get_list", {
    doctype: DOCTYPE,
    fields: ["name"],
    filters: { name: ["like", `${record.name}%`] },
    limit_page_length: 0,
  });
  const taken = rows.map((row) => row.name);
  let copyName = __("{0} (copy)", [record.name]);
  for (let n = 2; taken.includes(copyName); n++) {
    copyName = __("{0} (copy {1})", [record.name, String(n)]);
  }
  const copy = await call("frappe.client.insert", {
    doc: {
      doctype: DOCTYPE,
      working_hours_name: copyName,
      color: record.color,
      holiday_list: record.holiday_list,
      hours: record.hours.map(
        ({ workday, start_time, end_time, break_start, break_end }) => ({
          workday,
          start_time,
          end_time,
          break_start,
          break_end,
        })
      ),
    },
  });
  return copy.name as string;
}

/** Ask to delete a record, or say what still uses it; calls onDeleted once it is gone. */
export async function deleteWorkingHours(name: string, onDeleted: () => void) {
  // Frappe's own link lookup, so it counts every DocType that links these hours.
  const usage = await call("frappe.desk.form.linked_with.get", {
    doctype: DOCTYPE,
    docname: name,
  });
  const users = usageText(usage);
  if (users) {
    const message = users.single
      ? __('{0} uses "{1}". Move it to other working hours first.', [
          users.text,
          name,
        ])
      : __('{0} use "{1}". Move them to other working hours first.', [
          users.text,
          name,
        ]);
    dialog.confirm({
      title: __("Cannot delete"),
      message,
      actions: [
        { label: __("OK"), variant: "solid", onClick: ({ close }) => close() },
      ],
    });
    return;
  }
  dialog.danger({
    title: __("Delete working hours"),
    message: __('Delete "{0}"? This cannot be undone.', [name]),
    onConfirm: async () => {
      await call("frappe.client.delete", { doctype: DOCTYPE, name });
      toast.success(__("Working hours deleted."));
      onDeleted();
    },
  });
}

/** e.g. "2 agents and 1 SLA policy", or null when nothing links these hours; single picks "uses" over "use". */
function usageText(
  usage: Record<string, { docs?: unknown[]; hidden_count?: number }>
) {
  // Each DocType maps to { docs, hidden_count }; hidden ones still count as users.
  const linkCount = (doctype: string) =>
    (usage?.[doctype]?.docs?.length ?? 0) +
    (usage?.[doctype]?.hidden_count ?? 0);
  const agents = linkCount("HD Agent");
  const policies = linkCount("HD Service Level Agreement");
  if (!agents && !policies) return null;
  const agentText =
    agents === 1 ? __("1 agent") : __("{0} agents", [String(agents)]);
  const policyText =
    policies === 1
      ? __("1 SLA policy")
      : __("{0} SLA policies", [String(policies)]);
  const text =
    agents && policies
      ? __("{0} and {1}", [agentText, policyText])
      : agents
      ? agentText
      : policyText;
  return { text, single: agents + policies === 1 };
}

export interface AgentHours {
  name: string;
  agent_name: string;
  email: string;
  user_image?: string;
  working_hours: { working_hours: string }[];
}

/** Active agents with their linked records; one cached resource shared by every caller. */
export function useAgentHours() {
  return createListResource({
    doctype: "HD Agent",
    fields: [
      "name",
      "agent_name",
      "user_image",
      "user.email",
      { working_hours: ["working_hours"] },
    ],
    filters: { is_active: 1 },
    cache: ["AgentWorkingHours"],
    orderBy: "agent_name asc",
    // Loads at most 999 agents: past that, counts and coverage leave the rest out.
    pageLength: 999,
    auto: true,
  });
}

export const AGENTS_PAGE_LENGTH = 10;

/** Active agents on `record`'s hours (onHours) or not, searched on the server, a page at a time.
 * Asks for one extra row to know if more exist. */
export function useAgentsPage(record: Ref<string>, onHours: boolean) {
  const search = ref("");
  const limit = ref(AGENTS_PAGE_LENGTH);
  const resource = createResource<AgentHours[]>({
    url: "helpdesk.api.working_hours.get_agents",
    makeParams: () => ({
      working_hours: record.value,
      on_hours: onHours,
      search: search.value.trim(),
      limit: limit.value + 1,
    }),
  });
  const agents = computed(() => (resource.data ?? []).slice(0, limit.value));
  const hasMore = computed(() => (resource.data?.length ?? 0) > limit.value);
  const reload = () => resource.reload();
  function loadMore() {
    limit.value += AGENTS_PAGE_LENGTH;
    reload();
  }
  watchDebounced(
    search,
    () => {
      limit.value = AGENTS_PAGE_LENGTH;
      reload();
    },
    { debounce: 300 }
  );
  watch(record, reload);
  return { resource, agents, search, hasMore, loadMore, reload };
}

/** Agents added to or removed from a record on its form, saved with the form's Save. */
export interface PendingAgents {
  added: AgentHours[];
  removed: AgentHours[];
}

export const includesAgent = (list: AgentHours[], agent: AgentHours) =>
  list.some((item) => item.name === agent.name);

/** True when the search is empty or in the name or email, as get_agents matches. */
export function matchesSearch(agent: AgentHours, search: string) {
  const text = search.trim().toLowerCase();
  return (
    !text ||
    agent.agent_name.toLowerCase().includes(text) ||
    (agent.email ?? "").toLowerCase().includes(text)
  );
}

/** Links and unlinks agents on the HD Agent field; their other hours stay. */
export const updateAgents = (
  record: string,
  changes: { add?: string[]; remove?: string[] }
) =>
  call("helpdesk.api.working_hours.update_agents", {
    working_hours: record,
    ...changes,
  });

/** Active agents per record name, counted on the server; records with none are left out. */
export function useAgentCounts() {
  return createResource<Record<string, number>>({
    url: "helpdesk.api.working_hours.agent_counts",
    cache: ["WorkingHoursAgentCounts"],
    auto: true,
  });
}

/** "1 agent", "7 agents". */
export const agentCount = (count: number) =>
  count === 1 ? __("1 agent") : __("{0} agents", [String(count)]);

/** make() while agent shifts are on, else null. Not `auto: false`: the cached resource
 * would then stay unloaded for every later caller. */
export function whileAgentShifts<T>(make: () => T) {
  const config = useConfigStore();
  const resource = shallowRef<T | null>(null);
  watch(
    () => config.agentShifts,
    (on) => (resource.value = on ? make() : null),
    { immediate: true }
  );
  return resource;
}

export const recordsOf = (agent: AgentHours) =>
  (agent.working_hours ?? []).map((row) => row.working_hours);

/** Sends only the added or removed record, so the agent's other hours stay even when this list is stale. */
export async function setAgentWorkingHours(agent: AgentHours, names: string[]) {
  const current = recordsOf(agent);
  const added = names.find((name) => !current.includes(name));
  const removed = current.find((name) => !names.includes(name));
  const record = added || removed;
  if (!record) return;
  const setLinked = (linked: boolean) => {
    agent.working_hours = linked
      ? [...(agent.working_hours ?? []), { working_hours: record }]
      : recordsOf(agent)
          .filter((name) => name !== record)
          .map((name) => ({ working_hours: name }));
  };
  setLinked(Boolean(added));
  try {
    await call(
      "helpdesk.api.working_hours.update_agents",
      added
        ? { working_hours: record, add: [agent.name] }
        : { working_hours: record, remove: [agent.name] }
    );
  } catch (error) {
    setLinked(!added);
    toast.error(
      (error as { messages?: string[] })?.messages?.[0] ||
        __("Could not save the working hours.")
    );
  }
}

export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

export const MINUTES_IN_DAY = 24 * 60;

// Literal class names, so Tailwind builds them; same tokens as a frappe-ui Badge.
export const COLORS: Record<string, string> = {
  Gray: "bg-surface-gray-2 border-outline-gray-2 text-ink-gray-6",
  Blue: "bg-surface-blue-2 border-outline-blue-3 text-ink-blue-7",
  Cyan: "bg-surface-cyan-2 border-outline-cyan-3 text-ink-cyan-7",
  Teal: "bg-surface-teal-2 border-outline-teal-3 text-ink-teal-7",
  Green: "bg-surface-green-2 border-outline-green-3 text-ink-green-7",
  Yellow: "bg-surface-yellow-2 border-outline-yellow-3 text-ink-yellow-7",
  Amber: "bg-surface-amber-2 border-outline-amber-3 text-ink-amber-7",
  Orange: "bg-surface-orange-2 border-outline-orange-3 text-ink-orange-7",
  Pink: "bg-surface-pink-2 border-outline-pink-3 text-ink-pink-7",
  Purple: "bg-surface-purple-2 border-outline-purple-3 text-ink-purple-7",
  Violet: "bg-surface-violet-2 border-outline-violet-3 text-ink-violet-7",
};

export const colorClass = (color: string) => COLORS[color] || COLORS.Gray;

// Solid dots: the pale bar fill is too faint at 10px. Tailwind builds no bg-ink-*, so bg-current takes the ink.
const DOTS: Record<string, string> = {
  Gray: "bg-current text-ink-gray-5",
  Blue: "bg-current text-ink-blue-5",
  Cyan: "bg-current text-ink-cyan-5",
  Teal: "bg-current text-ink-teal-5",
  Green: "bg-current text-ink-green-5",
  Yellow: "bg-current text-ink-yellow-5",
  Amber: "bg-current text-ink-amber-5",
  Orange: "bg-current text-ink-orange-5",
  Pink: "bg-current text-ink-pink-5",
  Purple: "bg-current text-ink-purple-5",
  Violet: "bg-current text-ink-violet-5",
};

export const dotClass = (color: string) => DOTS[color] || DOTS.Gray;

/** "08:00" for 480; 1440 (midnight as an end) shows as "00:00". */
export function formatMinutes(minutes: number): string {
  const hours = Math.floor(minutes / 60) % 24;
  return `${pad(hours)}:${pad(Math.round(minutes % 60))}`;
}

export function rowSpan(row: HoursRow): [number, number] {
  return [toMinutes(row.start_time), toEndMinutes(row.end_time)];
}

/** e.g. ["Mon–Fri 08:00–17:00", "Sat 10:00–14:00"]. */
export function summarizeHours(hours: HoursRow[]): string[] {
  return groupDays((day) => {
    const row = hours.find((item) => item.workday === day);
    return row ? spanText(rowSpan(row)) : "";
  }).map((group) => `${group.days} ${group.text}`);
}

/** The hours most days share, e.g. "08:00–16:00", and notes for the days that differ
 * ("Tue from 15:30"). Breaks are left out: the record's form shows them. */
export function describeHours(hours: HoursRow[]) {
  const rows = WEEKDAYS.map((day) =>
    hours.find((row) => row.workday === day)
  ).filter((row) => row !== undefined);
  const texts = rows.map((row) => spanText(rowSpan(row)));
  // a stable sort, so on a tie the first weekday's hours win
  const usual = [...texts].sort(
    (first, second) => count(texts, second) - count(texts, first)
  )[0];
  if (!usual) return { usual: "", notes: [] };
  const usualRow = rows[texts.indexOf(usual)];
  const notes = rows
    .filter((row, index) => texts[index] !== usual)
    .map((row) => differenceText(row, usualRow));
  return { usual, notes };
}

function count(texts: string[], text: string) {
  return texts.filter((item) => item === text).length;
}

function differenceText(row: HoursRow, usual: HoursRow) {
  const day = row.workday.slice(0, 3);
  const [start, end] = rowSpan(row);
  const [usualStart, usualEnd] = rowSpan(usual);
  if (end === usualEnd) return __("{0} from {1}", [day, formatMinutes(start)]);
  if (start === usualStart)
    return __("{0} until {1}", [day, formatMinutes(end)]);
  return `${day} ${spanText([start, end])}`;
}

/** The weekday (0 is Monday) and minute of the day in the site's time zone; updates each minute. */
export function useWeekNow() {
  const current = useNow({ interval: 60_000 });
  return computed(() => {
    const timezone = window.timezone?.system;
    const time = timezone
      ? dayjs(current.value).tz(timezone)
      : dayjs(current.value);
    return {
      dayIndex: (time.day() + 6) % 7,
      minutes: time.hour() * 60 + time.minute(),
      date: time.format("YYYY-MM-DD"),
    };
  });
}

/** Holiday lists with a holiday on `date` (YYYY-MM-DD); reloads when the date changes. */
export function useHolidayListsOn(date: Ref<string>) {
  const holidays = createResource<{ parent: string }[]>({
    url: "frappe.client.get_list",
    makeParams: () => ({
      doctype: "HD Holiday",
      parent: "HD Service Holiday List",
      fields: ["parent"],
      filters: { holiday_date: date.value },
      limit_page_length: 0,
    }),
    auto: true,
  });
  watch(date, () => holidays.reload());
  return computed(
    () => new Set((holidays.data ?? []).map((holiday) => holiday.parent))
  );
}

/** True when the record works at this moment; a break or a holiday does not count, as for assignment. */
export function isWorkingAt(
  record: WorkingHoursRecord,
  { dayIndex, minutes }: { dayIndex: number; minutes: number },
  holidayLists: Set<string>
) {
  if (record.holiday_list && holidayLists.has(record.holiday_list)) {
    return false;
  }
  const row = record.hours.find((item) => item.workday === WEEKDAYS[dayIndex]);
  if (!row) return false;
  const [start, end] = rowSpan(row);
  return start <= minutes && minutes < end;
}

/** Consecutive days with the same text share a group, e.g. "Mon–Fri". */
function groupDays(textOf: (day: string) => string) {
  const groups: { days: string; text: string }[] = [];
  let first = 0;
  while (first < WEEKDAYS.length) {
    const text = textOf(WEEKDAYS[first]);
    let last = first;
    while (last + 1 < WEEKDAYS.length && textOf(WEEKDAYS[last + 1]) === text) {
      last++;
    }
    const days = [WEEKDAYS[first], WEEKDAYS[last]].map((day) =>
      day.slice(0, 3)
    );
    if (text)
      groups.push({ days: first === last ? days[0] : days.join("–"), text });
    first = last + 1;
  }
  return groups;
}

function spanText([start, end]: [number, number]) {
  return `${formatMinutes(start)}–${formatMinutes(end)}`;
}

function pad(value: number) {
  return String(value).padStart(2, "0");
}

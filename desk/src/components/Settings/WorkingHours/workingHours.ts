import { createListResource } from "frappe-ui";
import { ref } from "vue";
import { toEndMinutes, toMinutes } from "@/stores/sla";
import { __ } from "@/translation";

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
  hours: HoursRow[];
}

/** The open record on Settings › Working Hours: a name, "" for a new one (no name is empty), or null for the list. */
export const activeWorkingHours = ref<string | null>(null);

/** All records with their hours; one cached resource shared by every caller. */
export function useWorkingHoursList() {
  return createListResource({
    doctype: "HD Working Hours",
    fields: [
      "name",
      "color",
      {
        hours: ["workday", "start_time", "end_time", "break_start", "break_end"],
      },
    ],
    cache: ["WorkingHoursList"],
    orderBy: "creation asc",
    pageLength: 999,
    auto: true,
  });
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

export const recordsOf = (agent: AgentHours) =>
  (agent.working_hours ?? []).map((row) => row.working_hours);

/** Agents per record name; an agent with several records is in each. */
export function agentsByRecord(agents: AgentHours[]) {
  const byRecord: Record<string, AgentHours[]> = {};
  for (const agent of agents) {
    for (const record of recordsOf(agent)) {
      (byRecord[record] ??= []).push(agent);
    }
  }
  return byRecord;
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

/** Per group of days, the hours when no record works (breaks count as not working). */
export function hoursWithoutShift(records: WorkingHoursRecord[]) {
  return groupDays((day) => {
    const working = records.flatMap((record) => workingSpans(record, day));
    const free = subtract([[0, MINUTES_IN_DAY]], working);
    if (free.length === 1 && free[0][1] - free[0][0] === MINUTES_IN_DAY) {
      return __("All day");
    }
    return free.map(spanText).join(", ");
  });
}

/** Per group of days, the hours when the clock records work and no agent record works. */
export function clockHoursWithoutAgents(
  clock: WorkingHoursRecord[],
  agentRecords: WorkingHoursRecord[]
) {
  return groupDays((day) => {
    const running = clock.flatMap((record) => workingSpans(record, day));
    const working = agentRecords.flatMap((record) => workingSpans(record, day));
    // the complement of the complement merges overlapping clock spans
    const merged = subtract(FULL_DAY, subtract(FULL_DAY, running));
    return subtract(merged, working).map(spanText).join(", ");
  });
}

const FULL_DAY: [number, number][] = [[0, MINUTES_IN_DAY]];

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
    const days = [WEEKDAYS[first], WEEKDAYS[last]].map((day) => day.slice(0, 3));
    if (text) groups.push({ days: first === last ? days[0] : days.join("–"), text });
    first = last + 1;
  }
  return groups;
}

function workingSpans(record: WorkingHoursRecord, day: string) {
  const row = record.hours.find((item) => item.workday === day);
  if (!row) return [];
  const breaks: [number, number][] =
    row.break_start && row.break_end
      ? [[toMinutes(row.break_start), toMinutes(row.break_end)]]
      : [];
  return subtract([rowSpan(row)], breaks);
}

function subtract(spans: [number, number][], cuts: [number, number][]) {
  return cuts.reduce(
    (rest, [cutStart, cutEnd]) =>
      rest.flatMap(([start, end]) =>
        [
          [start, Math.min(end, cutStart)],
          [Math.max(start, cutEnd), end],
        ].filter(([from, to]) => to > from) as [number, number][]
      ),
    spans
  );
}

function spanText([start, end]: [number, number]) {
  return `${formatMinutes(start)}–${formatMinutes(end)}`;
}

function pad(value: number) {
  return String(value).padStart(2, "0");
}

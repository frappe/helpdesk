import { __ } from "@/translation";
import { getDateFormat } from "@/utils";
import { serverInstant } from "@helpdesk/shared/utils";
import { dayjs, dayjsLocal, type Dayjs } from "frappe-ui";
import calendar from "dayjs/plugin/calendar";

dayjs.extend(calendar);

export interface ExpiryPreset {
  label: string;
  short: string;
  /** Null means the status never clears. */
  expiresOn: () => Dayjs | null;
  never?: true;
  /** The timer a status that can expire starts on. */
  isDefault?: true;
}

const TIME_FORMAT = "h:mm A";

// a function so the labels translate at render
export function expiryPresets(): ExpiryPreset[] {
  const after = (hours: number) => () => dayjsLocal().add(hours, "hour");
  return [
    { label: __("1 hour"), short: "1h", expiresOn: after(1) },
    { label: __("4 hours"), short: "4h", expiresOn: after(4) },
    {
      label: __("Today"),
      short: __("Today"),
      isDefault: true,
      expiresOn: () => dayjsLocal().endOf("day"),
    },
    {
      label: __("This week"),
      short: __("Week"),
      expiresOn: () => dayjsLocal().endOf("week"),
    },
    {
      label: __("Never"),
      short: __("Never"),
      never: true,
      expiresOn: () => null,
    },
  ];
}

export function expiryLabel(expiresOn: string): string {
  return expiresOn ? formatExpiry(dayjsLocal(expiresOn)) : "";
}

/** "3:15 PM", "Tomorrow 9:00 AM" or "Fri 9:00 AM" for a time on the agent's clock. */
export function formatExpiry(local: Dayjs): string {
  const date = getDateFormat();
  return local.calendar(dayjsLocal(), {
    sameDay: TIME_FORMAT,
    nextDay: `[${__("Tomorrow")}] ${TIME_FORMAT}`,
    nextWeek: `ddd ${TIME_FORMAT}`,
    sameElse: date,
    lastDay: date,
    lastWeek: date,
  });
}

/** "at 3:15 PM", "tomorrow at 9:00 AM" or "on Fri, 12 Dec at 9:00 AM". */
export function expiryPhrase(expiresOn: string): string {
  if (!expiresOn) return "";
  const local = dayjsLocal(expiresOn);
  const now = dayjsLocal();
  const time = local.format(TIME_FORMAT);
  if (local.isSame(now, "day")) return __("at {0}", [time]);
  if (local.isSame(now.add(1, "day"), "day")) {
    return __("tomorrow at {0}", [time]);
  }
  return __("on {0} at {1}", [local.format("ddd, D MMM"), time]);
}

export function expiryRemaining(expiresOn: string, now: Date): string {
  if (!expiresOn) return "";
  // rounded, so a fresh 1h reads "1h", not "59m"
  const minutes = Math.round(
    serverInstant(expiresOn).diff(now, "minute", true)
  );
  if (minutes < 1) return __("<1m");
  const left = dayjs.duration(minutes, "minute");
  const days = Math.floor(left.asDays());
  const parts = days
    ? [`${days}d`, left.hours() && `${left.hours()}h`]
    : [
        left.hours() && `${left.hours()}h`,
        left.minutes() && `${left.minutes()}m`,
      ];
  return parts.filter(Boolean).join(" ");
}

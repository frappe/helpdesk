import { dayjs, dayjsLocal, toast } from "frappe-ui";

import { __ } from "./translation";

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const MONTH = 30 * DAY;
const YEAR = 365 * DAY;

export function prettyDate(date) {
  if (!date) return "";

  if (typeof date == "string") {
    date = dayjsLocal(date);
  }

  let nowDatetime = dayjsLocal();
  let diff = nowDatetime.diff(date, "seconds");
  let absDiff = Math.abs(diff);

  // Day-level labels ("Yesterday", "N days ago"...) count calendar dates, not
  // elapsed 24h windows — otherwise they track time-of-day and an event lands
  // in the wrong day around midnight. Sub-day labels below still use elapsed
  // seconds, so recent events keep precise "minutes/hours ago".
  let dayDiff = nowDatetime.startOf("day").diff(date.startOf("day"), "day");

  if (isNaN(dayDiff)) return "";

  // Return long format of time difference
  if (absDiff < 86400) {
    // Within a day — show sub-day granularity (past or future).
    if (absDiff < 60) return __("Just now");
    if (diff >= 0) {
      if (absDiff < 120) return __("1 minute ago");
      if (absDiff < 3600)
        return __("{0} minutes ago", [Math.floor(absDiff / 60)]);
      if (absDiff < 7200) return __("1 hour ago");
      return __("{0} hours ago", [Math.floor(absDiff / 3600)]);
    }
    if (absDiff < 120) return __("In 1 minute");
    if (absDiff < 3600)
      return __("In {0} minutes", [Math.floor(absDiff / 60)]);
    if (absDiff < 7200) return __("In 1 hour");
    return __("In {0} hours", [Math.floor(absDiff / 3600)]);
  } else if (diff < 0) {
    const ahead = -dayDiff;
    if (ahead === 1) {
      return __("Tomorrow");
    } else if (ahead < 7) {
      return __("In {0} days", [ahead]);
    } else if (ahead < 31) {
      return __("In {0} weeks", [Math.floor(ahead / 7)]);
    } else if (ahead < 365) {
      return __("In {0} months", [Math.floor(ahead / 30)]);
    } else if (ahead < 730) {
      return __("In 1 year");
    } else {
      return __("In {0} years", [Math.floor(ahead / 365)]);
    }
  } else {
    if (dayDiff === 1) {
      return __("Yesterday");
    } else if (dayDiff < 7) {
      return __("{0} days ago", [dayDiff]);
    } else if (dayDiff < 14) {
      return __("1 week ago");
    } else if (dayDiff < 31) {
      return __("{0} weeks ago", [Math.floor(dayDiff / 7)]);
    } else if (dayDiff < 62) {
      return __("1 month ago");
    } else if (dayDiff < 365) {
      return __("{0} months ago", [Math.floor(dayDiff / 30)]);
    } else if (dayDiff < 730) {
      return __("1 year ago");
    } else {
      return __("{0} years ago", [Math.floor(dayDiff / 365)]);
    }
  }
}

export function timeAgo(date) {
  return prettyDate(date);
}

/** Format a duration using its two most significant units, e.g. "1d 9h" */
// The server's rule (HD Service Level Agreement): a milestone fails only when met after its due time.
export function isSlaMissed(metOn: string, due?: string | null) {
  return Boolean(due) && dayjsLocal(metOn).isAfter(dayjsLocal(due));
}

export function twoUnitDuration(milliseconds: number): string {
  const duration = dayjs.duration(milliseconds);

  const years = duration.years();
  const months = duration.months();
  const days = duration.days();
  const hours = duration.hours();
  const minutes = duration.minutes();
  const seconds = duration.seconds();

  if (years > 0) {
    return __("{0}y {1}mo", [years, months]);
  } else if (months > 0) {
    return __("{0}mo {1}d", [months, days]);
  } else if (days > 0) {
    return __("{0}d {1}h", [days, hours]);
  } else if (hours > 0) {
    return __("{0}h {1}m", [hours, minutes]);
  } else if (minutes > 0) {
    return seconds > 0
      ? __("{0}m {1}s", [minutes, seconds])
      : __("{0}m", [minutes]);
  }
  return __("{0}s", [seconds]);
}

export function isContentEmpty(content: string) {
  if (!content || content === null || content === undefined) {
    return true;
  }
  const parser = new DOMParser();
  const doc = parser.parseFromString(content, "text/html");
  if (doc.body.querySelector("img, video, iframe")) {
    return false;
  }
  return !doc.body.textContent?.trim();
}

// Plain-text mail has no markup, so its newlines would collapse into one paragraph.
export function plainTextToHtml(content: string) {
  const doc = new DOMParser().parseFromString(content || "", "text/html");
  if (doc.body.children.length) return content;
  return `<div class="whitespace-pre-wrap">${doc.body.innerHTML}</div>`;
}

// Lucide names are plain ASCII, so any emoji-presentation or pictographic
// character (or a variation selector, for keycaps like 1️⃣) means a legacy emoji.
export function isEmoji(str: string): boolean {
  return /\p{Emoji_Presentation}|\p{Extended_Pictographic}|\uFE0F/u.test(str);
}

/**
 * Compact relative duration between `target` and now, ignoring direction.
 * Examples: `1y`, `4 days 4h`, `2h 20m`, `5m`.
 */
export function shortDuration(target: string): string {
  const seconds = Math.abs(dayjsLocal(target).diff(dayjsLocal(), "second"));
  if (seconds >= YEAR) {
    const years = Math.floor(seconds / YEAR);
    return `${years} ${years === 1 ? "year" : "years"}`;
  }
  if (seconds >= MONTH) {
    const months = Math.floor(seconds / MONTH);
    return `${months} ${months === 1 ? "month" : "months"}`;
  }
  if (seconds >= DAY) {
    const days = Math.floor(seconds / DAY);
    const hours = Math.floor((seconds % DAY) / HOUR);
    const dayLabel = days === 1 ? __("1 day") : __("{0} days", [days]);
    return hours ? `${dayLabel} ${__("{0}h", [hours])}` : dayLabel;
  }
  if (seconds >= HOUR) {
    const hours = Math.floor(seconds / HOUR);
    const minutes = Math.floor((seconds % HOUR) / MINUTE);
    return minutes ? __("{0}h {1}m", [hours, minutes]) : __("{0}h", [hours]);
  }
  return __("{0}m", [Math.floor(seconds / MINUTE)]);
}

/**
 * Convert `link_filters` from the stored list format to the dict format that
 * `frappe.desk.search.search_link` expects.
 * @example
 * // in:  '[["User", "name", "in", ["a@x.com", "b@x.com"]]]'
 * // out: { name: ["in", ["a@x.com", "b@x.com"]] }
 */
export function parseLinkFilters(linkFilters: string) {
  const conditions = JSON.parse(linkFilters);
  if (!Array.isArray(conditions)) return conditions;
  return Object.fromEntries(
    conditions.map((condition) => {
      const [fieldname, operator, value] =
        condition.length === 4 ? condition.slice(1) : condition;
      return [fieldname, operator === "=" ? value : [operator, value]];
    })
  );
}

type DropdownOption = { label: string; value: string | number };

export function parseApiOptions(
  options: string[] | DropdownOption[]
): DropdownOption[] | [] {
  if (!options?.length) return [];
  return (
    options
      .filter((o) => Boolean(o))
      .map((o) => {
        if (
          typeof o === "object" &&
          o.hasOwnProperty("label") &&
          o.hasOwnProperty("value")
        ) {
          return o;
        } else {
          return {
            label: o?.toString(),
            value: o as string,
          };
        }
      }) || []
  );
}

export function getErrorMessage(
  error: any,
  showToast: boolean = false,
  fallback: string = ""
): string {
  const msg = error?.messages?.join(", ") || error?.message || fallback;
  if (showToast) {
    toast.error(msg);
  }
  return msg;
}

/** Toasts who `invite_by_email`, or a call answering in its shape, invited and skipped. */
export function handleInviteUserSuccess(
  data: Record<
    | "disabled_user_emails"
    | "accepted_invite_emails"
    | "pending_invite_emails"
    | "invited_emails",
    string[]
  >
) {
  const list = (emails: string[]) => emails.join(", ");
  if (data.invited_emails.length)
    toast.success(__("{0} invited successfully", list(data.invited_emails)));
  if (data.disabled_user_emails.length)
    toast.info(
      __("{0} already present and disabled", list(data.disabled_user_emails))
    );
  if (data.pending_invite_emails.length)
    toast.info(__("{0} already invited", list(data.pending_invite_emails)));
  if (data.accepted_invite_emails.length)
    toast.info(__("{0} already present", list(data.accepted_invite_emails)));
}

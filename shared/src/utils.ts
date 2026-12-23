import { useClipboard } from "@vueuse/core";
import { call, dayjs, dialog, getConfig, toast } from "frappe-ui";
import type { Ref } from "vue";

import { setupCustomizations, withLegacyCloseContext } from "./formScripts";
import { dayjsLocal } from "./timezone";
import { __ } from "./translation";

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const MONTH = 30 * DAY;
const YEAR = 365 * DAY;

// Studio portal, outside the desk SPA.
export const CUSTOMER_PORTAL_ROOT = "/help";

export const isMac = navigator.userAgent.includes("Mac OS X");

/**
 * Delete in its own red group, so the menu draws a divider above it, as
 * frappe-ui marks a danger action.
 * @param {Object} config - Configuration object
 * @param {Ref<boolean>} config.isConfirmingDelete - Ref to track confirmation state
 * @param {Function} config.onConfirmDelete - Callback when delete is confirmed
 * @returns {Array} A menu group for use in dropdowns
 */
export function ConfirmDelete({ isConfirmingDelete, onConfirmDelete }) {
  return [
    {
      group: __("Danger"),
      hideLabel: true,
      options: [
        {
          label: __("Delete"),
          icon: "lucide-trash-2",
          theme: "red",
          // preventDefault keeps the menu open so the confirm row can replace this one
          onClick: (event) => {
            event.preventDefault();
            isConfirmingDelete.value = true;
          },
          condition: () => !isConfirmingDelete.value,
        },
        {
          label: __("Confirm Delete"),
          icon: "lucide-trash-2",
          theme: "red",
          onClick: () => {
            onConfirmDelete();
            isConfirmingDelete.value = false;
          },
          condition: () => isConfirmingDelete.value,
        },
      ],
    },
  ];
}

// Guests see quick links, so allow only paths, web and mail URLs.
export const SAFE_LINK_PATTERN = "(/|https?://\\w|mailto:\\S).*";
const SAFE_LINK = new RegExp(`^${SAFE_LINK_PATTERN}`, "i");

export function isValidLink(link?: { label?: string; url?: string }) {
  return (
    Boolean(link?.label?.trim()) && SAFE_LINK.test(link?.url?.trim() || "")
  );
}

export function linkError(url?: string) {
  const value = url?.trim();
  return value && !SAFE_LINK.test(value)
    ? __("Start with http://, https://, mailto: or /")
    : "";
}

/** Saves one setting; a save while one is running is dropped, as a second save would fail on the stale timestamp. */
export function saveSetting(
  settings,
  fieldname: string,
  value: boolean | number
) {
  if (settings.setValue.loading) return;
  settings.setValue.submit(
    { [fieldname]: value },
    {
      onSuccess: () => toast.success(__("Settings updated")),
      onError: (error) =>
        getErrorMessage(error, true, __("Couldn't save the setting")),
    }
  );
}

export function linkTarget(openInNewTab?: boolean | number) {
  return openInNewTab
    ? { target: "_blank", rel: "noopener" }
    : { target: "_self" };
}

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
    if (absDiff < 3600) return __("In {0} minutes", [Math.floor(absDiff / 60)]);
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

/**
 * The moment a server datetime names, for comparisons and durations. These do
 * not depend on the zone a date shows in, so skip `dayjsLocal`'s conversion:
 * it, and every later op on a zoned value, builds an `Intl` formatter.
 */
export function serverInstant(date: string) {
  const systemTimezone = getConfig("systemTimezone");
  if (!systemTimezone) return dayjs(date);
  return dayjs(dayjs.tz(date, systemTimezone).valueOf());
}

// Server rule: a milestone fails only when met after its due time.
export function isSlaMissed(metOn: string, due?: string | null) {
  return Boolean(due) && serverInstant(metOn).isAfter(serverInstant(due));
}

/** Format a duration using its two most significant units, e.g. "1d 9h" */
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

// Keep plain-text newlines, which HTML would collapse.
export function plainTextToHtml(content: string) {
  const doc = new DOMParser().parseFromString(content || "", "text/html");
  if (doc.body.children.length) return content;
  return `<div class="whitespace-pre-wrap">${doc.body.innerHTML}</div>`;
}

// Heading ids only; article URLs take the server's `title_slug`.
function slugify(text = "") {
  return text
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-")
    .replace(/^-|-$/g, "");
}

// Same ids on desk and portal so `#heading` links work; saved ids win.
export function addHeadingIds(html: string) {
  const doc = new DOMParser().parseFromString(html || "", "text/html");
  const used = new Set<string>();
  const headings = Array.from(
    doc.querySelectorAll("h1, h2, h3, h4, h5, h6")
  ).map((heading) => {
    const text = heading.textContent?.trim() || "";
    const base = heading.id || slugify(text) || "section";
    let id = base;
    for (let n = 2; used.has(id); n++) id = `${base}-${n}`;
    used.add(id);
    heading.id = id;
    return { id, text, level: Number(heading.tagName[1]) };
  });
  return { html: doc.body.innerHTML, headings };
}

// Scoped to the article: the icon sprite's <symbol>s reuse ids like `settings`.
export function findArticleHeading(id: string) {
  // `#` alone is not a selector: an article without headings asks for "".
  if (!id) return null;
  return document.querySelector<HTMLElement>(`.ProseMirror #${CSS.escape(id)}`);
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
  const seconds = Math.abs(serverInstant(target).diff(dayjs(), "second"));
  if (seconds >= YEAR) {
    const years = Math.floor(seconds / YEAR);
    return countLabel(years, __("1 year"), __("{0} years"));
  }
  if (seconds >= MONTH) {
    const months = Math.floor(seconds / MONTH);
    return countLabel(months, __("1 month"), __("{0} months"));
  }
  if (seconds >= DAY) {
    const days = Math.floor(seconds / DAY);
    const hours = Math.floor((seconds % DAY) / HOUR);
    const dayLabel = countLabel(days, __("1 day"), __("{0} days"));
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

export const SEARCH_DEBOUNCE_MS = 300;

// Mirrors frappe.handler.ALLOWED_MIMETYPES, which the server enforces for users without desk access.
const CUSTOMER_FILE_TYPES = [
  ".png",
  ".jpg",
  ".jpeg",
  ".gif",
  ".pdf",
  ".txt",
  ".csv",
  ".mov",
  ".mp4",
  ".doc",
  ".docx",
  ".xls",
  ".xlsx",
  ".odt",
  ".ods",
];

// Undefined for agents, who may upload anything.
export function uploadableFileTypes(isAgent: boolean) {
  return isAgent ? undefined : CUSTOMER_FILE_TYPES;
}

export const DATE_FORMATS = {
  clock: "h:mm A",
  short: "D MMM YYYY",
  step: "ddd D MMM, h:mm A",
};

export function parseJson(value: unknown, fallback: any = undefined) {
  if (!value) return fallback;
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value) ?? fallback;
  } catch {
    return fallback;
  }
}

export type ActionOptions = {
  busy?: Ref<boolean>;
  success?: string;
  fallback: string;
  /** Shows a failure here, in place of the toast. */
  error?: Ref<string>;
};

export async function runAction(
  action: () => Promise<unknown>,
  options: ActionOptions
) {
  const { busy, success, fallback, error } = options;
  if (busy?.value) return;
  if (busy) busy.value = true;
  if (error) error.value = "";
  try {
    await action();
    if (success) toast.success(success);
    return true;
  } catch (caught) {
    console.error(caught);
    const message = getErrorMessage(caught, !error, fallback);
    if (error) error.value = message;
  } finally {
    if (busy) busy.value = false;
  }
}

/** Eases a grid's height open and shut, from grid rows 0fr to 1fr. */
export const FOLD_TRANSITION = {
  enterActiveClass:
    "transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none",
  leaveActiveClass:
    "transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none",
  enterFromClass: "!grid-rows-[0fr] opacity-0",
  leaveToClass: "!grid-rows-[0fr] opacity-0",
};

/** For a `beforeinput` listener on a field that takes a whole number. */
export function keepDigitsOnly(event: InputEvent) {
  if (/\D/.test(event.data ?? "")) event.preventDefault();
}

export function setValues(
  doctype: string,
  name: string,
  values: Record<string, unknown>
) {
  return call("frappe.client.set_value", { doctype, name, fieldname: values });
}

// Form script actions call `close()` or `close.close()`, as on the desk.
function scriptDialog({ title, message, size, icon, actions }) {
  return dialog.confirm({
    title,
    message,
    size,
    icon,
    actions: withLegacyCloseContext(actions),
  });
}

// The desk's context, so existing scripts keep working.
export async function runFormScripts(
  data,
  context,
  extra: Record<string, unknown> = {}
) {
  await setupCustomizations(data, {
    call: context.call,
    router: context.router,
    $dialog: scriptDialog,
    ...extra,
  });
  return data._customActions || [];
}

export function askConfirm({ title, message, label, theme, action }) {
  return dialog.confirm({
    title,
    message,
    theme,
    confirmLabel: label,
    cancelLabel: __("Cancel"),
    onConfirm: action,
  });
}

export function updateTicket(name: string, values: Record<string, unknown>) {
  return setValues("HD Ticket", name, values);
}

// Args already went through `__()`, so the extractor sees the literals.
export function countLabel(count: number, singular: string, plural: string) {
  return count === 1 ? singular : plural.replace("{0}", String(count));
}

// "Category · 3 min read"; either part may be missing.
export function articleMeta(categoryName?: string, minutes?: number) {
  const readTime = minutes
    ? countLabel(minutes, __("1 min read"), __("{0} min read"))
    : "";
  return [categoryName, readTime].filter(Boolean).join(" · ");
}

const clipboard = useClipboard({ legacy: true });

export async function copyToClipboard(
  text: string,
  message: string = __("Copied to clipboard.")
) {
  await clipboard.copy(text);
  toast.success(message);
}

export function copyPageLink() {
  return copyToClipboard(window.location.href, __("Link copied"));
}

export function matchesQuery(query: string, ...fields: (string | undefined)[]) {
  const needle = query.trim().toLowerCase();
  return !needle || fields.join(" ").toLowerCase().includes(needle);
}

/** Submit a POST form and let the browser download the response, as for an export. */
export function postDownload(url: string, params: Record<string, string>) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = url;
  const csrfToken = (window as { csrf_token?: string }).csrf_token ?? "";
  const fields = { ...params, csrf_token: csrfToken };
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.append(input);
  }
  document.body.append(form);
  form.submit();
  form.remove();
}

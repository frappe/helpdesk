import { globalStore } from "@/stores/globalStore";
import { __ } from "@/translation";
import { getErrorMessage } from "@helpdesk/shared/utils";
import { call, createResource, toast } from "frappe-ui";
import {
  computed,
  effectScope,
  nextTick,
  onScopeDispose,
  reactive,
  ref,
  watch,
} from "vue";

const API = "helpdesk.ai.summary";
const EVENT = "helpdesk:ticket-summary";

export interface SummaryRow {
  state: "Ready" | "Generating" | "Failed";
  summary?: string;
  generated_on?: string;
  emails_read?: number;
  last_email_read?: string;
  run?: string;
  rating?: "Up" | "Down" | null;
  // false once Flow deleted the run with its idle session
  can_rate?: boolean;
  // Generating only: the run counts as stuck stuck_after seconds after started
  started?: string;
  stuck_after?: number;
}

interface SummaryData {
  enabled: boolean;
  auto: boolean;
  after: number;
  summary: SummaryRow | null;
  new_emails: number;
}

// the timeline tabs that show the card
export const SUMMARY_TABS = ["activity", "email"];

/** Ctrl+K gives focus back to its opener once it closes, and a focused tab trigger
 * selects its tab again; holding focus on Activity keeps the switch. */
export async function keepActivityTab() {
  await nextTick();
  if (!document.activeElement?.closest('[role="dialog"]')) return;
  document
    .querySelector<HTMLElement>('[role="tab"][id$="-trigger-activity"]')
    ?.focus();
}

export type TicketSummary = ReturnType<typeof createStore>;

// one store per open ticket, shared by the timeline tabs, the header menu and
// Ctrl+K; dropped when the page closes, so a later visit fetches it fresh
const stores: Record<string, TicketSummary> = {};
const users: Record<string, number> = {};
let listening = false;

/** Call in a setup or effect scope: the store lives while a scope uses it. */
export function useTicketSummary(ticket: string): TicketSummary {
  if (!listening) {
    // one handler for the app's life; it looks the ticket up per event
    globalStore().$socket.on(EVENT, onEvent);
    listening = true;
  }
  stores[ticket] ??= createStore(ticket);
  users[ticket] = (users[ticket] ?? 0) + 1;
  onScopeDispose(() => {
    if (--users[ticket]) return;
    stores[ticket].stop();
    delete stores[ticket];
    delete users[ticket];
  });
  return stores[ticket];
}

/** The store of a ticket the page already opened, for Ctrl+K. */
export function openedSummary(ticket: string): TicketSummary | undefined {
  return stores[ticket];
}

function createStore(ticket: string) {
  const resource = createResource<SummaryData>({
    url: `${API}.get_summary`,
    params: { ticket },
    auto: true,
    onSuccess: (data: SummaryData) => {
      if (data.summary?.generated_on && data.new_emails) merges.reload();
    },
  });
  // tickets merged into this one since the summary; their emails carry old dates
  const merges = createResource<{ name: string }[]>({
    url: "frappe.client.get_list",
    makeParams: () => ({
      doctype: "HD Ticket",
      filters: {
        merged_with: ticket,
        modified: [">", row.value?.generated_on],
      },
      fields: ["name"],
    }),
  });
  const row = computed(() => resource.data?.summary ?? null);
  const newEmails = computed(() => resource.data?.new_emails ?? 0);
  // bumped by this agent's own click, so the timeline scrolls to the card
  const shown = ref(0);
  // bumped when a new summary arrives; only a mounted card animates it
  const revealed = ref(0);

  async function load(reveal = false) {
    await resource.reload();
    if (reveal && row.value?.state === "Ready") revealed.value++;
  }

  // a lost run sends no event: load once when the server will call it stuck
  const scope = effectScope(true);
  let timer: number | undefined;
  let checked: string | undefined;
  scope.run(() => {
    watch(row, (value) => {
      clearTimeout(timer);
      // once per run, so a clock ahead of the server cannot loop
      if (value?.state !== "Generating" || !value.started) return;
      if (value.started === checked) return;
      const at = Date.parse(value.started) + (value.stuck_after ?? 0) * 1000;
      timer = window.setTimeout(() => {
        checked = value.started;
        load();
      }, Math.max(at + 10_000 - Date.now(), 0));
    });
    onScopeDispose(() => clearTimeout(timer));
  });

  async function generate() {
    shown.value++;
    try {
      resource.setData(await call(`${API}.summarize`, { ticket }));
    } catch (error) {
      toast.error(
        getErrorMessage(error, false, __("Could not start a summary"))
      );
    }
  }

  // reactive() unwraps the refs, so readers write summary.row, not row.value
  return reactive({
    resource,
    enabled: computed(() => Boolean(resource.data?.enabled)),
    auto: computed(() => Boolean(resource.data?.auto)),
    after: computed(() => resource.data?.after ?? 0),
    row,
    text: computed(() => row.value?.summary?.trim() ?? ""),
    newEmails,
    emails: computed(() => (row.value?.emails_read ?? 0) + newEmails.value),
    mergedFrom: computed<string[]>(() =>
      newEmails.value ? (merges.data ?? []).map((t) => t.name) : []
    ),
    shown,
    revealed,
    load,
    generate,
    stop: () => scope.stop(),
  });
}

function onEvent(data: { ticket_id?: string; state?: string }) {
  const store = stores[String(data?.ticket_id)];
  store?.load(data.state === "Ready");
}

/** The ⋯ menu and Ctrl+K row; the caller shows it only while the feature is on. */
export function summaryAction(summary: TicketSummary) {
  return {
    label: summary.text ? __("Regenerate summary") : __("Generate summary"),
    icon: "lucide-sparkles",
    onClick: () => summary.generate(),
  };
}

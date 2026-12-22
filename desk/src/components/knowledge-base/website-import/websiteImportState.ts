import { globalStore } from "@/stores/globalStore";
import {
  type ImportSettings,
  RUNNING,
  SOURCE,
  type Source,
  useSourceProgress,
} from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { setValues } from "@helpdesk/shared/utils";
import { useIntervalFn } from "@vueuse/core";
import { call } from "frappe-ui";
import { computed, onMounted, ref, watch } from "vue";
import { PHASE, useShownPhase } from "./importDisplay";

export type WebsiteImport = Partial<Source> & {
  name: string;
  phase?: "drafting";
  /** What was already done when this import read on from a limit. */
  before?: { pages: number; failed: number };
};

export type ImportedSite = Pick<
  WebsiteImport,
  "name" | "url" | "category_name"
>;

// the server also names the page it just read, which this page does not show
type Update = Partial<WebsiteImport> & { page?: unknown };

const API = "helpdesk.api.docs_import";

// kept outside the page, so a look at a draft does not lose the result
const current = ref<WebsiteImport | null>(null);

/** The import running on this site, or the one this page started and that just ended. `onEnd` runs as its end is shown, and when the settings change the articles of an import not shown here. */
export function useWebsiteImport(onEnd: () => void) {
  const phase = useShownPhase(current);
  const isRunning = computed(() =>
    RUNNING.includes(current.value?.status ?? "")
  );

  watch(phase, (now, before) => {
    if (before < PHASE.closed && now >= PHASE.closed) onEnd();
  });
  useSourceProgress(globalStore().$socket, applyProgress);
  // progress sent while the connection was down, or another page was open, is lost
  useIntervalFn(pollProgress, 3000);
  onMounted(async () => {
    if (current.value) await pollProgress();
    else current.value = await runningImport();
  });

  async function applyProgress({ page, ...values }: Update) {
    const isRunningNow = RUNNING.includes(values.status ?? "");
    // started from the settings, or by someone else
    if (!current.value && isRunningNow) {
      const running = await runningImport();
      current.value ??= running;
    }
    if (values.name !== current.value?.name) {
      if (!isRunningNow) onEnd();
      return;
    }
    // it may run again, started from the settings
    if (!isRunning.value) {
      if (!isRunningNow) return onEnd();
      current.value = nextRun(current.value, Boolean(values.pages_crawled));
    }
    Object.assign(current.value, values, { phase: values.phase });
  }

  async function pollProgress() {
    const polled = current.value;
    if (!polled || !isRunning.value) return;
    const source = await call(`${API}.get_source`, { source: polled.name });
    const isOutdated = source.pages_crawled < (polled.pages_crawled ?? 0);
    if (current.value !== polled || !isRunning.value || isOutdated) return;
    applyProgress({
      name: polled.name,
      phase: polled.phase,
      ...sourceProgress(source),
    });
  }

  async function raiseLimit(limit: number) {
    await setValues(SOURCE, current.value!.name, { page_limit: limit });
    await syncImport(true);
  }

  return {
    current,
    phase,
    isRunning,
    start: startImport,
    sync: syncImport,
    raiseLimit,
    stop: () => call(`${API}.cancel_crawl`, { source: current.value?.name }),
    dismiss: () => (current.value = null),
  };
}

export async function startImport(
  url: string,
  categoryName: string,
  settings?: ImportSettings
) {
  const name = await call(`${API}.create_source`, {
    ...settings,
    url,
    category_name: categoryName,
  });
  current.value = {
    name,
    url,
    category_name: categoryName,
    status: "Queued",
  };
}

export async function syncImport(
  resume: boolean,
  last: ImportedSite = current.value!
) {
  await call(`${API}.start_crawl`, { source: last.name, resume });
  current.value = nextRun(last, resume);
}

function nextRun(last: ImportedSite, resume: boolean): WebsiteImport {
  return {
    name: last.name,
    url: last.url,
    category_name: last.category_name,
    status: "Queued",
    ...(resume ? countsSoFar(last) : {}),
  };
}

/** The server counts on from the pages already read, so the new ones start at `before`. */
function countsSoFar(last: Partial<WebsiteImport>): Partial<WebsiteImport> {
  const { pages_crawled = 0, pages_failed = 0 } = last;
  return {
    pages_crawled,
    pages_failed,
    before: { pages: pages_crawled, failed: pages_failed },
  };
}

/** What a source itself tells of its import. It stores its drafts only once the crawl ended. */
function sourceProgress(source: Source): Partial<WebsiteImport> {
  const { status, stopped_reason, error, page_limit } = source;
  const { pages_crawled, pages_failed, drafts_created } = source;
  const progress = {
    status,
    stopped_reason,
    error,
    page_limit,
    pages_crawled,
    pages_failed,
  };
  return RUNNING.includes(status) ? progress : { ...progress, drafts_created };
}

async function runningImport(): Promise<WebsiteImport | null> {
  const [row] = await call("frappe.client.get_list", {
    doctype: SOURCE,
    filters: { status: ["in", RUNNING] },
    fields: [
      "name",
      "url",
      "status",
      "page_limit",
      "pages_crawled",
      "pages_failed",
      "category.category_name as category_name",
    ],
    order_by: "modified desc",
    limit_page_length: 1,
  });
  return row ?? null;
}

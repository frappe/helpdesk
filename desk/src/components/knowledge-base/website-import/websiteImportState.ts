import { globalStore } from "@/stores/globalStore";
import {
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

export type ReadPage = { title: string; url: string; error?: string };

/** A source as its progress events describe it, with the last pages read. */
export type WebsiteImport = Partial<Source> & {
  name: string;
  phase?: "drafting";
  drafts_created?: number;
  /** What was already done when this import read on from a limit. */
  before?: { pages: number; failed: number; drafts: number };
  pages: ReadPage[];
};

export type ImportedSite = Pick<
  WebsiteImport,
  "name" | "url" | "category_name"
>;

type Update = Partial<WebsiteImport> & { page?: ReadPage };

const API = "helpdesk.api.knowledge_source";
export const FEED_SIZE = 4;

// kept outside the page, so a look at a draft does not lose the result
const current = ref<WebsiteImport | null>(null);

/** The import running on this site, or the one this page started and that just ended. `onEnd` runs as its end is shown. */
export function useWebsiteImport(onEnd: () => void) {
  const phase = useShownPhase(current);
  const isRunning = computed(() =>
    RUNNING.includes(current.value?.status ?? "")
  );

  watch(phase, (now, before) => {
    if (before < PHASE.finished && now >= PHASE.finished) onEnd();
  });
  useSourceProgress(globalStore().$socket, receive);
  // progress sent while the connection was down, or another page was open, is lost
  useIntervalFn(refresh, 3000);
  onMounted(async () => {
    if (current.value) await refresh();
    else current.value = await runningImport();
  });

  async function receive({ page, ...values }: Update) {
    // started from the settings, or by someone else
    if (!current.value && RUNNING.includes(values.status ?? "")) {
      const running = await runningImport();
      current.value ??= running;
    }
    if (values.name !== current.value?.name) return;
    // it may run again, started from the settings
    if (!isRunning.value) {
      if (!RUNNING.includes(values.status ?? "")) return;
      current.value = nextRun(current.value, Boolean(values.pages_crawled));
    }
    Object.assign(current.value, values, { phase: values.phase });
    if (page)
      current.value.pages = [...current.value.pages, page].slice(-FEED_SIZE);
  }

  async function refresh() {
    const asked = current.value;
    if (!asked || !isRunning.value) return;
    const source = await call(`${API}.get_source`, { source: asked.name });
    const isOutdated = source.pages_crawled < (asked.pages_crawled ?? 0);
    if (current.value !== asked || !isRunning.value || isOutdated) return;
    receive({
      name: asked.name,
      phase: asked.phase,
      ...sourceProgress(source, asked.before),
    });
  }

  async function start(url: string, categoryName: string) {
    const name = await call(`${API}.create_source`, {
      url,
      category_name: categoryName,
    });
    current.value = {
      name,
      url,
      category_name: categoryName,
      status: "Queued",
      pages: [],
    };
  }

  /** Reads the site again, or with `resume` goes on where the import stopped. */
  async function sync(resume: boolean, last: ImportedSite = current.value!) {
    await call(`${API}.start_crawl`, { source: last.name, resume });
    current.value = nextRun(last, resume);
  }

  async function raiseLimit(limit: number) {
    await setValues(SOURCE, current.value!.name, { page_limit: limit });
    await sync(true);
  }

  return {
    current,
    phase,
    isRunning,
    start,
    sync,
    raiseLimit,
    stop: () => call(`${API}.cancel_crawl`, { source: current.value?.name }),
    dismiss: () => (current.value = null),
  };
}

/** The same site, about to be read again, or on from where it stopped with `resume`. */
function nextRun(last: ImportedSite, resume: boolean): WebsiteImport {
  return {
    name: last.name,
    url: last.url,
    category_name: last.category_name,
    status: "Queued",
    pages: [],
    ...(resume ? readingOn(last) : {}),
  };
}

/** The server counts on from the pages already read, so the new ones start at `before`. */
function readingOn(last: Partial<WebsiteImport>): Partial<WebsiteImport> {
  const { pages_crawled = 0, pages_failed = 0, drafts_created = 0 } = last;
  return {
    pages_crawled,
    pages_failed,
    before: {
      pages: pages_crawled,
      failed: pages_failed,
      drafts: (last.before?.drafts ?? 0) + drafts_created,
    },
  };
}

/** What a source itself tells of its import; a first import drafts every new page. */
function sourceProgress(
  source: Source,
  before: WebsiteImport["before"]
): Partial<WebsiteImport> {
  const { status, stopped_reason, error, page_limit } = source;
  const { pages_crawled, pages_failed } = source;
  const progress = {
    status,
    stopped_reason,
    error,
    page_limit,
    pages_crawled,
    pages_failed,
  };
  if (RUNNING.includes(status)) return progress;
  const drafts = source.counts?.New ?? 0;
  return { ...progress, drafts_created: drafts - (before?.drafts ?? 0) };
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
  return row ? { ...row, pages: [] } : null;
}

import { globalStore } from "@/stores/globalStore";
import {
  type ImportSettings,
  PAUSED_BY,
  RUNNING,
  ARTICLE_IMPORT,
  type ArticleImport,
  useImportProgress,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { useIntervalFn } from "@vueuse/core";
import { setValues } from "@helpdesk/shared/utils";
import { call } from "frappe-ui";
import { computed, onMounted, ref, watch } from "vue";
import { PHASE, useShownPhase } from "./importDisplay";

export type CurrentImport = Partial<ArticleImport> & {
  name: string;
  phase?: "drafting";
};

/** A part of a website by the first folder of its pages' address. */
export type Section = {
  name: string;
  /** The first folder of its pages' address. */
  folder: string;
  pages: number;
  /** The skip path that leaves the section out. */
  skip_path: string;
  picked: boolean;
};

/** What a website's index files name, before it is imported. */
export type SiteIndex = {
  sections: Omit<Section, "picked">[];
  /** Pages outside every section. */
  other_pages: number;
  /** The most pages one sync may read, from the settings. */
  max_pages: number;
  /** A site without Markdown is read from its HTML. */
  has_markdown: boolean;
};

/** The pages an import of the picked sections reads: theirs and those outside every section. */
export function pagesToRead(sections: Section[], index: SiteIndex): number {
  const picked = sections.filter((each) => each.picked);
  return picked.reduce((sum, each) => sum + each.pages, index.other_pages);
}

/** The Page limit that fits the picked sections. Nothing when they fit already. */
export function limitNeeded(
  sections: Section[],
  index: SiteIndex
): number | undefined {
  const pages = pagesToRead(sections, index);
  return pages > index.max_pages ? Math.ceil(pages / 10) * 10 : undefined;
}

/** Raises the Page limit of the Article import settings, which every import shares. */
export function raisePageLimit(pages: number) {
  const SETTINGS = "HD Settings";
  return setValues(SETTINGS, SETTINGS, { crawl_max_pages: pages });
}

export type ImportedSite = Pick<
  CurrentImport,
  "name" | "url" | "category_name"
>;

// the server also names the page it just read, which this page does not show
type Update = Partial<CurrentImport> & { page?: unknown };

const API = "helpdesk.api.article_import";

// kept outside the page, so a look at a draft does not lose the result
const current = ref<CurrentImport | null>(null);

/** The import running on this site, the one paused last, or the one this page started and that just ended. `onEnd` runs as its end is shown, and when the settings change the articles of an import not shown here. */
export function useArticleImport(onEnd: () => void) {
  const phase = useShownPhase(current);
  const isRunning = computed(() =>
    RUNNING.includes(current.value?.status ?? "")
  );

  watch(phase, (now, before) => {
    if (before < PHASE.closed && now >= PHASE.closed) onEnd();
  });
  useImportProgress(globalStore().$socket, applyProgress);
  // progress sent while the connection was down, or another page was open, is lost
  useIntervalFn(pollProgress, 3000);
  onMounted(async () => {
    if (current.value) await pollProgress();
    else current.value = (await runningImport()) ?? (await pausedImport());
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
      if (!isRunningNow) {
        // a page retried or skipped after the end changes the counts
        Object.assign(current.value, values);
        return onEnd();
      }
      current.value = nextRun(current.value, Boolean(values.pages_crawled));
    }
    Object.assign(current.value, values, { phase: values.phase });
  }

  async function pollProgress() {
    const polled = current.value;
    if (!polled || !isRunning.value) return;
    const articleImport = await call(`${API}.get_import`, {
      article_import: polled.name,
    });
    const isOutdated =
      articleImport.pages_crawled < (polled.pages_crawled ?? 0);
    if (current.value !== polled || !isRunning.value || isOutdated) return;
    applyProgress({
      name: polled.name,
      phase: polled.phase,
      ...importProgress(articleImport),
    });
  }

  return {
    current,
    phase,
    isRunning,
    start: startImport,
    sync: syncImport,
    stop: () =>
      call(`${API}.cancel_crawl`, { article_import: current.value?.name }),
    dismiss: () => (current.value = null),
  };
}

export async function startImport(
  url: string,
  categoryName: string,
  settings?: Partial<ImportSettings>
) {
  const name = await call(`${API}.create_import`, {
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
  await call(`${API}.start_crawl`, { article_import: last.name, resume });
  current.value = nextRun(last, resume);
}

function nextRun(last: ImportedSite, resume: boolean): CurrentImport {
  return {
    name: last.name,
    url: last.url,
    category_name: last.category_name,
    status: "Queued",
    ...(resume ? countsSoFar(last) : {}),
  };
}

/** The server counts on from the pages already read and found. */
function countsSoFar(last: Partial<CurrentImport>): Partial<CurrentImport> {
  const { pages_crawled = 0, pages_failed = 0, pages_found, page_limit } = last;
  return { pages_crawled, pages_failed, pages_found, page_limit };
}

/** What an import's own row tells of it. It stores its drafts only once the crawl ended. */
function importProgress(articleImport: ArticleImport): Partial<CurrentImport> {
  const { status, stopped_reason, error, page_limit } = articleImport;
  const { pages_crawled, pages_failed, drafts_created } = articleImport;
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

function runningImport() {
  return latestImport({ status: ["in", RUNNING] });
}

/** It stays on the page across visits, until it is resumed or cancelled. */
async function pausedImport(): Promise<CurrentImport | null> {
  const paused = await latestImport({
    status: "Stopped",
    stopped_reason: ["in", PAUSED_BY],
  });
  // the list lacks what the paused card shows, such as the Page limit
  return paused && call(`${API}.get_import`, { article_import: paused.name });
}

async function latestImport(filters: object): Promise<CurrentImport | null> {
  const [row] = await call("frappe.client.get_list", {
    doctype: ARTICLE_IMPORT,
    filters,
    fields: [
      "name",
      "url",
      "status",
      "pages_crawled",
      "pages_failed",
      "category.category_name as category_name",
    ],
    order_by: "modified desc",
    limit_page_length: 1,
  });
  return row ?? null;
}

import {
  API,
  ARTICLE_IMPORT,
  type ArticleImport,
  getImport,
  type ImportSettings,
  isRunning,
  PAUSE_REASONS,
  pauseSync,
  POLL_INTERVAL_MS,
  RUNNING_STATUSES,
  startSync,
  useImportProgress,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { useIntervalFn, whenever } from "@vueuse/core";
import { call } from "frappe-ui";
import { computed, onMounted, reactive, ref } from "vue";
import { PHASE, useShownPhase } from "./importCardProgress";

export type CurrentImport = Partial<ArticleImport> & {
  name: string;
  phase?: "drafting";
};

/** What a new run of an import keeps of it. */
export type ImportReference = Pick<
  CurrentImport,
  "name" | "url" | "category_name"
>;

type ProgressUpdate = Partial<CurrentImport>;

// kept outside the page, so a look at a draft does not lose the result
const current = ref<CurrentImport | null>(null);

/** The import running on this site, the one paused last, or the one this page started and that just ended. `onEnd` runs as its end is shown, and when the settings change the articles of an import not shown here. */
export function useCurrentImport(onEnd: () => void) {
  const shownPhase = useShownPhase(current);
  const isCurrentRunning = computed(() => isRunning(current.value));

  whenever(() => shownPhase.value === PHASE.ended, onEnd);
  useImportProgress(applyProgress);
  // progress sent while the connection was down, or another page was open, is lost
  useIntervalFn(pollProgress, POLL_INTERVAL_MS);
  onMounted(async () => {
    if (current.value) await pollProgress();
    else current.value = await fetchImportToShow();
  });

  async function applyProgress(update: ProgressUpdate) {
    if (!current.value && isRunning(update))
      await adoptImportStartedElsewhere();
    if (update.name !== current.value?.name) reportEndOfOtherImport(update);
    else if (isCurrentRunning.value || isRunning(update)) applyToRun(update);
    else applyAfterEnd(update);
  }

  /** Started from the settings, or by someone else. */
  async function adoptImportStartedElsewhere() {
    const running = await fetchRunningImport();
    current.value ??= running;
  }

  function reportEndOfOtherImport(update: ProgressUpdate) {
    if (!isRunning(update)) onEnd();
  }

  function applyToRun(update: ProgressUpdate) {
    // run again, started from the settings
    if (!isCurrentRunning.value)
      current.value = queuedRun(current.value!, Boolean(update.pages_crawled));
    Object.assign(current.value!, update);
    current.value!.phase = update.phase;
  }

  /** A page retried or skipped after the end changes the counts. */
  function applyAfterEnd(update: ProgressUpdate) {
    Object.assign(current.value!, update);
    onEnd();
  }

  async function pollProgress() {
    const polled = current.value;
    if (!polled || !isCurrentRunning.value) return;
    const articleImport = await getImport(polled.name);
    const isOutdated =
      articleImport.pages_crawled < (polled.pages_crawled ?? 0);
    if (current.value !== polled || !isCurrentRunning.value || isOutdated)
      return;
    applyProgress({
      name: polled.name,
      phase: polled.phase,
      ...progressFields(articleImport),
    });
  }

  return reactive({
    current,
    shownPhase,
    isRunning: isCurrentRunning,
    start: startImport,
    sync: syncImport,
    resume: resumeImport,
    pause: () => pauseSync(current.value!.name),
    dismiss: () => (current.value = null),
  });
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

function syncImport(articleImport: ImportReference = current.value!) {
  return startRun(articleImport, false);
}

function resumeImport() {
  return startRun(current.value!, true);
}

async function startRun(previous: ImportReference, isResuming: boolean) {
  await startSync(previous.name, isResuming);
  current.value = queuedRun(previous, isResuming);
}

function queuedRun(
  previous: ImportReference,
  isResuming: boolean
): CurrentImport {
  const { name, url, category_name } = previous;
  const run: CurrentImport = { name, url, category_name, status: "Queued" };
  return isResuming ? { ...run, ...countsBeforeResume(previous) } : run;
}

/** The server counts on from the pages already read and found. */
function countsBeforeResume(
  previous: Partial<CurrentImport>
): Partial<CurrentImport> {
  const { pages_crawled = 0, pages_failed = 0 } = previous;
  const { pages_found, page_limit } = previous;
  return { pages_crawled, pages_failed, pages_found, page_limit };
}

/** What an import's own row says of its progress. While it runs the row has no drafts yet, so the count a drafting update brought is kept. */
function progressFields(articleImport: ArticleImport): Partial<CurrentImport> {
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
  return isRunning(articleImport) ? progress : { ...progress, drafts_created };
}

async function fetchImportToShow(): Promise<CurrentImport | null> {
  return (await fetchRunningImport()) ?? (await fetchPausedImport());
}

function fetchRunningImport() {
  return fetchLatestImport({ status: ["in", RUNNING_STATUSES] });
}

/** It stays on the page across visits, until it is resumed or cancelled. */
async function fetchPausedImport(): Promise<CurrentImport | null> {
  const paused = await fetchLatestImport({
    status: "Stopped",
    stopped_reason: ["in", PAUSE_REASONS],
  });
  if (!paused) return null;
  // the list lacks what the paused card shows, such as the Page limit
  return getImport(paused.name);
}

async function fetchLatestImport(
  filters: object
): Promise<CurrentImport | null> {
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

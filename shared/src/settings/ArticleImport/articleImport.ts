import { getSocketInstance } from "@framework/ui/socket";
import { call, createListResource } from "frappe-ui";
import {
  inject,
  type InjectionKey,
  onBeforeUnmount,
  provide,
  type Ref,
} from "vue";
import { __ } from "../../translation";
import { countLabel, runAction } from "../../utils";

export const ARTICLE_IMPORT = "HD Article Import";
export const API = "helpdesk.api.article_import";
export const RUNNING_STATUSES = ["Queued", "Syncing"];
export const PAUSE_REASONS = ["cancelled", "time_limit", "rate_limited"];
export const POLL_INTERVAL_MS = 3000;

export type ArticleImport = {
  name: string;
  url: string;
  category: string;
  category_name?: string;
  favicon?: string;
  status: string;
  stopped_reason?: string;
  /** Why the last sync failed, or the site turned it away. */
  error?: string;
  /** The Page limit of the settings. Only in progress updates and from `get_import`. */
  page_limit?: number;
  include_paths?: string;
  exclude_paths?: string;
  /** Each first folder of the website gets a subcategory. */
  group_by_section?: boolean | 0 | 1;
  auto_sync: "Off" | "Daily" | "Weekly";
  pages_crawled: number;
  /** Only in progress updates. */
  pages_found?: number;
  pages_failed: number;
  /** Made by the last sync, the parts it resumed included. Set once it ends. */
  drafts_created: number;
  last_synced_on?: string;
};

export type ImportSettings = Pick<
  ArticleImport,
  "auto_sync" | "include_paths" | "exclude_paths" | "group_by_section"
>;

export type ImportPage = {
  name: string;
  url: string;
  title: string;
  status: string;
  error?: string;
  article?: string;
};

export const PAGES_PER_LOAD = 50;

/** A part of an import's pages: the unread first, then by address. */
export function createPageList(filters: object) {
  return createListResource({
    doctype: "HD Article Import Page",
    fields: ["name", "url", "title", "status", "error", "article"],
    filters,
    orderBy: "status asc, url asc",
    pageLength: PAGES_PER_LOAD,
    auto: true,
  });
}

export function isRunning(articleImport?: Partial<ArticleImport> | null) {
  return RUNNING_STATUSES.includes(articleImport?.status ?? "");
}

/** Stopped with pages left to read. Its drafts are made once the rest is read. */
export function isPaused(articleImport: Partial<ArticleImport>): boolean {
  return (
    articleImport.status === "Stopped" &&
    PAUSE_REASONS.includes(articleImport.stopped_reason ?? "")
  );
}

export function getImport(name: string): Promise<ArticleImport> {
  return call(`${API}.get_import`, { article_import: name });
}

export function startSync(name: string, resume = false) {
  return call(`${API}.start_sync`, { article_import: name, resume });
}

export function pauseSync(name: string) {
  return call(`${API}.pause_sync`, { article_import: name });
}

/** Starts a sync and says how it went. Stays busy until `reload` shows the new status. */
export function startSyncThenReload(
  name: string,
  busy: Ref<boolean>,
  reload: () => Promise<unknown>
) {
  return runAction(() => startSync(name).finally(reload), {
    busy,
    success: __("Sync started"),
    fallback: __("Couldn't sync this source"),
  });
}

/** Reads a failed page again. Resolves to the reason code if it still can't be read. */
export function retryPage(page: ImportPage): Promise<string | null> {
  return call(`${API}.retry_page`, { page: page.name });
}

export function progressText(articleImport: ArticleImport): string {
  if (articleImport.status === "Queued") return __("Queued");
  const toRead = pagesToRead(articleImport);
  // unknown until the first page of this sync arrives
  return Number.isFinite(toRead)
    ? __("Reading {0} of {1}", [articleImport.pages_crawled, toRead])
    : __("Reading pages");
}

export function pagesToRead(articleImport: Partial<ArticleImport>): number {
  return Math.min(
    articleImport.pages_found ?? Infinity,
    articleImport.page_limit ?? Infinity
  );
}

export function newDraftsText(articleImport: Partial<ArticleImport>): string {
  if (isPaused(articleImport))
    return __("Drafts are made when the import finishes");
  const drafts = articleImport.drafts_created ?? 0;
  if (!drafts) return __("No new drafts");
  return countLabel(drafts, __("1 new draft"), __("{0} new drafts"));
}

export function displayUrl(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

/** The site's name for a new category: "Mintlify" for docs.mintlify.com. */
export function siteName(url: string): string {
  const labels = displayUrl(url).split("/")[0].split(".");
  const name = labels.at(-2) ?? labels[0];
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export function fullUrl(url: string): string {
  const address = url.trim();
  return /^[a-z][a-z\d+.-]*:\/\//i.test(address)
    ? address
    : `https://${address}`;
}

export function urlError(url: string): string | undefined {
  return /^https?:\/\/\S+\.\S+/i.test(fullUrl(url))
    ? undefined
    : __("Enter an address like docs.example.com");
}

export function urlPath(url: string): string {
  try {
    return decodeURI(new URL(url).pathname);
  } catch {
    return url;
  }
}

export function pageErrorText(code?: string): string {
  const errors: Record<string, string> = {
    not_found: __("Not found (404)"),
    blocked: __("The site refused the request"),
    server_error: __("The site had an error"),
    timed_out: __("Timed out"),
    too_large: __("Page too large"),
    too_many_redirects: __("Too many redirects"),
    not_html: __("Not a web page"),
    empty: __("No text on the page"),
    off_scope: __("Redirected off the site"),
    not_drafted: __("Couldn't turn it into an article"),
  };
  return errors[code || ""] || __("Couldn't sync the page");
}

/** Why reading the page again can't help, for the failures a retry never fixes. */
export function noRetryReason(code?: string): string | undefined {
  const reasons: Record<string, string> = {
    not_found: __("The page no longer exists on the site."),
    too_large: __(
      "The page is too large. Markdown pages can be up to 50 KB, others up to the Max page size in the settings."
    ),
    too_many_redirects: __("The page keeps sending us somewhere else."),
    not_html: __("This is a file, not a web page."),
    empty: __("The page has no text to import."),
    off_scope: __("The link leads to another site."),
  };
  return reasons[code || ""];
}

export function canRetry(page: ImportPage): boolean {
  return !noRetryReason(page.error);
}

export type StartImport = (
  url: string,
  categoryName: string,
  settings?: Partial<ImportSettings>
) => Promise<void>;

/** What the app showing Article import supplies: the desk and the portal differ here. */
export type ArticleImportHost = {
  openArticle: (name: string) => void;
  onDirty?: (isDirty: boolean) => void;
  /** Only an app that can start an import offers New. */
  startImport?: StartImport;
};

const HOST: InjectionKey<ArticleImportHost> = Symbol("articleImportHost");

export function provideArticleImportHost(host: ArticleImportHost) {
  provide(HOST, host);
}

export function useArticleImportHost(): ArticleImportHost {
  const host = inject(HOST);
  if (!host) throw new Error("Article import needs provideArticleImportHost()");
  return host;
}

/** Runs `onProgress` for each progress update the server sends while the component is shown. */
export function useImportProgress(
  onProgress: (update: Partial<ArticleImport>) => void
) {
  const socket = getSocketInstance();
  if (!socket) return;
  const subscribe = () => socket.emit("doctype_subscribe", ARTICLE_IMPORT);
  const report = (update: unknown) =>
    onProgress(update as Partial<ArticleImport>);
  subscribe();
  // the server forgets the subscription when the connection drops
  socket.on("connect", subscribe);
  socket.on("helpdesk:article-import", report);
  onBeforeUnmount(() => {
    socket.off("connect", subscribe);
    socket.off("helpdesk:article-import", report);
  });
}

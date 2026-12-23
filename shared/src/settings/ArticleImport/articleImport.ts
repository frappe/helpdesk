import { call } from "frappe-ui";
import { inject, type InjectionKey, onBeforeUnmount, provide } from "vue";
import { dayjsLocal } from "../../timezone";
import { __ } from "../../translation";
import { countLabel } from "../../utils";

export const ARTICLE_IMPORT = "HD Article Import";
export const RUNNING = ["Queued", "Syncing"];

export type ArticleImport = {
  name: string;
  url: string;
  category: string;
  category_name?: string;
  favicon?: string;
  status: string;
  stopped_reason?: string;
  /** Why the last crawl failed, or the site turned it away. */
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
  /** By the last import, with the parts it read on from, once it ended. */
  drafts_created: number;
  last_synced_on?: string;
};

export type ImportSettings = Pick<
  ArticleImport,
  "auto_sync" | "include_paths" | "exclude_paths" | "group_by_section"
>;

export type Page = {
  name: string;
  url: string;
  title: string;
  status: string;
  error?: string;
  article?: string;
  needs_review: boolean;
};

/** The status the list shows: a synced page whose article is behind the website is "Out of sync". */
export function shownStatus(page: Page) {
  if (["Failed", "Removed"].includes(page.status)) return page.status;
  return page.needs_review ? "Out of sync" : "Synced";
}

/** Reads a failed page again. Resolves to the reason code if it still can't be read. */
export function retryPage(page: Page): Promise<string | null> {
  return call("helpdesk.api.article_import.retry_page", { page: page.name });
}

export function progressText(articleImport: ArticleImport): string {
  if (articleImport.status === "Queued") return __("Queued");
  const toRead = pagesToRead(articleImport);
  // unknown until the first page of this sync arrives
  return Number.isFinite(toRead)
    ? __("Reading {0} of {1}", [articleImport.pages_crawled, toRead])
    : __("Reading pages");
}

export function pagesToRead(articleImport: ArticleImport): number {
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

export const PAUSED_BY = ["cancelled", "time_limit", "rate_limited"];

/** Stopped with pages left to read. Its drafts are made once the rest is read. */
export function isPaused(articleImport: Partial<ArticleImport>): boolean {
  return (
    articleImport.status === "Stopped" &&
    PAUSED_BY.includes(articleImport.stopped_reason ?? "")
  );
}

/** Eases a grid's height open and shut, from grid rows 0fr to 1fr. */
export const FOLD = {
  enterActiveClass:
    "transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none",
  leaveActiveClass:
    "transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none",
  enterFromClass: "!grid-rows-[0fr] opacity-0",
  leaveToClass: "!grid-rows-[0fr] opacity-0",
};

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

export function errorText(code?: string): string {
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

/** What the app showing Website import supplies: the desk and the portal differ here. */
export type ArticleImportHost = {
  socket: {
    connected: boolean;
    emit: (event: string, ...args: unknown[]) => void;
    on: (event: string, handler: (data: any) => void) => void;
    off: (event: string, handler: (data: any) => void) => void;
  };
  openArticle: (name: string) => void;
  onDirty?: (isDirty: boolean) => void;
  /** Only an app that can start an import offers New. */
  startImport?: (
    url: string,
    categoryName: string,
    settings: ImportSettings
  ) => Promise<void>;
};

const HOST: InjectionKey<ArticleImportHost> = Symbol("articleImportHost");

export function provideArticleImportHost(host: ArticleImportHost) {
  provide(HOST, host);
}

export function useArticleImportHost(): ArticleImportHost {
  const host = inject(HOST);
  if (!host) throw new Error("Website import needs provideArticleImportHost()");
  return host;
}

export function useImportProgress(
  socket: ArticleImportHost["socket"],
  onProgress: (update: Partial<ArticleImport>) => void
) {
  const subscribe = () => socket.emit("doctype_subscribe", ARTICLE_IMPORT);
  subscribe();
  // the server forgets the subscription when the connection drops
  socket.on("connect", subscribe);
  socket.on("helpdesk:article-import", onProgress);
  onBeforeUnmount(() => {
    socket.off("connect", subscribe);
    socket.off("helpdesk:article-import", onProgress);
  });
}

/** For a `beforeinput` listener on a field that takes a whole number. */
export function keepDigitsOnly(event: InputEvent) {
  if (/\D/.test(event.data ?? "")) event.preventDefault();
}

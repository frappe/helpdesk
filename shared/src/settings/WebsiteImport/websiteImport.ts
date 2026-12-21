import { inject, type InjectionKey, onBeforeUnmount, provide } from "vue";
import { dayjsLocal } from "../../timezone";
import { __ } from "../../translation";

export const SOURCE = "HD Knowledge Source";
export const RUNNING = ["Queued", "Crawling"];

export type Source = {
  name: string;
  url: string;
  category: string;
  category_name?: string;
  favicon?: string;
  status: string;
  stopped_reason?: string;
  /** Why the last crawl failed, or the site turned it away. */
  error?: string;
  sitemap: string;
  page_limit: number;
  exclude_paths?: string;
  auto_sync: "Off" | "Daily" | "Weekly";
  pages_crawled: number;
  /** Only in progress updates. */
  pages_found?: number;
  pages_failed: number;
  /** By the last crawl, once it ended. */
  drafts_created: number;
  last_synced_on?: string;
};

export type Page = {
  name: string;
  url: string;
  title: string;
  change_status: string;
  error?: string;
  article?: string;
  needs_review: boolean;
};

/** How far a running crawl is. */
export function progressText(source: Source): string {
  if (source.status === "Queued") return __("Queued");
  return __("Reading {0} of {1}", [source.pages_crawled, pagesToRead(source)]);
}

/** The pages it will read: all it found, up to its limit. */
export function pagesToRead(source: Source): number {
  return Math.min(source.pages_found ?? Infinity, source.page_limit);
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

export function host(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

/** The address without its path: docs.frappe.io for docs.frappe.io/drive. */
export function domain(url: string): string {
  return host(url).split("/")[0];
}

/** The site's name for a new category: "Mintlify" for docs.mintlify.com. */
export function siteName(url: string): string {
  const labels = domain(url).split(".");
  const name = labels.at(-2) ?? labels[0];
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/** The address as typed, with the https:// people leave out. */
export function fullUrl(url: string): string {
  const address = url.trim();
  return /^https?:/.test(address) ? address : `https://${address}`;
}

export function urlError(url: string): string | undefined {
  return /^https?:\/\/\S+\.\S+/.test(fullUrl(url))
    ? undefined
    : __("Enter an address like docs.example.com");
}

export function path(url: string): string {
  return new URL(url).pathname;
}

// Reason codes from the crawler, as people read them.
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
  };
  return errors[code || ""] || __("Couldn't read the page");
}

/** What the app showing Website import supplies: the desk and the portal differ here. */
export type WebsiteImportHost = {
  socket: {
    connected: boolean;
    emit: (event: string, ...args: unknown[]) => void;
    on: (event: string, handler: (data: any) => void) => void;
    off: (event: string, handler: (data: any) => void) => void;
  };
  openArticle: (name: string) => void;
  /** Told when the settings form gains or loses unsaved changes. */
  onDirty?: (isDirty: boolean) => void;
  /** Starts a new import, where the app can. */
  onNew?: () => void;
};

const HOST: InjectionKey<WebsiteImportHost> = Symbol("websiteImportHost");

export function provideWebsiteImportHost(host: WebsiteImportHost) {
  provide(HOST, host);
}

export function useWebsiteImportHost(): WebsiteImportHost {
  const host = inject(HOST);
  if (!host) throw new Error("Website import needs provideWebsiteImportHost()");
  return host;
}

/** A date with its time, for tooltips on relative dates. */
export function fullDate(date: string) {
  return dayjsLocal(date).format("D MMM YYYY, HH:mm");
}

/** Calls `onProgress` with each crawl update of any source, until the component unmounts. */
export function useSourceProgress(
  socket: WebsiteImportHost["socket"],
  onProgress: (update: Partial<Source>) => void
) {
  const subscribe = () => socket.emit("doctype_subscribe", SOURCE);
  subscribe();
  // the server forgets the subscription when the connection drops
  socket.on("connect", subscribe);
  socket.on("helpdesk:knowledge-source", onProgress);
  onBeforeUnmount(() => {
    socket.off("connect", subscribe);
    socket.off("helpdesk:knowledge-source", onProgress);
  });
}

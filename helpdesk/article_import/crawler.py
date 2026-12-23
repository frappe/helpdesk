import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import cached_property
from urllib.parse import urldefrag, urlsplit

import frappe
from frappe import _

from helpdesk.article_import.fetch import TIME_LIMIT, Fetcher, FetchError
from helpdesk.article_import.frontier import CrawlFrontier
from helpdesk.article_import.index_files import LlmsTxt, Sitemap, is_sitemap_url
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.page import CrawledPage, PageParser
from helpdesk.article_import.scope import Robots, Scope, SkipRules, normalize_url


class WebCrawler:
    def __init__(
        self,
        url: str,
        *,
        limit: int | None = None,
        include_paths: tuple[str, ...] = (),
        exclude_paths: tuple[str, ...] = (),
        should_stop: Callable[[], bool] | None = None,
        known: dict[str, list[str]] | None = None,
        revisit: list[str] | None = None,
        index: list[str] | None = None,
    ):
        """`known`: pages a resumed crawl already has, by normalized URL, with their links. They are not read again and cost no page.
        `index`: the pages the site's index files named when the crawl began, so a resumed crawl does not ask for them again.
        `revisit`: pages of earlier crawls, read last if nothing leads to them any more, to find the removed ones.
        """
        self.limits = CrawlLimits.from_settings(limit)
        self.known = known or {}
        self.index = index
        self.revisit = revisit or []
        self.revisit_keys = {normalize_url(url) for url in self.revisit}
        self.url = validate_url(url)
        self.skip_rules = SkipRules(exclude_paths, include_paths)
        self.should_stop = should_stop
        self.scope = crawl_scope(self.url)
        # pages of earlier crawls whose address leads to a page this one had already read
        self.redirected: list[CrawledPage] = []
        self.stopped_reason: str | None = None
        self.last_request_at = 0.0
        # Redirects to a page already read cost no page, so they get a request budget of their own.
        self.pages_read = 0
        self.requests_sent = 0
        self.pages_found = 0

    def has_markdown(self) -> bool:
        self.limits = self.limits.for_web_request()
        if not self.robots.allows(self.url):
            frappe.throw(
                _("{0} doesn't allow automated readers or didn't answer.").format(
                    self.url
                )
            )
        if self.llms_txt_pages:
            return True
        page = self.get_page(self.url)
        if not page.ok:
            frappe.throw(
                _("We couldn't read {0}. Check the address and try again.").format(
                    self.url
                )
            )
        return self.has_markdown_version(page)

    def read_now(self, url: str) -> CrawledPage:
        self.limits = self.limits.for_web_request()
        return self.read_page(url)

    def list_pages_now(self) -> list[str]:
        """The pages the site's index files name, read within a web request."""
        self.limits = self.limits.for_web_request()
        return self.index_urls()

    def index_urls(self) -> list[str]:
        sitemap = Sitemap(self.fetcher, self.url, self.scope, self.robots)
        return self.filter_urls(self.llms_txt_pages + sitemap.find())

    @cached_property
    def llms_txt_pages(self) -> list[str]:
        return LlmsTxt(self.fetcher, self.url, self.scope).find()

    def crawl(self) -> Iterator[CrawledPage]:
        """Yields each page as it is read. A failed page is yielded with `error` set; it never raises."""
        if self.robots.too_large:
            self.stopped_reason = "robots_too_large"
            return
        if not self.robots.allows(self.url):
            self.stopped_reason = "robots_blocked"
            return
        yield from self.read_pages(self.frontier())

    @cached_property
    def fetcher(self) -> Fetcher:
        return Fetcher(
            self.limits, deadline=time.monotonic() + self.limits.max_crawl_time
        )

    @cached_property
    def robots(self) -> Robots:
        return Robots(self.fetcher, self.url)

    def frontier(self) -> CrawlFrontier:
        frontier = CrawlFrontier()
        frontier.add([self.url], 0)
        if self.limits.max_depth:
            frontier.add(self.listed_pages(), 1)
        return frontier

    def listed_pages(self) -> list[str]:
        if self.index is None:
            self.index = self.index_urls()
        # again, as the skip paths may have changed since the list was made
        return self.filter_urls(self.index)

    def read_pages(self, frontier: CrawlFrontier) -> Iterator[CrawledPage]:
        while not self.stopped_reason and not self.is_cancelled():
            batch = self.next_batch(frontier)
            if not batch:
                break
            self.requests_sent += len(batch)
            yield from self.read_batch_pages(frontier, batch)
        if self.has_pages_past_limit(frontier):
            self.stopped_reason = "page_limit"

    def is_cancelled(self) -> bool:
        if not (self.should_stop and self.should_stop()):
            return False
        self.stopped_reason = "cancelled"
        return True

    def next_batch(self, frontier: CrawlFrontier) -> list[tuple[str, int]]:
        size = self.next_batch_size()
        batch = self.pop_batch(frontier, size)
        if size > 0 and not batch:
            frontier.add(self.filter_urls(self.revisit), self.limits.max_depth)
            batch = self.pop_batch(frontier, size)
        return batch

    def next_batch_size(self) -> int:
        batch_size = 1 if self.robots.crawl_delay() else self.limits.concurrent_requests
        return min(
            batch_size,
            self.limits.max_pages - self.pages_read,
            # known pages too, as an address that redirects to one is asked for again
            2 * self.limits.max_pages + len(self.known) - self.requests_sent,
        )

    def pop_batch(self, frontier: CrawlFrontier, size: int) -> list[tuple[str, int]]:
        batch = []
        while len(batch) < size and (item := frontier.pop()):
            if not self.skip_known_page(frontier, *item):
                batch.append(item)
        return batch

    def skip_known_page(self, frontier: CrawlFrontier, url: str, depth: int) -> bool:
        links = self.known.get(normalize_url(url))
        if links is not None and frontier.visit(url, url):
            self.follow(frontier, links, depth)
        return links is not None

    def read_batch_pages(
        self, frontier: CrawlFrontier, batch: list[tuple[str, int]]
    ) -> Iterator[CrawledPage]:
        pages = self.read_batch([url for url, _depth in batch])
        for (url, depth), page in zip(batch, pages, strict=True):
            self.skip_known_page(frontier, page.final_url, depth)
            if page.error == TIME_LIMIT:
                self.stopped_reason = self.stopped_reason or TIME_LIMIT
            elif frontier.visit(url, page.final_url or url):
                self.pages_read += 1
                self.follow_page(frontier, page, depth)
                self.pages_found = frontier.pages_found
                yield page
            elif normalize_url(url) in self.revisit_keys:
                self.redirected.append(page)

    def read_batch(self, urls: list[str]) -> list[CrawledPage]:
        self.wait()
        with ThreadPoolExecutor(len(urls)) as pool:
            return list(pool.map(self.read_page, urls))

    def wait(self):
        if self.last_request_at:
            pause = self.limits.wait_seconds(self.robots.crawl_delay())
            time.sleep(max(self.last_request_at + pause - time.monotonic(), 0))
        self.last_request_at = time.monotonic()

    def read_page(self, url: str) -> CrawledPage:
        if not self.robots.allows(url):
            return CrawledPage(url, url, error="blocked")
        page = self.fetch(url)
        if page.error == TIME_LIMIT:
            return page
        if not self.scope.contains(page.final_url):
            return CrawledPage(url, page.final_url, page.status, "off_scope")
        if self.is_redirected_to_a_skipped_page(url, page.final_url):
            return CrawledPage(url, page.final_url, page.status, "blocked")
        return page

    def is_redirected_to_a_skipped_page(self, url: str, final_url: str) -> bool:
        """A redirect must not get around robots.txt or the include and skip paths. The start page is read wherever it leads."""
        has_moved = normalize_url(final_url) != normalize_url(url)
        return url != self.url and has_moved and not self.allows(final_url)

    def fetch(self, url: str) -> CrawledPage:
        page = self.get_page(url)
        if not self.has_markdown_version(page):
            return page
        markdown = self.get_page(page.markdown_url)
        if not markdown.ok:
            return page
        return replace(
            page,
            error=None,
            title=markdown.title or page.title,
            html=markdown.html,
            text=markdown.text,
        )

    def get_page(self, url: str) -> CrawledPage:
        try:
            download = self.fetcher.get(
                url, self.limits.max_page_size, self.limits.page_timeout
            )
        except FetchError as e:
            return CrawledPage(url, e.final_url or url, e.status, e.code)
        return PageParser(download, self.limits).parse()

    def has_markdown_version(self, page: CrawledPage) -> bool:
        markdown_url = page.markdown_url
        return bool(
            markdown_url
            and urlsplit(markdown_url).netloc == urlsplit(page.final_url).netloc
            and self.robots.allows(markdown_url)
        )

    def follow_page(self, frontier: CrawlFrontier, page: CrawledPage, depth: int):
        # A 429 that outlived the retries: the rest would 429 too.
        if page.status == 429:
            self.stopped_reason = self.stopped_reason or "rate_limited"
        if page.ok:
            self.follow(frontier, list(page.links), depth)

    def has_pages_past_limit(self, frontier: CrawlFrontier) -> bool:
        return bool(
            not self.stopped_reason
            and self.pages_read >= self.limits.max_pages
            and self.pop_batch(frontier, 1)
        )

    def follow(self, frontier: CrawlFrontier, links: list[str], depth: int):
        # a site that lists its pages has named them all, so the total is known before the first is read
        if not self.index and depth < self.limits.max_depth:
            frontier.add(self.filter_urls(links), depth + 1)

    def filter_urls(self, urls: list[str]) -> list[str]:
        allowed = {}
        for url in urls:
            url = urldefrag(url).url
            if (key := normalize_url(url)) not in allowed and self.allows(url):
                allowed[key] = url
        return list(allowed.values())

    def allows(self, url: str) -> bool:
        return (
            self.scope.contains(url)
            and not self.skip_rules.skips(url)
            and self.robots.allows(url)
        )


def crawl_scope(url: str) -> Scope:
    """A sitemap given as the start address stands for the folder it is in."""
    return Scope(url.rsplit("/", 1)[0] if is_sitemap_url(url) else url)


def validate_url(url: str) -> str:
    url = (url or "").strip()
    if not frappe.utils.validate_url(url, valid_schemes=("http", "https")):
        frappe.throw(
            _("Use the full address, starting with https://"),
            title=_("Invalid URL"),
        )
    if urlsplit(url).username:
        # it would be stored and shown to every agent
        frappe.throw(
            _("Remove the user name and password from the address."),
            title=_("Invalid URL"),
        )
    validate_reachable_url(url)
    return url


def validate_reachable_url(url: str):
    from frappe.utils.safe_exec import BlockedRequest, validate_request_url

    try:
        validate_request_url(url)
    except BlockedRequest, UnicodeError:
        frappe.throw(
            _(
                "{0} can't be imported. It must be a public web address that this server can reach."
            ).format(url),
            BlockedRequest,
            title=_("URL not allowed"),
        )

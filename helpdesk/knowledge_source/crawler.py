import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import cached_property
from urllib.parse import urldefrag, urlsplit

import frappe
from frappe import _

from helpdesk.knowledge_source.fetch import TIME_LIMIT, Fetcher, FetchError
from helpdesk.knowledge_source.frontier import CrawlFrontier
from helpdesk.knowledge_source.limits import CrawlLimits
from helpdesk.knowledge_source.page import CrawledPage, PageParser
from helpdesk.knowledge_source.scope import (
    Robots,
    Scope,
    SkipRules,
    contains_in_order,
    normalize_url,
    pattern_parts,
)
from helpdesk.knowledge_source.sources import LlmsTxt, Sitemap, is_sitemap_url


class WebCrawler:
    """Reads one site within the HD Settings caps. `sitemap`: "Also", "Only" or "Ignore" (links only), as on HD Knowledge Source."""

    def __init__(
        self,
        url: str,
        *,
        sitemap: str = "Also",
        limit: int | None = None,
        include_paths: tuple[str, ...] = (),
        exclude_paths: tuple[str, ...] = (),
        should_stop: Callable[[], bool] | None = None,
        known: dict[str, list[str]] | None = None,
        revisit: list[str] | None = None,
    ):
        """`known`: pages a resumed crawl already has, by normalized URL, with their links. They are not read again and cost no page.
        `revisit`: pages of earlier crawls, read last if nothing leads to them any more, to find the removed ones.
        """
        self.limits = CrawlLimits.from_settings(limit)
        self.known = known or {}
        self.revisit = revisit or []
        self.url = validate_url(url)
        self.index_files = sitemap != "Ignore"
        self.follow_links = sitemap != "Only"
        self.include_patterns = [pattern_parts(pattern) for pattern in include_paths]
        self.skip_rules = SkipRules(exclude_paths)
        self.should_stop = should_stop
        self.scope = Scope(
            self.url.rsplit("/", 1)[0] if is_sitemap_url(self.url) else self.url
        )
        # pages of earlier crawls whose address leads to a page this one had already read
        self.redirected: list[CrawledPage] = []
        self.stopped_reason: str | None = None
        self.last_request_at = 0.0
        # Redirects to a page already read cost no page, so they get a request budget of their own.
        self.pages_read = self.requests_sent = 0
        # also counts those past the page limit
        self.pages_found = 0

    def has_markdown(self) -> bool:
        """The site lists its pages in llms.txt, or its start page has a Markdown version. Without one, pages are read from their HTML."""
        self.limits = self.limits.for_web_request()
        if LlmsTxt(self.fetcher, self.url, self.scope).find():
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
        """One page, while someone waits."""
        self.limits = self.limits.for_web_request()
        return self.read_page(url)

    def index_urls(self) -> list[str]:
        """llms.txt pages first, as the site picked them, then the sitemap's."""
        if not self.index_files:
            return []
        llms_txt = LlmsTxt(self.fetcher, self.url, self.scope)
        sitemap = Sitemap(self.fetcher, self.url, self.scope, self.robots)
        return self.filter_urls(llms_txt.find() + sitemap.find())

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
        """The start page, plus its links and the index files' pages when enabled."""
        frontier = CrawlFrontier()
        if self.follow_links or not self.index_files:
            frontier.add([self.url], 0)
        if not self.follow_links or self.limits.max_depth:
            frontier.add(self.index_urls(), 1)
        return frontier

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
        """Pages to read at once: one under a Crawl-delay, never past the page or request budget."""
        batch_size = 1 if self.robots.crawl_delay() else self.limits.concurrent_requests
        return min(
            batch_size,
            self.limits.max_pages - self.pages_read,
            # known pages too, as an address that redirects to one is asked for again
            2 * self.limits.max_pages + len(self.known) - self.requests_sent,
        )

    def pop_batch(self, frontier: CrawlFrontier, size: int) -> list[tuple[str, int]]:
        """The next `size` pages to read. Known pages on the way are passed through their stored links."""
        batch = []
        while len(batch) < size and (item := frontier.pop()):
            if not self.pass_known(frontier, *item):
                batch.append(item)
        return batch

    def pass_known(self, frontier: CrawlFrontier, url: str, depth: int) -> bool:
        """Whether a resumed crawl already has the page, found by its link or a redirect. Its stored links are followed once."""
        links = self.known.get(normalize_url(url))
        if links is not None and frontier.visit(url, url):
            self.follow(frontier, links, depth)
        return links is not None

    def read_batch_pages(
        self, frontier: CrawlFrontier, batch: list[tuple[str, int]]
    ) -> Iterator[CrawledPage]:
        # A stop ends the crawl after this batch, so the pages it already read are kept.
        pages = self.read_batch([url for url, _depth in batch])
        for (url, depth), page in zip(batch, pages, strict=True):
            self.pass_known(frontier, page.final_url, depth)
            if page.error == TIME_LIMIT:
                self.stopped_reason = self.stopped_reason or TIME_LIMIT
            elif frontier.visit(url, page.final_url or url):
                self.pages_read += 1
                self.follow_page(frontier, page, depth)
                self.pages_found = frontier.pages_found
                yield page
            elif normalize_url(url) in [normalize_url(old) for old in self.revisit]:
                self.redirected.append(page)

    def read_batch(self, urls: list[str]) -> list[CrawledPage]:
        """The pages of `urls`, fetched at the same time."""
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
        if page.error != TIME_LIMIT and not self.scope.contains(page.final_url):
            return CrawledPage(url, page.final_url, page.status, "off_scope")
        return page

    def fetch(self, url: str) -> CrawledPage:
        """One page, wherever its redirects lead, with the content of its Markdown version when it has one."""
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
        """A Markdown version on the page's own host, which robots.txt lets the crawl read."""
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
        if self.follow_links and depth < self.limits.max_depth:
            frontier.add(self.filter_urls(links), depth + 1)

    def filter_urls(self, urls: list[str]) -> list[str]:
        """In-scope URLs that robots.txt and the path rules allow, one per page."""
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
            and self.is_included(url)
            and self.robots.allows(url)
        )

    def is_included(self, url: str) -> bool:
        return not self.include_patterns or any(
            contains_in_order(url, parts) for parts in self.include_patterns
        )


def validate_url(url: str) -> str:
    """A public http(s) address this server may reach, or a ValidationError."""
    url = (url or "").strip()
    if not frappe.utils.validate_url(url, valid_schemes=("http", "https")):
        frappe.throw(
            _("Use the full address, starting with https://"),
            title=_("Invalid URL"),
        )
    validate_reachable_url(url)
    return url


def validate_reachable_url(url: str):
    from frappe.utils.safe_exec import BlockedRequest, validate_request_url

    try:
        validate_request_url(url)
    except BlockedRequest:
        frappe.throw(
            _(
                "{0} can't be crawled. It must be a public web address that this server can reach."
            ).format(url),
            BlockedRequest,
            title=_("URL not allowed"),
        )

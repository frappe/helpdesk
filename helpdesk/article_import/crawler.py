import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import cached_property
from urllib.parse import urldefrag, urlsplit

import frappe
from frappe import _

from helpdesk.article_import.fetch import Fetcher, FetchError
from helpdesk.article_import.frontier import CrawlFrontier
from helpdesk.article_import.index_files import LlmsTxt, Sitemap
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.page import CrawledPage, PageParser
from helpdesk.article_import.robots import Robots
from helpdesk.article_import.scope import Scope, SkipRules
from helpdesk.article_import.urls import normalize_url, validate_source_url


class WebCrawler:
    def __init__(
        self,
        url: str,
        *,
        max_pages: int | None = None,
        include_paths: tuple[str, ...] = (),
        exclude_paths: tuple[str, ...] = (),
        is_stop_requested: Callable[[], bool] = lambda: False,
        known_pages: dict[str, list[str]] | None = None,
        listed_pages: list[str] | None = None,
        pages_to_revisit: list[str] | None = None,
    ):
        """`pages_to_revisit`: pages of earlier crawls, read last if nothing leads to them any more, to find the removed ones."""
        self.limits = CrawlLimits.from_settings(max_pages)
        self.known_pages = known_pages or {}
        self.listed_pages = listed_pages
        self.pages_to_revisit = pages_to_revisit or []
        self.revisit_keys = {normalize_url(url) for url in self.pages_to_revisit}
        self.start_url = validate_source_url(url)
        self.skip_rules = SkipRules(exclude_paths, include_paths)
        self.is_stop_requested = is_stop_requested
        self.scope = Scope(self.start_url)
        self.frontier = CrawlFrontier()
        # pages of earlier crawls whose address leads to a page this one had already read
        self.redirected: list[CrawledPage] = []
        self.stopped_reason: str | None = None
        self.last_request_at = 0.0
        self.pages_read = 0
        # Redirects to a page already read cost no page, so they get a request budget of their own.
        self.requests_sent = 0

    @classmethod
    def for_web_request(cls, url: str) -> "WebCrawler":
        """A crawler that answers within the time a web request can keep someone waiting."""
        crawler = cls(url)
        crawler.limits = crawler.limits.for_web_request()
        return crawler

    def validate_is_readable(self):
        if not self.robots.allows(self.start_url):
            frappe.throw(
                _("{0} doesn't allow automated readers or didn't answer.").format(
                    self.start_url
                )
            )
        if not self.llms_txt_pages and not self.start_page.is_ok:
            frappe.throw(
                _("We couldn't read {0}. Check the address and try again.").format(
                    self.start_url
                )
            )

    def has_markdown(self) -> bool:
        if self.llms_txt_pages:
            return True
        return self.has_markdown_version(self.start_page)

    @cached_property
    def start_page(self) -> CrawledPage:
        return self.download_page(self.start_url)

    @cached_property
    def llms_txt_pages(self) -> list[str]:
        return LlmsTxt(self.fetcher, self.start_url, self.scope).page_urls()

    def crawl(self) -> Iterator[CrawledPage]:
        """Yields each page as it is read. A failed page is yielded with `error` set; it never raises."""
        if self.robots.is_too_large:
            self.stopped_reason = "robots_too_large"
            return
        if not self.robots.allows(self.start_url):
            self.stopped_reason = "robots_blocked"
            return
        self.queue_first_pages()
        yield from self.read_pages()

    @cached_property
    def fetcher(self) -> Fetcher:
        return Fetcher(
            self.limits, deadline=time.monotonic() + self.limits.max_crawl_seconds
        )

    @cached_property
    def robots(self) -> Robots:
        return Robots(self.fetcher, self.start_url)

    def queue_first_pages(self):
        self.frontier.add([self.start_url], 0)
        if self.limits.max_depth:
            self.frontier.add(self.get_listed_pages(), 1)

    def get_listed_pages(self) -> list[str]:
        """The pages the site's index files named when the crawl began: a resumed crawl does not ask for them again."""
        if self.listed_pages is None:
            self.listed_pages = self.find_listed_pages()
        # skip paths can change between syncs, so the stored list is filtered on every run
        return self.filter_urls(self.listed_pages)

    def find_listed_pages(self) -> list[str]:
        sitemap = Sitemap(self.fetcher, self.start_url, self.scope, self.robots)
        return self.filter_urls(self.llms_txt_pages + sitemap.page_urls())

    def read_pages(self) -> Iterator[CrawledPage]:
        self.stop_if_requested()
        while not self.stopped_reason:
            batch = self.next_batch()
            if not batch:
                break
            self.requests_sent += len(batch)
            yield from self.visit_batch(batch)
            self.stop_if_requested()
        self.stop_if_pages_remain()

    def stop_if_requested(self):
        if not self.stopped_reason and self.is_stop_requested():
            self.stopped_reason = "cancelled"

    def next_batch(self) -> list[tuple[str, int]]:
        size = self.next_batch_size()
        batch = self.pop_batch(size)
        if size > 0 and not batch:
            revisits = self.filter_urls(self.pages_to_revisit)
            self.frontier.add(revisits, self.limits.max_depth)
            batch = self.pop_batch(size)
        return batch

    def next_batch_size(self) -> int:
        batch_size = 1 if self.robots.crawl_delay() else self.limits.concurrent_requests
        return min(
            batch_size,
            self.limits.max_pages - self.pages_read,
            # known pages too, as an address that redirects to one is asked for again
            2 * self.limits.max_pages + len(self.known_pages) - self.requests_sent,
        )

    def pop_batch(self, size: int) -> list[tuple[str, int]]:
        batch = []
        while len(batch) < size and (item := self.frontier.pop()):
            url, depth = item
            if self.is_known(url):
                self.follow_known_page(url, depth)
            else:
                batch.append(item)
        return batch

    def is_known(self, url: str) -> bool:
        return normalize_url(url) in self.known_pages

    def follow_known_page(self, url: str, depth: int):
        if self.frontier.mark_visited(url, url):
            self.queue_links(self.known_pages[normalize_url(url)], depth)

    def visit_batch(self, batch: list[tuple[str, int]]) -> Iterator[CrawledPage]:
        pages = self.read_concurrently([url for url, _depth in batch])
        for (url, depth), page in zip(batch, pages, strict=True):
            if self.is_known(page.final_url):
                self.follow_known_page(page.final_url, depth)
            if page.error == "time_limit":
                self.stopped_reason = self.stopped_reason or "time_limit"
            elif self.frontier.mark_visited(url, page.final_url or url):
                self.pages_read += 1
                self.stop_if_rate_limited(page)
                self.follow_page(page, depth)
                yield page
            elif normalize_url(url) in self.revisit_keys:
                self.redirected.append(page)

    def read_concurrently(self, urls: list[str]) -> list[CrawledPage]:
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
        page = self.read_preferring_markdown(url)
        if page.error == "time_limit":
            return page
        if not self.scope.contains(page.final_url):
            return CrawledPage(url, page.final_url, page.http_status, "off_scope")
        if self.is_redirected_to_a_skipped_page(url, page.final_url):
            return CrawledPage(url, page.final_url, page.http_status, "blocked")
        return page

    def is_redirected_to_a_skipped_page(self, url: str, final_url: str) -> bool:
        """A redirect must not get around robots.txt or the include and skip paths. The start page is read wherever it leads."""
        has_moved = normalize_url(final_url) != normalize_url(url)
        return url != self.start_url and has_moved and not self.allows(final_url)

    def read_preferring_markdown(self, url: str) -> CrawledPage:
        page = self.download_page(url)
        if not self.has_markdown_version(page):
            return page
        markdown = self.download_page(page.markdown_url)
        if not markdown.is_ok:
            return page
        return replace(
            page,
            error=None,
            title=markdown.title or page.title,
            html=markdown.html,
            text=markdown.text,
        )

    def download_page(self, url: str) -> CrawledPage:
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

    def stop_if_rate_limited(self, page: CrawledPage):
        """A 429 that outlived the retries: the rest would 429 too."""
        if page.http_status == 429:
            self.stopped_reason = self.stopped_reason or "rate_limited"

    def follow_page(self, page: CrawledPage, depth: int):
        if page.is_ok:
            self.queue_links(page.links, depth)

    def queue_links(self, links: list[str], depth: int):
        # a site that lists its pages has named them all, so the total is known before the first is read
        if not self.listed_pages and depth < self.limits.max_depth:
            self.frontier.add(self.filter_urls(links), depth + 1)

    def stop_if_pages_remain(self):
        if self.stopped_reason or self.pages_read < self.limits.max_pages:
            return
        if self.pop_batch(1):
            self.stopped_reason = "page_limit"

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

from dataclasses import dataclass, replace

import frappe
from frappe import _

KILOBYTE = 1024
MEGABYTE = 1024 * KILOBYTE
USER_AGENT = "Frappe-Helpdesk-Crawler"


@dataclass(frozen=True)
class CrawlLimits:
    """What one crawl may do. The HD Settings caps are ceilings: a source may ask for less, not more."""

    max_pages: int
    max_depth: int
    max_crawl_time: int
    concurrent_requests: int
    max_page_size: int
    page_timeout: int = 10
    sitemap_timeout: int = 30
    max_sitemap_size: int = 50 * MEGABYTE
    max_markdown_size: int = 50 * KILOBYTE
    max_robots_size: int = 512 * KILOBYTE
    max_sitemap_pages: int = 2000
    max_child_sitemaps: int = 5
    max_redirects: int = 5
    max_links: int = 1000
    max_retries: int = 2
    request_delay: float = 1
    max_wait: int = 30
    user_agent: str = USER_AGENT
    respect_robots_txt: bool = True

    @classmethod
    def from_settings(cls, max_pages: int | None = None, **overrides) -> "CrawlLimits":
        settings = frappe.get_cached_doc("HD Settings")
        return cls(
            max_pages=at_most(settings.crawl_max_pages, max_pages, _("Page limit")),
            max_depth=settings.crawl_max_depth,
            max_crawl_time=settings.crawl_max_minutes * 60,
            concurrent_requests=max(settings.crawl_concurrency, 1),
            max_page_size=settings.crawl_max_page_size * MEGABYTE,
            **overrides,
        )

    def for_web_request(self) -> "CrawlLimits":
        """For a look at a site while someone waits: 30 seconds in all, and no retries."""
        return replace(
            self, max_crawl_time=30, sitemap_timeout=10, max_retries=0, max_wait=0
        )

    def wait_seconds(self, crawl_delay: float | None) -> float:
        """The pause between two batches: the default or the site's Crawl-delay, whichever is longer."""
        return min(max(self.request_delay, crawl_delay or 0), self.max_wait)

    def request_seconds(self, timeout: float) -> float:
        """The longest one request can take: every attempt times out, each after the longest wait."""
        return (self.max_retries + 1) * (timeout + self.max_wait)

    def job_timeout(self) -> int:
        """The crawl time, plus the worst case of the request still running when it ends."""
        slowest_request = self.request_seconds(
            max(self.page_timeout, self.sitemap_timeout)
        )
        return int(self.max_crawl_time + slowest_request + self.max_wait + 60)


def at_most(ceiling: int, requested: int | None, label: str) -> int:
    """`requested`, or the settings' `ceiling` when none is asked for. Only a manager can raise the ceiling."""
    if not requested:
        return ceiling
    if requested > ceiling:
        frappe.throw(
            _("{0} can be at most {1}.").format(label, ceiling),
            title=_("Limit too high"),
        )
    return requested

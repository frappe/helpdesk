from dataclasses import dataclass, replace

import frappe
from frappe import _

KILOBYTE = 1024
MEGABYTE = 1024 * KILOBYTE
USER_AGENT = "Frappe-Helpdesk-Crawler"
# The most each HD Settings limit can be set to, so a typo cannot flood a site or a worker. None has no ceiling.
SETTINGS_CEILINGS = {
    "crawl_max_pages": 10000,
    "crawl_max_minutes": 240,
    "crawl_max_depth": 10,
    "crawl_concurrency": 10,
    # a cleaned page over the database's packet size (16 MB by default) fails its sync
    "crawl_max_page_size": None,
}


@dataclass(frozen=True)
class CrawlLimits:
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

    @classmethod
    def from_settings(cls, max_pages: int | None = None) -> "CrawlLimits":
        settings = frappe.get_cached_doc("HD Settings")
        return cls(
            max_pages=at_most(settings.crawl_max_pages, max_pages, _("Page limit")),
            max_depth=settings.crawl_max_depth,
            max_crawl_time=settings.crawl_max_minutes * 60,
            concurrent_requests=max(settings.crawl_concurrency, 1),
            max_page_size=settings.crawl_max_page_size * MEGABYTE,
        )

    def for_web_request(self) -> "CrawlLimits":
        return replace(
            self,
            max_crawl_time=30,
            sitemap_timeout=10,
            # a web worker holds each file whole
            max_sitemap_size=min(self.max_sitemap_size, 10 * MEGABYTE),
            max_retries=0,
            max_wait=0,
        )

    def wait_seconds(self, crawl_delay: float | None) -> float:
        return min(max(self.request_delay, crawl_delay or 0), self.max_wait)

    def longest_request_seconds(self, timeout: float) -> float:
        return (self.max_retries + 1) * (timeout + self.max_wait)

    def job_timeout(self) -> int:
        slowest_request = self.longest_request_seconds(
            max(self.page_timeout, self.sitemap_timeout)
        )
        return int(self.max_crawl_time + slowest_request + self.max_wait + 60)


def at_most(ceiling: int, requested: int | None, label: str) -> int:
    """`requested`, or the settings' `ceiling` when none is asked for. Only a manager can raise the ceiling."""
    if requested is None:
        return ceiling
    if requested > ceiling:
        frappe.throw(
            _("{0} can be at most {1}.").format(label, ceiling),
            title=_("Limit too high"),
        )
    return requested

from dataclasses import dataclass, replace

import frappe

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
    max_crawl_seconds: int
    concurrent_requests: int
    max_page_size: int
    page_timeout: int = 10
    index_file_timeout: int = 30
    max_index_file_size: int = 50 * MEGABYTE
    max_markdown_size: int = 50 * KILOBYTE
    max_robots_size: int = 512 * KILOBYTE
    max_listed_pages: int = 2000
    max_child_index_files: int = 5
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
            max_pages=settings.crawl_max_pages if max_pages is None else max_pages,
            max_depth=settings.crawl_max_depth,
            max_crawl_seconds=settings.crawl_max_minutes * 60,
            concurrent_requests=max(settings.crawl_concurrency, 1),
            max_page_size=settings.crawl_max_page_size * MEGABYTE,
        )

    def for_web_request(self) -> "CrawlLimits":
        return replace(
            self,
            max_crawl_seconds=30,
            index_file_timeout=10,
            # a web worker holds each file whole
            max_index_file_size=min(self.max_index_file_size, 10 * MEGABYTE),
            max_retries=0,
            max_wait=0,
        )

    def wait_seconds(self, crawl_delay: float | None) -> float:
        return min(max(self.request_delay, crawl_delay or 0), self.max_wait)

    def job_timeout(self) -> int:
        slowest_timeout = max(self.page_timeout, self.index_file_timeout)
        slowest_request = (self.max_retries + 1) * (slowest_timeout + self.max_wait)
        return int(self.max_crawl_seconds + slowest_request + self.max_wait + 60)

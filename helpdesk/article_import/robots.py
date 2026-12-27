from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

from helpdesk.article_import.fetch import Fetcher, FetchError


class Robots:
    """robots.txt per RFC 9309: missing (4xx) allows all, unreachable (5xx, 429) allows none."""

    def __init__(self, fetcher: Fetcher, start_url: str):
        self.user_agent = fetcher.limits.user_agent
        self.parser = RobotFileParser()
        self.is_too_large = False
        self.load(fetcher, urljoin(start_url, "/robots.txt"))

    def load(self, fetcher: Fetcher, url: str):
        limits = fetcher.limits
        try:
            robots_txt = fetcher.get(url, limits.max_robots_size, limits.page_timeout)
        except FetchError as e:
            self.is_too_large = e.code == "too_large"
            self.parser.allow_all = is_missing(e.status)
            self.parser.disallow_all = not self.parser.allow_all
        else:
            self.parse(robots_txt.text)

    def parse(self, text: str):
        try:
            # a byte order mark would hide the first rule
            self.parser.parse(text.lstrip("\ufeff").splitlines())
        except ValueError:
            # a number too long to read: as unreadable as no answer
            self.parser.disallow_all = True

    def allows(self, url: str) -> bool:
        return self.parser.can_fetch(self.user_agent, url)

    def crawl_delay(self) -> float | None:
        return self.parser.crawl_delay(self.user_agent)

    def sitemaps(self) -> list[str]:
        return self.parser.site_maps() or []


def is_missing(status: int | None) -> bool:
    return bool(status) and 400 <= status < 500 and status != 429

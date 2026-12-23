import re
from html import unescape
from urllib.parse import urljoin, urlsplit

from helpdesk.article_import.fetch import Download, Fetcher, FetchError
from helpdesk.article_import.robots import Robots
from helpdesk.article_import.scope import Scope
from helpdesk.article_import.urls import absolute_url, is_sitemap_url

LOCATION = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?([^<]*?)(?:\]\]>)?\s*</loc>")
LLMS_LINK = re.compile(r"^[ \t]*[-*] \[[^\]\n]+\]\(([^)\s]+)\)", re.M)
# Mintlify lists big sites as /_llms/<section>.txt.
LLMS_CHILD_INDEX = re.compile(r"/llms\.txt$|/_llms/.+\.txt$")


class IndexFile:
    def __init__(self, fetcher: Fetcher, start_url: str, scope: Scope):
        self.fetcher = fetcher
        self.start_url = start_url.rstrip("/")
        self.scope = scope

    def page_urls(self) -> list[str]:
        raise NotImplementedError

    def download(self, url: str) -> Download | None:
        limits = self.fetcher.limits
        try:
            index_file = self.fetcher.get(
                url, limits.max_index_file_size, limits.index_file_timeout
            )
        except FetchError:
            return None
        return None if index_file.content_type == "text/html" else index_file

    def in_scope(self, urls) -> list[str]:
        urls = dict.fromkeys(url for url in urls if self.scope.contains(url))
        return list(urls)[: self.fetcher.limits.max_listed_pages]


class Sitemap(IndexFile):
    def __init__(self, fetcher: Fetcher, start_url: str, scope: Scope, robots: Robots):
        super().__init__(fetcher, start_url, scope)
        self.robots = robots

    def page_urls(self) -> list[str]:
        for url in self.candidate_urls():
            if locations := self.locations(url):
                return self.in_scope(locations)
        return []

    def candidate_urls(self) -> list[str]:
        if is_sitemap_url(self.start_url):
            return [self.start_url]
        candidates = [
            f"{self.start_url}/sitemap.xml",
            urljoin(self.start_url, "/sitemap.xml"),
            *self.robots_sitemaps(),
        ]
        return list(dict.fromkeys(candidates))

    def robots_sitemaps(self) -> list[str]:
        root = urljoin(self.start_url, "/")
        urls = (absolute_url(root, href) for href in self.robots.sitemaps())
        return [url for url in urls if url and self.scope.is_same_site(url)]

    def locations(self, url: str) -> list[str]:
        kind, locations = parse_sitemap(self.download(url))
        return self.child_locations(locations) if kind == "sitemapindex" else locations

    def child_locations(self, children: list[str]) -> list[str]:
        locations = []
        children = [url for url in children if self.scope.is_same_site(url)]
        for child in children[: self.fetcher.limits.max_child_index_files]:
            kind, child_locations = parse_sitemap(self.download(child))
            if kind == "urlset":
                locations += child_locations
        return locations


class LlmsTxt(IndexFile):
    def page_urls(self) -> list[str]:
        pages, children = self.read_links(f"{self.start_url}/llms.txt")
        for child in children[: self.fetcher.limits.max_child_index_files]:
            child_pages, _grandchildren = self.read_links(child)
            pages += child_pages
        return self.in_scope(pages)

    def read_links(self, url: str) -> tuple[list[str], list[str]]:
        """The pages an llms.txt links to, and the child indexes on the same site."""
        llms_txt = self.download(url)
        if not llms_txt:
            return [], []
        pages, children = [], []
        for href in LLMS_LINK.findall(llms_txt.text):
            link = absolute_url(url, href)
            if not link:
                continue
            if not LLMS_CHILD_INDEX.search(urlsplit(link).path):
                pages.append(link)
            elif self.scope.is_same_site(link):
                children.append(link)
        return pages, list(dict.fromkeys(children))


def parse_sitemap(download: Download | None) -> tuple[str | None, list[str]]:
    """A sitemap's kind and locations. A DOCTYPE is refused, as it can declare entities."""
    if not download or "<!DOCTYPE" in download.text:
        return None, []
    kind = sitemap_kind(download.text)
    if not kind:
        return None, []
    urls = (
        absolute_url(download.url, unescape(location))
        for location in LOCATION.findall(download.text)
    )
    return kind, [url for url in urls if url]


def sitemap_kind(text: str) -> str | None:
    for kind in ("sitemapindex", "urlset"):
        if f"<{kind}" in text:
            return kind
    return None

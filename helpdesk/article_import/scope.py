from urllib.parse import unquote, urlsplit, urlunsplit

from helpdesk.article_import.urls import (
    bare_host,
    is_sitemap_url,
    is_storable_url,
    normalize_url,
    page_address,
)

ASSET_EXTENSIONS = frozenset(
	(
		".7z", ".avi", ".css", ".csv", ".doc", ".docx", ".eot", ".exe", ".gif", ".gz", ".ico",
		".jpeg", ".jpg", ".js", ".json", ".mov", ".mp3", ".mp4", ".otf", ".pdf", ".png", ".ppt",
		".pptx", ".rar", ".rss", ".svg", ".tar", ".ttf", ".wav", ".webm", ".webp", ".woff",
		".woff2", ".xls", ".xlsx", ".xml", ".zip",
	)
)  # fmt: skip
# Ends a skip path that names one page, as in robots.txt.
PAGE_END = "$"


class Scope:
    def __init__(self, start_url: str):
        """A sitemap given as the start address stands for the folder it is in."""
        if is_sitemap_url(start_url):
            start_url = start_url.rsplit("/", 1)[0]
        start = urlsplit(normalize_url(start_url))
        self.host = bare_host(start_url)
        # the host as the site's addresses spell it, with a port of its own
        self.netloc = start.netloc
        self.path = start.path.rstrip("/")

    def contains(self, url: str) -> bool:
        path = urlsplit(normalize_url(url)).path.rstrip("/")
        segments = unquote(urlsplit(url).path).split("/")
        return (
            is_storable_url(url)
            and self.is_same_site(url)
            and (path == self.path or path.startswith(f"{self.path}/"))
            and not any(segment in (".", "..") for segment in segments)
        )

    def is_same_site(self, url: str) -> bool:
        return bare_host(url) == self.host

    def folders(self, url: str) -> list[str]:
        """The parts of the address under the start address. The start page has one empty part."""
        path = urlsplit(normalize_url(url)).path.removeprefix(self.path)
        return unquote(path).strip("/").split("/")


class SkipRules:
    def __init__(self, exclude_paths=(), include_paths=()):
        self.skipped_pages = {
            path.removesuffix(PAGE_END)
            for path in exclude_paths
            if path.endswith(PAGE_END)
        }
        self.exclude_patterns = [self.pattern_parts(path) for path in exclude_paths]
        self.include_patterns = [self.pattern_parts(path) for path in include_paths]

    def skips(self, url: str) -> bool:
        path = urlsplit(url).path.lower()
        return (
            any(path.endswith(extension) for extension in ASSET_EXTENSIONS)
            or page_address(url) in self.skipped_pages
            or self.matches_a_pattern(url, self.exclude_patterns)
            or not self.is_included(url)
        )

    def is_included(self, url: str) -> bool:
        if not self.include_patterns:
            return True
        return self.matches_a_pattern(url, self.include_patterns)

    def matches_a_pattern(self, url: str, patterns: list[tuple[str, ...]]) -> bool:
        closed_url = self.with_closed_path(url)
        return any(
            self.contains_in_order(url, parts)
            or self.contains_in_order(closed_url, parts)
            for parts in patterns
        )

    @staticmethod
    def pattern_parts(pattern: str) -> tuple[str, ...]:
        return tuple(part for part in pattern.split("*") if part)

    @staticmethod
    def with_closed_path(url: str) -> str:
        """The address with a slash after its path, so /blog/ also matches the page at /blog."""
        parts = urlsplit(url)
        return urlunsplit(parts._replace(path=f"{parts.path.rstrip('/')}/"))

    @staticmethod
    def contains_in_order(url: str, parts: tuple[str, ...]) -> bool:
        """True when `url` contains each part, in order. Linear in the URL, unlike a regular expression."""
        position = 0
        for part in parts:
            if (position := url.find(part, position)) < 0:
                return False
            position += len(part)
        return True

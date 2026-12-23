import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from helpdesk.article_import.fetch import Fetcher, FetchError
from helpdesk.article_import.urls import canonical_host

ASSET_EXTENSIONS = frozenset(
	(
		".7z", ".avi", ".css", ".csv", ".doc", ".docx", ".eot", ".exe", ".gif", ".gz", ".ico",
		".jpeg", ".jpg", ".js", ".json", ".mov", ".mp3", ".mp4", ".otf", ".pdf", ".png", ".ppt",
		".pptx", ".rar", ".rss", ".svg", ".tar", ".ttf", ".wav", ".webm", ".webp", ".woff",
		".woff2", ".xls", ".xlsx", ".xml", ".zip",
	)
)  # fmt: skip
WEB_SCHEMES = ("http", "https")
INDEX_FILE = re.compile(r"/index\.(?:html?|php|md)$")
# a site can name one page as page, page.html and page.md
PAGE_SUFFIX = re.compile(r"\.(?:html?|md)$")
# What the URL fields of HD Article Import and HD Article Import Page have room for.
MAX_URL_FIELD_LENGTH = 500
DEFAULT_PORT = re.compile(r":(?:80|443)$")
TRACKING_PARAMETERS = re.compile(r"^(?:utm_.*|fbclid|gclid|msclkid|mc_cid|mc_eid)$")
# Ends a skip path that names one page, as in robots.txt.
PAGE_END = "$"


class Scope:
    def __init__(self, start_url: str):
        start = urlsplit(normalize_url(start_url))
        self.host = bare_host(start_url)
        # the host as the site's addresses spell it, with a port of its own
        self.netloc = start.netloc
        self.path = start.path.rstrip("/")

    def contains(self, url: str) -> bool:
        parts = urlsplit(url)
        path = urlsplit(normalize_url(url)).path.rstrip("/")
        segments = unquote(parts.path).split("/")
        return (
            is_storable_url(url)
            and bare_host(url) == self.host
            and (path == self.path or path.startswith(f"{self.path}/"))
            and not any(segment in (".", "..") for segment in segments)
        )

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
        self.exclude_patterns = [pattern_parts(pattern) for pattern in exclude_paths]
        self.include_patterns = [pattern_parts(pattern) for pattern in include_paths]

    def skips(self, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path.lower()
        return (
            parts.scheme not in WEB_SCHEMES
            or any(path.endswith(extension) for extension in ASSET_EXTENSIONS)
            or page_address(url) in self.skipped_pages
            or matches(url, self.exclude_patterns)
            or not self.is_included(url)
        )

    def is_included(self, url: str) -> bool:
        if not self.include_patterns:
            return True
        return matches(url, self.include_patterns)


class Robots:
    """robots.txt per RFC 9309: missing (4xx) allows all, unreachable (5xx, 429) allows none."""

    def __init__(self, fetcher: Fetcher, start_url: str):
        self.user_agent = fetcher.limits.user_agent
        self.parser = RobotFileParser()
        self.too_large = False
        self.load(fetcher, f"{site_root(start_url)}/robots.txt")

    def load(self, fetcher: Fetcher, url: str):
        limits = fetcher.limits
        try:
            robots_txt = fetcher.get(url, limits.max_robots_size, limits.page_timeout)
        except FetchError as e:
            self.too_large = e.code == "too_large"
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


def is_storable_url(url: str) -> bool:
    return len(url) <= MAX_URL_FIELD_LENGTH and urlsplit(url).scheme in WEB_SCHEMES


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme.lower() in WEB_SCHEMES else parts.scheme.lower()
    netloc = DEFAULT_PORT.sub("", parts.netloc.rsplit("@", 1)[-1])
    host = canonical_host(netloc).removeprefix("www.")
    path = PAGE_SUFFIX.sub("", INDEX_FILE.sub("", parts.path)).rstrip("/") or "/"
    return urlunsplit((scheme, host, path, normalize_query(parts.query), ""))


def page_address(url: str) -> str:
    """A page's address however a link spells it: no scheme, `www.`, closing slash or `.html`."""
    return normalize_url(url).partition("://")[2]


def website_key(url: str) -> str:
    """What makes two start addresses the same website: a query string does not change what is read."""
    return normalize_url(url).partition("?")[0]


def normalize_query(query: str) -> str:
    parameters = parse_qsl(query, keep_blank_values=True)
    return urlencode(
        sorted(
            (key, value)
            for key, value in parameters
            if not TRACKING_PARAMETERS.match(key)
        )
    )


def site_root(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def bare_host(url: str) -> str:
    return canonical_host(urlsplit(url).hostname or "").removeprefix("www.")


def pattern_parts(pattern: str) -> tuple[str, ...]:
    return tuple(part for part in pattern.split("*") if part)


def matches(url: str, patterns: list[tuple[str, ...]]) -> bool:
    return matches_any(url, patterns) or matches_any(with_closed_path(url), patterns)


def with_closed_path(url: str) -> str:
    """The address with a slash after its path, so /blog/ also matches the page at /blog."""
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"{parts.path.rstrip('/')}/"))


def matches_any(url: str, patterns: list[tuple[str, ...]]) -> bool:
    return any(contains_in_order(url, parts) for parts in patterns)


def contains_in_order(url: str, parts: tuple[str, ...]) -> bool:
    """True when `url` contains each part, in order. Linear in the URL, unlike a regular expression."""
    position = 0
    for part in parts:
        if (position := url.find(part, position)) < 0:
            return False
        position += len(part)
    return True

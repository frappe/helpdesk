import socket
from dataclasses import replace
from io import BytesIO
from unittest.mock import patch

from urllib3.response import HTTPResponse

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.limits import MEGABYTE, CrawlLimits
from helpdesk.article_import.page import CrawledPage

PUBLIC_ADDRESS = "93.184.216.34"
HTML = "text/html; charset=utf-8"
XML = "application/xml"
NEUTRAL_LIMITS = CrawlLimits(
    max_pages=200,
    max_depth=3,
    max_crawl_seconds=30 * 60,
    concurrent_requests=1,
    max_page_size=5 * MEGABYTE,
    request_delay=0,
)


def crawl(url: str = "https://example.com", **options) -> list[CrawledPage]:
    return list(WebCrawler(url, **options).crawl())


def read_url(url: str) -> CrawledPage:
    return WebCrawler(url).read_preferring_markdown(url)


def links(*paths: str) -> str:
    return "".join(f'<a href="{path}">{path}</a>' for path in paths)


def urlset(*urls: str) -> str:
    locs = "".join(f"<url><loc>{url}</loc></url>" for url in urls)
    return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'


def sitemap_index(*urls: str) -> str:
    locs = "".join(f"<sitemap><loc>{url}</loc></sitemap>" for url in urls)
    return f"<sitemapindex>{locs}</sitemapindex>"


class FakeSite:
    """Canned responses for example.com URLs. The real SSRF guard, redirects and retries still run,
    but no request leaves the machine. Unknown URLs answer 404."""

    def __init__(self, test_case):
        self.responses: dict[str, tuple[int, dict, bytes]] = {}
        self.requested: list[str] = []
        self.limits = NEUTRAL_LIMITS
        test_case.enterContext(patch("socket.getaddrinfo", side_effect=resolve))
        test_case.enterContext(
            patch(
                "urllib3.connectionpool.HTTPConnectionPool._make_request",
                autospec=True,
                side_effect=self.dispatch,
            )
        )
        test_case.enterContext(patch("urllib3.util.retry.time.sleep"))
        test_case.enterContext(
            patch.object(CrawlLimits, "from_settings", side_effect=self.from_settings)
        )

    def from_settings(self, max_pages=None) -> CrawlLimits:
        if max_pages is None:
            return self.limits
        return replace(self.limits, max_pages=max_pages)

    def set_limits(self, **limits):
        """`limits` are fields of CrawlLimits, in its units."""
        self.limits = replace(self.limits, **limits)

    def add(
        self,
        url: str,
        body: str | bytes = "",
        content_type: str = HTML,
        status: int = 200,
        **headers,
    ):
        body = body.encode() if isinstance(body, str) else body
        self.responses[url] = (status, {"Content-Type": content_type, **headers}, body)

    def page(self, url: str, body: str, title: str = "", head: str = ""):
        self.add(
            url,
            f"<html><head><title>{title}</title>{head}</head><body>{body}</body></html>",
        )

    def redirect(self, url: str, location: str, status: int = 301):
        self.add(url, status=status, Location=location)

    def dispatch(self, *args, **kwargs):
        """Looks `respond` up per request, so a test can replace it."""
        return self.respond(*args, **kwargs)

    def respond(self, pool, connection, method, path, *args, **kwargs):
        url = f"{pool.scheme}://{pool.host}{path}"
        self.requested.append(url)
        status, headers, body = self.responses.get(
            url, (404, {"Content-Type": HTML}, b"not found")
        )
        return HTTPResponse(
            body=BytesIO(body), status=status, headers=headers, preload_content=False
        )


def resolve(host, port, *args, **kwargs):
    try:
        socket.inet_aton(host)
        address = host
    except OSError:
        address = PUBLIC_ADDRESS
    return [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            (address, port or 0),
        )
    ]

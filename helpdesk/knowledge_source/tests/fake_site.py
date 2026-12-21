import socket
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from unittest.mock import patch

import frappe
from urllib3.response import HTTPResponse

from helpdesk.knowledge_source.limits import KILOBYTE, MEGABYTE, CrawlLimits

PUBLIC_ADDRESS = "93.184.216.34"
HTML = "text/html; charset=utf-8"
# Settings units, as HD Settings stores them, to CrawlLimits units.
UNITS = {
    "max_page_size": MEGABYTE,
    "max_sitemap_size": MEGABYTE,
    "max_markdown_size": KILOBYTE,
    "max_robots_size": KILOBYTE,
    "max_crawl_time": 60,
}
NEUTRAL_LIMITS = CrawlLimits(
    max_pages=200,
    max_depth=3,
    max_crawl_time=30 * 60,
    concurrent_requests=1,
    max_page_size=5 * MEGABYTE,
    request_delay=0,
)


def limits(**settings) -> CrawlLimits:
    """Test limits, with `settings` in the units HD Settings uses."""
    return replace(
        NEUTRAL_LIMITS,
        **{key: value * UNITS.get(key, 1) for key, value in settings.items()},
    )


class FakeSite:
    """Canned responses for example.com URLs. The real SSRF guard, redirects and retries still run,
    but no request leaves the machine. Unknown URLs answer 404."""

    def __init__(self, test_case, **settings):
        self.responses: dict[str, tuple[int, dict, bytes]] = {}
        self.requested: list[str] = []
        self.limits = limits(**settings)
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

    def from_settings(self, max_pages=None, **overrides) -> CrawlLimits:
        if max_pages and max_pages > self.limits.max_pages:
            frappe.throw("Page limit too high")
        return replace(
            self.limits, max_pages=max_pages or self.limits.max_pages, **overrides
        )

    @contextmanager
    def settings(self, **settings):
        """Changes the limits until the block ends."""
        before = self.limits
        self.limits = replace(
            before,
            **{key: value * UNITS.get(key, 1) for key, value in settings.items()},
        )
        try:
            yield
        finally:
            self.limits = before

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

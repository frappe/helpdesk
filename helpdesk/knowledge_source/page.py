from dataclasses import dataclass, field
from functools import cached_property
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag
from frappe.core.doctype.file.utils import get_content_hash

from helpdesk.knowledge_source.fetch import Download
from helpdesk.knowledge_source.html_cleanup import (
    PAGE_CLEANER,
    main_content,
    page_title,
    plain_text,
    prune_deep,
    tidy,
    without_page_tools,
)
from helpdesk.knowledge_source.limits import CrawlLimits
from helpdesk.knowledge_source.markdown_text import markdown_to_html
from helpdesk.knowledge_source.urls import absolute_url

HTML_TYPES = ("text/html", "application/xhtml+xml")
MARKDOWN_TYPES = ("text/markdown", "text/x-markdown")


@dataclass
class CrawledPage:
    """One fetched page. A failed page has `error` set to a reason code and no content."""

    url: str
    final_url: str = ""
    status: int | None = None
    error: str | None = None
    title: str = ""
    html: str = ""
    text: str = ""
    icon: str | None = None
    links: dict[str, str] = field(default_factory=dict, repr=False)
    markdown_url: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def address(self) -> str:
        """Where the page answers. An unreadable one is still at the address asked for."""
        return self.final_url if self.ok else self.url

    @cached_property
    def content_hash(self) -> str | None:
        """Changes only when the page's main content changes."""
        return get_content_hash(self.text) if self.ok else None


class PageParser:
    """Turns a download into a CrawledPage: main content, text, title, icon and links."""

    def __init__(self, download: Download, limits: CrawlLimits):
        self.download = download
        self.limits = limits

    def parse(self) -> CrawledPage:
        """Never raises: markup nested too deep for a parser fails this page only."""
        try:
            return self.read()
        except RecursionError:
            return self.failed("failed")

    def read(self) -> CrawledPage:
        if self.is_markdown():
            return self.from_markdown()
        if self.download.content_type in HTML_TYPES:
            return self.from_html()
        return self.failed("not_html")

    def is_markdown(self) -> bool:
        path = urlsplit(self.download.final_url).path
        return self.download.content_type in MARKDOWN_TYPES or (
            self.download.content_type == "text/plain" and path.endswith(".md")
        )

    def from_markdown(self) -> CrawledPage:
        if len(self.download.content) > self.limits.max_markdown_size:
            return self.failed("too_large")
        title, html = markdown_to_html(self.download.text)
        soup = BeautifulSoup(html, "html.parser")
        return self.build(title=title, main=main_content(soup), links=self.links(soup))

    def from_html(self) -> CrawledPage:
        soup = BeautifulSoup(
            self.download.content, "html.parser", from_encoding=self.download.charset
        )
        # read before main_content, which drops the navigation these come from
        links, title = self.links(soup), page_title(soup)
        return self.build(
            title=title,
            main=without_page_tools(main_content(soup)),
            links=links,
            icon=self.head_link(soup, "icon"),
            markdown_url=self.head_link(soup, "alternate", type="text/markdown"),
        )

    def build(self, title, main, links, icon=None, markdown_url=None) -> CrawledPage:
        text = plain_text(main)
        return CrawledPage(
            url=self.download.url,
            final_url=self.download.final_url,
            status=self.download.status,
            error=None if text else "empty",
            title=title,
            html=PAGE_CLEANER.clean(self.absolute_links(tidy(prune_deep(main)))),
            text=text,
            icon=icon,
            links=links,
            markdown_url=markdown_url,
        )

    def links(self, soup: BeautifulSoup) -> dict[str, str]:
        """Absolute link URLs and their anchor text, in page order, at most `max_links`."""
        links = {}
        for anchor in soup.find_all("a", href=True, limit=self.limits.max_links):
            if url := absolute_url(self.download.final_url, anchor["href"]):
                links.setdefault(url, anchor.get_text(" ", strip=True))
        return links

    def head_link(self, soup: BeautifulSoup, rel: str, **attributes) -> str | None:
        """The absolute URL of a `<link rel>`, such as the favicon or the page's Markdown version."""
        tag = soup.find(
            "link",
            rel=lambda value: (value or "").lower() == rel,
            href=True,
            **attributes,
        )
        return tag and absolute_url(self.download.final_url, tag["href"])

    def absolute_links(self, main: Tag) -> str:
        """`main` with its first `max_links` links made absolute, and the rest and malformed ones removed."""
        for count, tag in enumerate(main.select("a[href], img[src]")):
            attribute = "href" if tag.name == "a" else "src"
            if tag[attribute].startswith("#"):
                continue
            if count < self.limits.max_links and (
                url := absolute_url(self.download.final_url, tag[attribute])
            ):
                tag[attribute] = url
            else:
                del tag[attribute]
        return str(main)

    def failed(self, error: str) -> CrawledPage:
        return CrawledPage(
            self.download.url, self.download.final_url, self.download.status, error
        )

from dataclasses import dataclass, field
from functools import cached_property
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag
from frappe.core.doctype.file.utils import get_content_hash

from helpdesk.article_import.fetch import Download
from helpdesk.article_import.html_cleanup import (
    PAGE_CLEANER,
    flatten_card_links,
    main_content,
    page_title,
    plain_text,
    remove_deep_tags,
    remove_empty_tags,
    remove_noise,
    remove_page_tools,
)
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.markdown_text import markdown_title_and_html
from helpdesk.article_import.urls import absolute_url

HTML_TYPES = ("text/html", "application/xhtml+xml")
MARKDOWN_TYPES = ("text/markdown", "text/x-markdown")
FAVICON_LINK = 'link[rel~="icon" i][href]'
MARKDOWN_LINK = 'link[rel~="alternate" i][type="text/markdown"][href]'


@dataclass
class CrawledPage:
    url: str
    final_url: str = ""
    http_status: int | None = None
    error: str | None = None
    title: str = ""
    html: str = ""
    text: str = ""
    favicon: str | None = None
    links: list[str] = field(default_factory=list, repr=False)
    markdown_url: str | None = None

    @property
    def is_ok(self) -> bool:
        return self.error is None

    @property
    def address(self) -> str:
        """Where the page answers. An unreadable one is still at the address asked for."""
        return self.final_url if self.is_ok else self.url

    @cached_property
    def content_hash(self) -> str | None:
        return get_content_hash(self.text) if self.is_ok else None


class PageParser:
    def __init__(self, download: Download, limits: CrawlLimits):
        self.download = download
        self.limits = limits

    def parse(self) -> CrawledPage:
        """Never raises: markup nested too deep for a parser fails this page only."""
        try:
            return self.parse_by_content_type()
        except RecursionError:
            return self.failed_page("failed")

    def parse_by_content_type(self) -> CrawledPage:
        if self.is_markdown():
            return self.from_markdown()
        if self.download.content_type in HTML_TYPES:
            return self.from_html()
        return self.failed_page("not_html")

    def is_markdown(self) -> bool:
        path = urlsplit(self.download.final_url).path
        return self.download.content_type in MARKDOWN_TYPES or (
            self.download.content_type == "text/plain" and path.endswith(".md")
        )

    def from_markdown(self) -> CrawledPage:
        if len(self.download.content) > self.limits.max_markdown_size:
            return self.failed_page("too_large")
        title, html = markdown_title_and_html(self.download.text)
        soup = BeautifulSoup(html, "html.parser")
        remove_noise(soup)
        return self.build_page(title, main_content(soup), self.find_links(soup))

    def from_html(self) -> CrawledPage:
        soup = BeautifulSoup(
            self.download.content, "html.parser", from_encoding=self.download.charset
        )
        # read before remove_noise, which drops the navigation these come from
        links, title = self.find_links(soup), page_title(soup)
        remove_noise(soup)
        main = main_content(soup)
        remove_page_tools(main)
        return self.build_page(
            title,
            main,
            links,
            favicon=self.head_link(soup, FAVICON_LINK),
            markdown_url=self.head_link(soup, MARKDOWN_LINK),
        )

    def build_page(
        self, title, main, links, favicon=None, markdown_url=None
    ) -> CrawledPage:
        text = plain_text(main)
        html = self.clean_html(main)
        # escaping can make the cleaned page several times its download
        if len(html.encode()) > self.limits.max_page_size:
            return self.failed_page("too_large")
        return CrawledPage(
            url=self.download.url,
            final_url=self.download.final_url,
            http_status=self.download.status,
            error=None if text else "empty",
            title=title,
            html=html,
            text=text,
            favicon=favicon,
            links=links,
            markdown_url=markdown_url,
        )

    def clean_html(self, main: Tag) -> str:
        remove_deep_tags(main)
        flatten_card_links(main)
        remove_empty_tags(main)
        self.make_links_absolute(main)
        return PAGE_CLEANER.clean(str(main))

    def find_links(self, soup: BeautifulSoup) -> list[str]:
        anchors = soup.find_all("a", href=True, limit=self.limits.max_links)
        urls = (
            absolute_url(self.download.final_url, anchor["href"]) for anchor in anchors
        )
        return list(dict.fromkeys(url for url in urls if url))

    def head_link(self, soup: BeautifulSoup, selector: str) -> str | None:
        tag = soup.select_one(selector)
        return absolute_url(self.download.final_url, tag["href"]) if tag else None

    def make_links_absolute(self, main: Tag):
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

    def failed_page(self, error: str) -> CrawledPage:
        return CrawledPage(
            self.download.url, self.download.final_url, self.download.status, error
        )

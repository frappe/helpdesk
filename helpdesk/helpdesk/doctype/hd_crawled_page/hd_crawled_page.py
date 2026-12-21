# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import hashlib

import frappe
from frappe.model.document import Document
from frappe.model.rename_doc import rename_doc
from frappe.utils import get_datetime, now_datetime, strip_html

from helpdesk.knowledge_source.page import CrawledPage
from helpdesk.knowledge_source.scope import is_storable_url, normalize_url

PAGE = "HD Crawled Page"
GONE = ("not_found",)


class HDCrawledPage(Document):
    @classmethod
    def for_crawled(cls, source: str, crawled: CrawledPage) -> "HDCrawledPage":
        """The source's one page for what was read, new when no crawl has seen it before.
        A page that moved to another address keeps its record and article, unless the address has an article already.
        """
        page = cls.at(source, crawled.address)
        for earlier in cls.moved_to(source, crawled):
            if page and page.article:
                earlier.db_set("change_status", "Removed")
            elif page or not earlier.is_unmoved(crawled):
                page = earlier.move(crawled.address, replaced=page)
            else:
                page = earlier
        return page or frappe.new_doc(PAGE, source=source, url=crawled.url)

    @classmethod
    def at(cls, source: str, url: str) -> "HDCrawledPage | None":
        name = page_name(source, url)
        return frappe.get_doc(PAGE, name) if frappe.db.exists(PAGE, name) else None

    @classmethod
    def moved_to(cls, source: str, crawled: CrawledPage) -> list["HDCrawledPage"]:
        """The pages known by another address that now lead to the one read, those with an article first."""
        if not crawled.ok:
            return []
        rows = frappe.get_all(
            PAGE,
            filters={
                "source": source,
                "name": ("!=", page_name(source, crawled.address)),
            },
            or_filters={
                "name": page_name(source, crawled.url),
                "final_url": crawled.address,
            },
            fields=["name", "url", "final_url", "article"],
            order_by="creation asc",
        )
        # MariaDB also matches a final_url in another case
        return [
            frappe.get_doc(PAGE, row.name)
            for row in sorted(rows, key=lambda row: not row.article)
            if crawled.address == row.final_url
            or normalize_url(crawled.url) == normalize_url(row.url)
        ]

    def is_unmoved(self, crawled: CrawledPage) -> bool:
        """Its address redirects to where it did before."""
        return crawled.url == self.url and crawled.address == self.final_url

    def move(
        self, address: str, replaced: "HDCrawledPage | None" = None
    ) -> "HDCrawledPage":
        """Takes a new address, over from a record without an article. Its own article stays as it is."""
        if replaced:
            frappe.db.delete(PAGE, replaced.name)
        self.name = rename_doc(
            doc=self,
            new=page_name(self.source, address),
            force=True,
            ignore_permissions=True,
            show_alert=False,
            rebuild_search=False,
        )
        self.reload()
        self.url = address
        self.flags.has_moved = True
        return self

    def autoname(self):
        self.name = page_name(self.source, self.url)

    def record(self, crawled: CrawledPage):
        """Saves a fresh read of the page, and updates an untouched Draft article from it."""
        final_url = crawled.final_url or crawled.url
        self.final_url = final_url if is_storable_url(final_url) else None
        self.last_crawled_on = now_datetime()
        if crawled.ok:
            self.read_content(crawled)
        else:
            self.read_failure(crawled)
        self.save(ignore_permissions=True)
        if (
            self.change_status == "Changed"
            and self.article
            and not self.flags.has_moved
            and self.is_article_untouched()
        ):
            self.update_article()

    def read_content(self, crawled: CrawledPage):
        self.change_status = self.content_change(crawled.content_hash)
        self.update(
            {
                # without tags, as closing a cut one makes the title too long
                "title": strip_html(crawled.title)[: frappe.db.VARCHAR_LEN],
                "html": crawled.html,
                "content_hash": crawled.content_hash,
                "error": None,
                "links": "\n".join(crawled.links),
            }
        )

    def content_change(self, content_hash: str) -> str:
        if not self.content_hash:
            return "New"
        return "Unchanged" if self.content_hash == content_hash else "Changed"

    def read_failure(self, crawled: CrawledPage):
        # a failed read keeps the last good content
        is_gone = crawled.error in GONE and self.content_hash
        self.change_status = "Removed" if is_gone else "Failed"
        self.error = crawled.error

    def is_article_untouched(self) -> bool:
        """A Draft nobody edited since it was imported, so a sync may overwrite it."""
        status, modified = frappe.db.get_value(
            "HD Article", self.article, ["status", "modified"]
        )
        return status == "Draft" and get_datetime(modified) <= get_datetime(
            self.imported_on
        )

    def create_article(self, category: str) -> str:
        """A Draft article from this page."""
        self.article = self.new_article(category).insert().name
        self.mark_imported()
        return self.article

    def new_article(self, category: str) -> Document:
        return frappe.get_doc(
            {
                "doctype": "HD Article",
                "title": self.title or self.url[: frappe.db.VARCHAR_LEN],
                "content": self.html,
                "category": category,
                "status": "Draft",
            }
        )

    def update_article(self):
        """Replaces the article's content with the page's, keeping its title and status."""
        article = frappe.get_doc("HD Article", self.article)
        article.content = self.html
        article.save()
        self.mark_imported()

    def mark_imported(self):
        # after the article's save, so its modified is never later than imported_on
        self.imported_hash = self.content_hash
        self.imported_on = now_datetime()
        self.save(ignore_permissions=True)


def forget_deleted_article(doc, method=None):
    """HD Article on_trash hook. The page keeps its import date, so a sync does not draft it again."""
    frappe.db.set_value(PAGE, {"article": doc.name}, "article", None)


def page_name(source: str, url: str) -> str:
    """One name per source and page, however its URL is spelled, so a crawl updates the page in place."""
    key = f"{source}\n{normalize_url(url)}"
    return hashlib.sha256(key.encode()).hexdigest()[:20]

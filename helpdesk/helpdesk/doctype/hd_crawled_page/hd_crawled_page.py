# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import hashlib

import frappe
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime, strip_html

from helpdesk.knowledge_source.page import CrawledPage
from helpdesk.knowledge_source.scope import is_storable_url, normalize_url

PAGE = "HD Crawled Page"
GONE = ("not_found",)
IMPORT_FIELDS = ("article", "imported_on", "imported_hash", "content_hash")


class HDCrawledPage(Document):
    @classmethod
    def for_crawled(cls, source: str, crawled: CrawledPage) -> "HDCrawledPage":
        """The source's one page at the address that answered, new when no crawl has seen it before.
        A page that moved there hands over its article, unless the address had one already, even if deleted since.
        """
        page = (
            cls.at(source, crawled.address)
            # a failed read behind a redirect is the failure of the page it leads to
            or cls.at(source, crawled.final_url)
            or frappe.new_doc(PAGE, source=source, url=crawled.address)
        )
        earlier = cls.at(source, crawled.url)
        if earlier and earlier.name != page.name:
            page.take_over(earlier)
        return page

    @classmethod
    def at(cls, source: str, url: str) -> "HDCrawledPage | None":
        name = page_name(source, url)
        return frappe.get_doc(PAGE, name) if frappe.db.exists(PAGE, name) else None

    def take_over(self, earlier: "HDCrawledPage"):
        if self.imported_on:
            earlier.db_set("change_status", "Removed")
            return
        self.update({field: earlier.get(field) for field in IMPORT_FIELDS})
        frappe.db.delete(PAGE, earlier.name)
        self.flags.has_moved = True

    def autoname(self):
        self.name = page_name(self.source, self.url)

    def record(self, crawled: CrawledPage):
        final_url = crawled.final_url or crawled.url
        self.final_url = final_url if is_storable_url(final_url) else None
        self.last_crawled_on = now_datetime()
        if crawled.ok:
            self.store_content(crawled)
        else:
            self.store_failure(crawled)
        self.save(ignore_permissions=True)
        if self.can_update_article():
            self.update_article()

    def can_update_article(self) -> bool:
        has_changed = self.change_status == "Changed" and bool(self.article)
        # after a move, the new address may hold another text
        return has_changed and not self.flags.has_moved and self.is_article_untouched()

    def store_content(self, crawled: CrawledPage):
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

    def store_failure(self, crawled: CrawledPage):
        # a failed read keeps the last good content
        is_gone = crawled.error in GONE and self.content_hash
        self.change_status = "Removed" if is_gone else "Failed"
        self.error = crawled.error

    def is_article_untouched(self) -> bool:
        article = frappe.db.get_value(
            "HD Article", self.article, ["status", "modified"], as_dict=True
        )
        if not article or article.status != "Draft":
            return False
        return get_datetime(article.modified) <= get_datetime(self.imported_on)

    def create_article(self, category: str) -> str:
        self.article = self.new_article(category).insert().name
        self.mark_imported()
        return self.article

    def fail_draft(self):
        self.log_error("Couldn't draft an imported page")
        self.db_set({"change_status": "Failed", "error": "not_drafted"})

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
    key = f"{source}\n{normalize_url(url)}"
    return hashlib.sha256(key.encode()).hexdigest()[:20]

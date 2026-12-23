# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import hashlib
from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime, strip_html

from helpdesk.api.knowledge_base import _delete_article
from helpdesk.docs_import.page import CrawledPage
from helpdesk.docs_import.scope import bare_host, normalize_url

PAGE = "HD Article Import Page"
IMPORT_FIELDS = ("article", "imported_on", "imported_hash", "content_hash")


class HDArticleImportPage(Document):
    @classmethod
    def for_crawled(cls, source: str, crawled: CrawledPage) -> "HDArticleImportPage":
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
    def at(cls, source: str, url: str) -> "HDArticleImportPage | None":
        name = page_name(source, url)
        return frappe.get_doc(PAGE, name) if frappe.db.exists(PAGE, name) else None

    def take_over(self, earlier: "HDArticleImportPage"):
        if self.imported_on:
            earlier.db_set("status", "Removed")
            return
        self.update({field: earlier.get(field) for field in IMPORT_FIELDS})
        frappe.db.delete(PAGE, earlier.name)
        self.flags.has_moved = True

    def on_trash(self):
        """A page deleted by hand takes its untouched draft along; an article someone edited or published stays.
        A later sync drafts the page again."""
        if self.docs_import.is_running:
            frappe.throw(_("Pause the sync before deleting this page."))
        if self.article and self.is_article_untouched():
            _delete_article(self.article)

    def after_delete(self):
        self.docs_import.recount_pages()

    def skip(self):
        """Leaves the page out of later syncs: its address joins the import's skip paths and the page goes."""
        self.docs_import.add_skip_path(self.skip_path)
        self.delete(ignore_permissions=True)

    @property
    def skip_path(self) -> str:
        return f"{bare_host(self.url)}{urlsplit(self.url).path}"

    @property
    def docs_import(self) -> Document:
        return frappe.get_doc("HD Article Import", self.source)

    def autoname(self):
        self.name = page_name(self.source, self.url)

    def record(self, crawled: CrawledPage):
        self.last_crawled_on = now_datetime()
        has_new_content = self.has_new_content(crawled)
        if crawled.ok:
            self.store_content(crawled)
        else:
            self.store_failure(crawled)
        self.save(ignore_permissions=True)
        if has_new_content and self.can_update_article():
            self.update_article()

    def has_new_content(self, crawled: CrawledPage) -> bool:
        if not crawled.ok or not self.content_hash:
            return False
        return self.content_hash != crawled.content_hash

    def can_update_article(self) -> bool:
        # after a move, the new address may hold another text
        if not self.article or self.flags.has_moved:
            return False
        return self.is_article_untouched()

    def store_content(self, crawled: CrawledPage):
        self.update(
            {
                "status": "Synced",
                # without tags, as closing a cut one makes the title too long
                "title": strip_html(crawled.title)[: frappe.db.VARCHAR_LEN],
                "html": crawled.html,
                "content_hash": crawled.content_hash,
                "error": None,
                "links": "\n".join(crawled.links),
            }
        )

    def store_failure(self, crawled: CrawledPage):
        # a failed read keeps the last good content
        is_gone = crawled.error == "not_found" and self.content_hash
        self.status = "Removed" if is_gone else "Failed"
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
        self.db_set({"status": "Failed", "error": "not_drafted"})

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

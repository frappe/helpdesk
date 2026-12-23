# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import hashlib

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import IfNull
from frappe.utils import get_datetime, now_datetime, strip_html
from pypika.terms import Case, Criterion

from helpdesk.api.knowledge_base import _delete_article
from helpdesk.article_import.page import CrawledPage
from helpdesk.article_import.scope import PAGE_END, normalize_url, page_address

PAGE = "HD Article Import Page"
IMPORT_FIELDS = ("article", "imported_on", "imported_hash", "content_hash")


class HDArticleImportPage(Document):
    @classmethod
    def for_crawled(
        cls, article_import: str, crawled: CrawledPage
    ) -> "HDArticleImportPage":
        """The import's one page at the address that answered, new when no crawl has seen it before.
        A page that moved there hands over its article, unless the address had one already, even if deleted since.
        """
        page = (
            cls.at(article_import, crawled.address)
            # a failed read behind a redirect is the failure of the page it leads to
            or cls.at(article_import, crawled.final_url)
            or frappe.new_doc(PAGE, article_import=article_import, url=crawled.address)
        )
        earlier = cls.at(article_import, crawled.url)
        if earlier and earlier.name != page.name:
            page.take_over(earlier)
        return page

    @classmethod
    def at(cls, article_import: str, url: str) -> "HDArticleImportPage | None":
        name = page_name(article_import, url)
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
        if self.import_doc.is_running:
            frappe.throw(_("Pause the sync before deleting this page."))
        if self.article and self.is_article_untouched():
            _delete_article(self.article)

    def after_delete(self):
        self.import_doc.recount_pages()

    def skip(self):
        """Leaves the page out of later syncs: its address joins the import's skip paths and the page goes."""
        self.import_doc.add_skip_path(self.skip_path)
        self.delete()

    @property
    def skip_path(self) -> str:
        return f"{page_address(self.url)}{PAGE_END}"

    @property
    def import_doc(self) -> Document:
        return frappe.get_doc("HD Article Import", self.article_import)

    def autoname(self):
        self.name = page_name(self.article_import, self.url)

    def record(self, crawled: CrawledPage):
        self.last_crawled_on = now_datetime()
        has_new_content = self.has_new_content(crawled)
        if crawled.ok:
            self.store_content(crawled)
        else:
            self.store_failure(crawled)
        self.save()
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
        self.save()


def get_shown_pages(
    article_import: str, shown_status: str | None, search: str | None, page_length: int
) -> list[dict]:
    """A part of an import's pages as its list shows them: the unread first, then by address."""
    page = frappe.qb.DocType(PAGE)
    needs_review = Case().when(is_behind_the_website(page), 1).else_(0)
    query = (
        frappe.qb.from_(page)
        .select(page.name, page.url, page.title, page.status, page.error, page.article)
        .select(needs_review.as_("needs_review"))
        .where(page.article_import == article_import)
        .where(has_shown_status(page, shown_status))
        .orderby(page.status, page.url)
        .limit(page_length)
    )
    if search:
        query = query.where(
            page.title.like(f"%{search}%") | page.url.like(f"%{search}%")
        )
    return query.run(as_dict=True)


def is_behind_the_website(page) -> Criterion:
    """The page changed on the website after its article was last written."""
    return (IfNull(page.article, "") != "") & (page.imported_hash != page.content_hash)


def has_shown_status(page, shown_status: str | None) -> Criterion:
    """A synced page whose article is behind the website shows as "Out of sync"."""
    if shown_status == "Out of sync":
        return (page.status == "Synced") & is_behind_the_website(page)
    if shown_status == "Synced":
        return (page.status == "Synced") & is_behind_the_website(page).negate()
    if shown_status:
        return page.status == shown_status
    return Criterion.all()


def forget_deleted_article(doc, method=None):
    """HD Article on_trash hook. The page keeps its import date, so a sync does not draft it again."""
    frappe.db.set_value(PAGE, {"article": doc.name}, "article", None)


def page_name(article_import: str, url: str) -> str:
    key = f"{article_import}\n{normalize_url(url)}"
    return hashlib.sha256(key.encode()).hexdigest()[:20]

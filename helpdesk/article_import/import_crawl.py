from functools import cached_property

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.page import CrawledPage
from helpdesk.article_import.scope import is_storable_url, normalize_url, site_root
from helpdesk.article_import.sections import Sections
from helpdesk.article_import.urls import display_url
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    batched_article_index,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    HDArticleImportPage,
)

# A sync stopped for one of these reads on from where it stopped, and drafts its pages once the rest is read.
PAUSED_BY = ("cancelled", "time_limit", "rate_limited")


class ImportCrawl:
    def __init__(self, article_import: Document, resume: bool = False):
        self.article_import = article_import
        self.resume = resume

    def run(self):
        if self.article_import.is_cancel_requested:
            # stopped while the job waited in the queue; the import may have been cancelled since
            if self.article_import.is_running:
                self.article_import.finish("Stopped", "cancelled")
            return
        # again, as a retry of the job finds the failed run's counts
        self.article_import.update_status("Syncing", **self.starting_counts)
        frappe.db.commit()  # progress shows while the crawl runs  # nosemgrep
        try:
            with batched_article_index():
                self.finish_crawl(self.read_site())
        except Exception:
            self.fail_crawl()
            raise

    @property
    def starting_counts(self) -> dict:
        if self.resume:
            # the failed pages are read again, and count again then
            return {"pages_crawled": self.pages_read_so_far, "pages_failed": 0}
        return {
            "started_on": now_datetime(),
            "pages_crawled": 0,
            "pages_failed": 0,
            "drafts_created": 0,
        }

    @property
    def pages_read_so_far(self) -> int:
        return frappe.db.count("HD Article Import Page", self.read_by_this_sync)

    def retry_page(self, url: str) -> str | None:
        crawled = WebCrawler(self.article_import.url).read_now(url)
        # only now, so nothing is locked during the wait for the site
        self.article_import.lock_row()
        self.article_import.validate_can_start(resume=False)
        page = HDArticleImportPage.for_crawled(self.article_import.name, crawled)
        was_failed = page.status == "Failed"
        page.record(crawled)
        if crawled.ok and not page.imported_on and not self.article_import.is_paused:
            page.create_article(self.category_for(page.url))
        if crawled.ok and was_failed:
            self.article_import.db_set(
                "pages_failed", max(self.article_import.pages_failed - 1, 0)
            )
        self.article_import.publish_progress()
        return crawled.error

    def read_site(self) -> WebCrawler:
        crawler = self.make_crawler()
        for page in crawler.crawl():
            self.save_page_after_a_conflict(page, crawler.pages_found)
            frappe.db.commit()  # each page is kept if the job dies later  # nosemgrep
        for page in crawler.redirected:
            self.save_redirected_page(page)
        return crawler

    def make_crawler(self) -> WebCrawler:
        return WebCrawler(
            self.article_import.url,
            limit=self.pages_left,
            known=self.known_pages() if self.resume else None,
            index=self.listed_pages,
            revisit=self.pages_to_revisit(),
            include_paths=tuple((self.article_import.include_paths or "").split()),
            exclude_paths=tuple((self.article_import.exclude_paths or "").split()),
            should_stop=lambda: self.article_import.is_cancel_requested,
        )

    @property
    def listed_pages(self) -> list[str] | None:
        """What the site's index named when this sync began. None asks the site."""
        listed = self.article_import.listed_pages if self.resume else None
        return listed.split() if listed else None

    @property
    def pages_left(self) -> int:
        if not self.resume:
            return self.article_import.allowed_pages
        # a resumed crawl keeps its count, so only the raise is left to read
        return max(
            self.article_import.allowed_pages - self.article_import.pages_crawled, 0
        )

    def known_pages(self) -> dict[str, list[str]]:
        pages = frappe.get_all(
            "HD Article Import Page",
            filters=self.read_by_this_sync,
            fields=["url", "links"],
        )
        return {normalize_url(page.url): (page.links or "").split() for page in pages}

    @property
    def read_by_this_sync(self) -> dict:
        """Filters for the pages this sync has read so far. The rest were last read by an earlier one."""
        return {
            "article_import": self.article_import.name,
            "status": ("!=", "Failed"),
            "last_crawled_on": (">=", self.article_import.started_on),
        }

    def pages_to_revisit(self) -> list[str]:
        return frappe.get_all(
            "HD Article Import Page",
            filters={
                "article_import": self.article_import.name,
                "content_hash": ("is", "set"),
                "status": ("!=", "Removed"),
            },
            pluck="url",
            order_by="last_crawled_on asc",
        )

    def save_page_after_a_conflict(self, crawled: CrawledPage, pages_found: int):
        """A row someone else changed meanwhile fails the write once. A new transaction sees their change."""
        try:
            self.save_page(crawled, pages_found)
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            self.article_import.reload()
            self.save_page(crawled, pages_found)

    def save_page(self, crawled: CrawledPage, pages_found: int):
        HDArticleImportPage.for_crawled(self.article_import.name, crawled).record(
            crawled
        )
        values = {"pages_crawled": self.article_import.pages_crawled + 1}
        if not crawled.ok:
            values["pages_failed"] = self.article_import.pages_failed + 1
        if (
            crawled.icon
            and is_storable_url(crawled.icon)
            and not self.article_import.favicon
        ):
            values["favicon"] = crawled.icon
        self.article_import.db_set(values)
        self.article_import.publish_progress(
            pages_found=max(pages_found, self.article_import.pages_crawled),
            page={"title": crawled.title, "url": crawled.url, "error": crawled.error},
        )

    def save_redirected_page(self, crawled: CrawledPage):
        """The page it leads to is already saved, so only a move or a failure is news."""
        page = HDArticleImportPage.for_crawled(self.article_import.name, crawled)
        if page.flags.has_moved or not crawled.ok:
            page.record(crawled)

    def fail_crawl(self):
        frappe.db.rollback()
        self.article_import.finish(
            "Failed", error=_("The sync failed. The Error Log has the details.")
        )
        frappe.db.commit()  # the job rolls back for the re-raised error; Failed must stay  # nosemgrep

    def finish_crawl(self, crawler: WebCrawler):
        if not self.article_import.favicon:
            self.article_import.db_set(
                "favicon", f"{site_root(crawler.url)}/favicon.ico"
            )
        if not self.resume:
            self.article_import.db_set("listed_pages", "\n".join(crawler.index or []))
        reason = crawler.stopped_reason
        drafts_created = self.drafts_after(reason)
        error = turned_away_error(reason, self.article_import.url)
        if self.has_only_failures and not error and reason != "cancelled":
            self.article_import.finish(
                "Failed", error=unreadable_error(self.article_import.url)
            )
            return
        status = "Stopped" if reason else "Completed"
        self.article_import.finish(status, reason, error, drafts_created)

    def drafts_after(self, stopped_reason: str | None) -> int:
        if stopped_reason in PAUSED_BY:
            return self.article_import.drafts_created
        return self.draft_new_pages()

    @property
    def has_only_failures(self) -> bool:
        return 0 < self.article_import.pages_crawled <= self.article_import.pages_failed

    def draft_new_pages(self) -> int:
        # its category may have been merged or deleted while the site was read
        self.article_import.reload()
        # a crawl that reads on adds to the drafts of the part before it
        drafts_created = self.article_import.drafts_created
        self.show_drafting(drafts_created)
        for name in self.new_pages():
            if self.draft_page(frappe.get_doc("HD Article Import Page", name)):
                drafts_created += 1
            self.show_drafting(drafts_created)
        return drafts_created

    def draft_page(self, page: HDArticleImportPage) -> bool:
        """Whether the page became a draft. One that can't fails alone, and the next sync tries it again."""
        frappe.db.savepoint("draft_page")
        try:
            page.create_article(self.category_for(page.url))
        except frappe.ValidationError:
            frappe.db.rollback(save_point="draft_page")
            page.fail_draft()
            return False
        return True

    def category_for(self, url: str) -> str:
        if not self.article_import.group_by_section:
            return self.article_import.category
        return self.sections.category_for(url)

    @cached_property
    def sections(self) -> Sections:
        return Sections(self.article_import)

    def show_drafting(self, drafts_created: int):
        self.article_import.publish_progress(
            phase="drafting", drafts_created=drafts_created
        )
        frappe.db.commit()  # progress is only sent on commit  # nosemgrep

    def new_pages(self) -> list[str]:
        """Readable pages never drafted, also when an earlier crawl died before it could. One whose article was deleted keeps its import date, so it is not drafted again."""
        return frappe.get_all(
            "HD Article Import Page",
            filters={
                "article_import": self.article_import.name,
                "imported_on": ("is", "not set"),
                "content_hash": ("is", "set"),
                "status": ("!=", "Removed"),
            },
            pluck="name",
            order_by="url asc",
        )


def turned_away_error(stopped_reason: str | None, url: str) -> str | None:
    errors = {
        "rate_limited": _(
            "{0} asked us to slow down, so the sync stopped. Try again later."
        ),
        "robots_blocked": _(
            "{0} doesn't allow automated readers or didn't answer, so nothing was read."
        ),
        "robots_too_large": _(
            "The robots.txt of {0} is too large to read, so nothing was read."
        ),
    }
    if stopped_reason not in errors:
        return None
    return errors[stopped_reason].format(display_url(url))


def unreadable_error(url: str) -> str:
    return _("Couldn't read any page of {0}. No articles were changed.").format(
        display_url(url)
    )

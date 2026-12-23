from functools import cached_property

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from helpdesk.docs_import.crawler import WebCrawler
from helpdesk.docs_import.page import CrawledPage
from helpdesk.docs_import.scope import is_storable_url, normalize_url, site_root
from helpdesk.docs_import.sections import Sections
from helpdesk.docs_import.urls import display_url
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    batched_article_index,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    HDArticleImportPage,
)

# A sync stopped for one of these reads on from where it stopped, and drafts its pages once the rest is read.
PAUSED_BY = ("cancelled", "time_limit", "rate_limited")


class SourceCrawl:
    def __init__(self, source: Document, resume: bool = False):
        self.source = source
        self.resume = resume

    def run(self):
        if self.source.is_cancel_requested:
            # stopped while the job waited in the queue; the import may have been cancelled since
            if self.source.is_running:
                self.source.finish("Stopped", "cancelled")
            return
        # again, as a retry of the job finds the failed run's counts
        self.source.update_status("Syncing", **self.starting_counts)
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
        crawled = WebCrawler(self.source.url).read_now(url)
        # only now, so nothing is locked during the wait for the site
        self.source.lock_row()
        self.source.validate_can_start(resume=False)
        page = HDArticleImportPage.for_crawled(self.source.name, crawled)
        was_failed = page.status == "Failed"
        page.record(crawled)
        if crawled.ok and not page.imported_on and not self.source.is_paused:
            page.create_article(self.category_for(page.url))
        if crawled.ok and was_failed:
            self.source.db_set("pages_failed", max(self.source.pages_failed - 1, 0))
        self.source.publish_progress()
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
            self.source.url,
            limit=self.pages_left,
            known=self.known_pages() if self.resume else None,
            index=self.listed_pages,
            revisit=self.pages_to_revisit(),
            include_paths=tuple((self.source.include_paths or "").split()),
            exclude_paths=tuple((self.source.exclude_paths or "").split()),
            should_stop=lambda: self.source.is_cancel_requested,
        )

    @property
    def listed_pages(self) -> list[str] | None:
        """What the site's index named when this sync began. None asks the site."""
        listed = self.source.listed_pages if self.resume else None
        return listed.split() if listed else None

    @property
    def pages_left(self) -> int:
        if not self.resume:
            return self.source.allowed_pages
        # a resumed crawl keeps its count, so only the raise is left to read
        return max(self.source.allowed_pages - self.source.pages_crawled, 0)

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
            "source": self.source.name,
            "status": ("!=", "Failed"),
            "last_crawled_on": (">=", self.source.started_on),
        }

    def pages_to_revisit(self) -> list[str]:
        return frappe.get_all(
            "HD Article Import Page",
            filters={
                "source": self.source.name,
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
            self.source.reload()
            self.save_page(crawled, pages_found)

    def save_page(self, crawled: CrawledPage, pages_found: int):
        HDArticleImportPage.for_crawled(self.source.name, crawled).record(crawled)
        values = {"pages_crawled": self.source.pages_crawled + 1}
        if not crawled.ok:
            values["pages_failed"] = self.source.pages_failed + 1
        if crawled.icon and is_storable_url(crawled.icon) and not self.source.favicon:
            values["favicon"] = crawled.icon
        self.source.db_set(values)
        self.source.publish_progress(
            pages_found=max(pages_found, self.source.pages_crawled),
            page={"title": crawled.title, "url": crawled.url, "error": crawled.error},
        )

    def save_redirected_page(self, crawled: CrawledPage):
        """The page it leads to is already saved, so only a move or a failure is news."""
        page = HDArticleImportPage.for_crawled(self.source.name, crawled)
        if page.flags.has_moved or not crawled.ok:
            page.record(crawled)

    def fail_crawl(self):
        frappe.db.rollback()
        self.source.finish(
            "Failed", error=_("The sync failed. The Error Log has the details.")
        )
        frappe.db.commit()  # the job rolls back for the re-raised error; Failed must stay  # nosemgrep

    def finish_crawl(self, crawler: WebCrawler):
        if not self.source.favicon:
            self.source.db_set("favicon", f"{site_root(crawler.url)}/favicon.ico")
        if not self.resume:
            self.source.db_set("listed_pages", "\n".join(crawler.index or []))
        reason = crawler.stopped_reason
        drafts_created = self.drafts_after(reason)
        error = turned_away_error(reason, self.source.url)
        if self.has_only_failures and not error and reason != "cancelled":
            self.source.finish("Failed", error=unreadable_error(self.source.url))
            return
        status = "Stopped" if reason else "Completed"
        self.source.finish(status, reason, error, drafts_created)

    def drafts_after(self, stopped_reason: str | None) -> int:
        if stopped_reason in PAUSED_BY:
            return self.source.drafts_created
        return self.draft_new_pages()

    @property
    def has_only_failures(self) -> bool:
        return 0 < self.source.pages_crawled <= self.source.pages_failed

    def draft_new_pages(self) -> int:
        # its category may have been merged or deleted while the site was read
        self.source.reload()
        # a crawl that reads on adds to the drafts of the part before it
        drafts_created = self.source.drafts_created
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
        if not self.source.group_by_section:
            return self.source.category
        return self.sections.category_for(url)

    @cached_property
    def sections(self) -> Sections:
        return Sections(self.source)

    def show_drafting(self, drafts_created: int):
        self.source.publish_progress(phase="drafting", drafts_created=drafts_created)
        frappe.db.commit()  # progress is only sent on commit  # nosemgrep

    def new_pages(self) -> list[str]:
        """Readable pages never drafted, also when an earlier crawl died before it could. One whose article was deleted keeps its import date, so it is not drafted again."""
        return frappe.get_all(
            "HD Article Import Page",
            filters={
                "source": self.source.name,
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

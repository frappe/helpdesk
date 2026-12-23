from functools import cached_property
from urllib.parse import urljoin

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.page import CrawledPage
from helpdesk.article_import.sections import Sections
from helpdesk.article_import.urls import display_url, is_storable_url, normalize_url
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    batched_article_index,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    HDArticleImportPage,
)

# A sync stopped for one of these reads on from where it stopped, and drafts its pages once the rest is read.
PAUSED_BY = ("cancelled", "time_limit", "rate_limited")


class ArticleImportSync:
    def __init__(self, article_import: Document, resume: bool = False):
        self.article_import = article_import
        self.resume = resume

    def run(self):
        if self.article_import.is_pause_requested:
            self.finish_sync_paused_while_queued()
            return
        # a retried job starts from clean counts
        self.article_import.update_status("Syncing", **self.get_starting_progress())
        frappe.db.commit()  # progress shows while the site is read  # nosemgrep
        try:
            with batched_article_index():
                self.finish_sync(self.read_site())
        except Exception:
            self.fail_sync()
            raise

    def retry_page(self, url: str) -> str | None:
        crawled = WebCrawler.for_web_request(self.article_import.url).read_page(url)
        # only now, so nothing is locked during the wait for the site
        self.article_import.lock_row()
        self.article_import.validate_can_start(resume=False)
        page = self.page_for(crawled)
        was_failed = page.status == "Failed"
        page.save_crawl_result(crawled)
        if crawled.is_ok and not page.imported_on and not self.article_import.is_paused:
            page.create_article(self.category_for(page.url))
        if crawled.is_ok and was_failed:
            self.article_import.db_set(
                "pages_failed", max(self.article_import.pages_failed - 1, 0)
            )
        self.article_import.publish_progress()
        return crawled.error

    def finish_sync_paused_while_queued(self):
        """An unfinished sync discarded since then is no longer running, and stays as it is."""
        if self.article_import.is_running:
            self.article_import.finish("Stopped", "cancelled")

    def get_starting_progress(self) -> dict:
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
        return frappe.db.count("HD Article Import Page", self.this_sync_page_filters)

    def read_site(self) -> WebCrawler:
        crawler = self.make_crawler()
        for page in crawler.crawl():
            self.save_page_retrying_on_deadlock(page, crawler.frontier.pages_found)
            frappe.db.commit()  # each page is kept if the job dies later  # nosemgrep
        for page in crawler.redirected:
            self.save_redirected_page(page)
        return crawler

    def make_crawler(self) -> WebCrawler:
        return WebCrawler(
            self.article_import.url,
            max_pages=self.pages_left,
            known_pages=self.known_pages() if self.resume else None,
            listed_pages=self.listed_pages,
            pages_to_revisit=self.pages_to_revisit(),
            include_paths=tuple((self.article_import.include_paths or "").split()),
            exclude_paths=tuple((self.article_import.exclude_paths or "").split()),
            is_stop_requested=lambda: self.article_import.is_pause_requested,
        )

    @property
    def pages_left(self) -> int:
        page_limit = self.article_import.page_limit
        if not self.resume:
            return page_limit
        # a resumed sync keeps its count, so only the raise is left to read
        return max(page_limit - self.article_import.pages_crawled, 0)

    def known_pages(self) -> dict[str, list[str]]:
        pages = frappe.get_all(
            "HD Article Import Page",
            filters=self.this_sync_page_filters,
            fields=["url", "links"],
        )
        return {normalize_url(page.url): (page.links or "").split() for page in pages}

    @property
    def this_sync_page_filters(self) -> dict:
        """The pages this sync has read so far. The rest were last read by an earlier one."""
        return {
            "article_import": self.article_import.name,
            "status": ("!=", "Failed"),
            "last_crawled_on": (">=", self.article_import.started_on),
        }

    @property
    def listed_pages(self) -> list[str] | None:
        """What the site's index named when this sync began. None asks the site."""
        listed = self.article_import.listed_pages if self.resume else None
        return listed.split() if listed else None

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

    def save_page_retrying_on_deadlock(self, crawled: CrawledPage, pages_found: int):
        """A row someone else changed meanwhile fails the write once. A new transaction sees their change."""
        try:
            self.save_page(crawled, pages_found)
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            self.article_import.reload()
            self.save_page(crawled, pages_found)

    def save_page(self, crawled: CrawledPage, pages_found: int):
        self.page_for(crawled).save_crawl_result(crawled)
        self.article_import.db_set(self.progress_after(crawled))
        self.article_import.publish_progress(
            pages_found=max(pages_found, self.article_import.pages_crawled)
        )

    def progress_after(self, crawled: CrawledPage) -> dict:
        progress = {"pages_crawled": self.article_import.pages_crawled + 1}
        if not crawled.is_ok:
            progress["pages_failed"] = self.article_import.pages_failed + 1
        if (
            crawled.favicon
            and is_storable_url(crawled.favicon)
            and not self.article_import.favicon
        ):
            progress["favicon"] = crawled.favicon
        return progress

    def save_redirected_page(self, crawled: CrawledPage):
        """The page it leads to is already saved, so only a move or a failure is news."""
        page = self.page_for(crawled)
        if page.flags.has_moved or not crawled.is_ok:
            page.save_crawl_result(crawled)

    def page_for(self, crawled: CrawledPage) -> HDArticleImportPage:
        """The import's page at the address that answered, merged with the one that moved there."""
        article_import = self.article_import.name
        page = HDArticleImportPage.find_or_new(article_import, crawled)
        earlier = HDArticleImportPage.find_by_url(article_import, crawled.url)
        if earlier and earlier.name != page.name:
            page.merge_moved_page(earlier)
        return page

    def fail_sync(self):
        frappe.db.rollback()
        self.article_import.finish(
            "Failed", error=_("The sync failed. The Error Log has the details.")
        )
        frappe.db.commit()  # the job rolls back for the re-raised error; Failed must stay  # nosemgrep

    def finish_sync(self, crawler: WebCrawler):
        self.keep_site_details(crawler)
        reason = crawler.stopped_reason
        drafts_created = self.draft_unless_paused(reason)
        error = turned_away_error(reason, self.article_import.url)
        if self.has_only_failures and not error and reason != "cancelled":
            self.article_import.finish(
                "Failed", error=unreadable_error(self.article_import.url)
            )
            return
        status = "Stopped" if reason else "Completed"
        self.article_import.finish(status, reason, error, drafts_created)

    def keep_site_details(self, crawler: WebCrawler):
        if not self.article_import.favicon:
            self.article_import.db_set(
                "favicon", urljoin(crawler.start_url, "/favicon.ico")
            )
        if not self.resume:
            self.article_import.db_set(
                "listed_pages", "\n".join(crawler.listed_pages or [])
            )

    def draft_unless_paused(self, stopped_reason: str | None) -> int:
        """The drafts this sync has made so far. A paused one makes its drafts once the rest is read."""
        if stopped_reason in PAUSED_BY:
            return self.article_import.drafts_created
        return self.draft_new_pages()

    @property
    def has_only_failures(self) -> bool:
        return 0 < self.article_import.pages_crawled <= self.article_import.pages_failed

    def draft_new_pages(self) -> int:
        # its category may have been merged or deleted while the site was read
        self.article_import.reload()
        # a sync that reads on adds to the drafts of the part before it
        drafts_created = self.article_import.drafts_created
        self.show_drafting(drafts_created)
        for name in self.pages_to_draft():
            if self.draft_page(frappe.get_doc("HD Article Import Page", name)):
                drafts_created += 1
            self.show_drafting(drafts_created)
        return drafts_created

    def show_drafting(self, drafts_created: int):
        self.article_import.publish_progress(
            phase="drafting", drafts_created=drafts_created
        )
        frappe.db.commit()  # progress is only sent on commit  # nosemgrep

    def pages_to_draft(self) -> list[str]:
        """Readable pages never drafted, also when an earlier sync died before it could. One whose article was deleted keeps its import date, so it is not drafted again."""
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
        return self.sections.get_or_create_category_for(url)

    @cached_property
    def sections(self) -> Sections:
        return Sections(self.article_import)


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

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.helpdesk.doctype.hd_crawled_page.hd_crawled_page import HDCrawledPage
from helpdesk.knowledge_source.crawler import WebCrawler
from helpdesk.knowledge_source.page import CrawledPage
from helpdesk.knowledge_source.scope import is_storable_url, normalize_url, site_root
from helpdesk.knowledge_source.urls import display_url


class SourceCrawl:
    """The background job of an HD Knowledge Source: one crawl of its site, and drafts of the new pages."""

    def __init__(self, source: Document, resume: bool = False):
        self.source = source
        self.resume = resume

    def run(self):
        """Reads the site and saves each page as it is read."""
        if self.source.is_cancel_requested:
            return self.source.finish("Stopped", "cancelled")
        # again, as a retry of the job finds the failed run's counts
        self.source.update_status("Crawling", **starting_counts(self.resume))
        frappe.db.commit()  # progress shows while the crawl runs  # nosemgrep
        try:
            self.finish_crawl(self.read_site())
        except Exception:
            self.fail_crawl()
            raise

    def retry_page(self, url: str) -> str | None:
        """Reads one page again, and drafts it if it never was. Returns why it still can't be read."""
        crawled = WebCrawler(self.source.url).read_now(url)
        # only now, so nothing is locked during the wait for the site
        self.source.lock_row()
        self.source.validate_can_start(resume=False)
        page = HDCrawledPage.for_crawled(self.source.name, crawled)
        page.record(crawled)
        if crawled.ok and not page.imported_on:
            page.create_article(self.source.category)
        return crawled.error

    def read_site(self) -> WebCrawler:
        crawler = self.make_crawler()
        for page in crawler.crawl():
            self.save_page(page, crawler.pages_found)
            frappe.db.commit()  # each page is kept if the job dies later  # nosemgrep
        for page in crawler.redirected:
            self.save_redirected_page(page)
        return crawler

    def make_crawler(self) -> WebCrawler:
        return WebCrawler(
            self.source.url,
            sitemap=self.source.sitemap,
            # a resumed crawl keeps its count, so only the raise is left to read
            limit=(
                self.source.allowed_pages - self.source.pages_crawled
                if self.resume
                else self.source.allowed_pages
            ),
            known=self.known_pages() if self.resume else None,
            revisit=self.pages_to_revisit(),
            exclude_paths=tuple((self.source.exclude_paths or "").split()),
            should_stop=lambda: self.source.is_cancel_requested,
        )

    def known_pages(self) -> dict[str, list[str]]:
        """The pages the stopped crawl read, by normalized URL, with their links. Unreadable ones are tried again."""
        pages = frappe.get_all(
            "HD Crawled Page",
            filters={"source": self.source.name},
            fields=["url", "links", "change_status"],
            order_by="last_crawled_on desc",
        )
        return {
            normalize_url(page.url): (page.links or "").split()
            # the latest ones; the rest were last read by an earlier crawl
            for page in pages[: self.source.pages_crawled]
            if page.change_status != "Failed"
        }

    def pages_to_revisit(self) -> list[str]:
        return frappe.get_all(
            "HD Crawled Page",
            filters={
                "source": self.source.name,
                "content_hash": ("is", "set"),
                "change_status": ("!=", "Removed"),
            },
            pluck="url",
            order_by="last_crawled_on asc",
        )

    def save_page(self, crawled: CrawledPage, pages_found: int):
        HDCrawledPage.for_crawled(self.source.name, crawled).record(crawled)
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
        page = HDCrawledPage.for_crawled(self.source.name, crawled)
        if page.flags.has_moved or not crawled.ok:
            page.record(crawled)

    def fail_crawl(self):
        frappe.db.rollback()
        self.source.finish(
            "Failed", error=_("The crawl failed. The Error Log has the details.")
        )
        frappe.db.commit()  # the job rolls back for the re-raised error; Failed must stay  # nosemgrep

    def finish_crawl(self, crawler: WebCrawler):
        if not self.source.favicon:
            self.source.db_set("favicon", f"{site_root(crawler.url)}/favicon.ico")
        drafts_created = self.draft_new_pages()
        reason = crawler.stopped_reason
        status = "Stopped" if reason else "Completed"
        error = turned_away_error(reason, self.source.url)
        if self.has_only_failures and not error and reason != "cancelled":
            status, reason, error = "Failed", None, unreadable_error(self.source.url)
        self.source.finish(status, reason, error, drafts_created)

    @property
    def has_only_failures(self) -> bool:
        return 0 < self.source.pages_crawled <= self.source.pages_failed

    def draft_new_pages(self) -> int:
        """Drafts the pages that never were, and shows each draft as it is made."""
        drafts_created = 0
        self.show_drafting(drafts_created)
        for name in self.new_pages():
            drafts_created += self.draft_page(frappe.get_doc("HD Crawled Page", name))
            self.show_drafting(drafts_created)
        return drafts_created

    def draft_page(self, page: HDCrawledPage) -> bool:
        """Whether the page became a draft. One that can't fails alone, and the next sync tries it again."""
        frappe.db.savepoint("draft_page")
        try:
            page.create_article(self.source.category)
        except frappe.ValidationError:
            frappe.db.rollback(save_point="draft_page")
            page.fail_draft()
            return False
        return True

    def show_drafting(self, drafts_created: int):
        self.source.publish_progress(phase="drafting", drafts_created=drafts_created)
        frappe.db.commit()  # progress is only sent on commit  # nosemgrep

    def new_pages(self) -> list[str]:
        """Readable pages never drafted, also when an earlier crawl died before it could. One whose article was deleted keeps its import date, so it is not drafted again."""
        return frappe.get_all(
            "HD Crawled Page",
            filters={
                "source": self.source.name,
                "imported_on": ("is", "not set"),
                "content_hash": ("is", "set"),
                "change_status": ("!=", "Removed"),
            },
            pluck="name",
            order_by="url asc",
        )


def turned_away_error(stopped_reason: str | None, url: str) -> str | None:
    """Why the site itself ended the crawl, when it did."""
    errors = {
        "rate_limited": _(
            "{0} asked us to slow down, so the crawl stopped. Try again later."
        ),
        "robots_blocked": _(
            "{0} doesn't allow crawlers or didn't answer, so nothing was read."
        ),
        "robots_too_large": _(
            "The robots.txt of {0} is too large to read, so nothing was read."
        ),
    }
    error = errors.get(stopped_reason)
    return error and error.format(display_url(url))


def unreadable_error(url: str) -> str:
    return _("Couldn't read any page of {0}. No articles were changed.").format(
        display_url(url)
    )


def starting_counts(resume: bool) -> dict[str, int]:
    """A resumed crawl counts its pages on from where it stopped."""
    pages = {} if resume else {"pages_crawled": 0, "pages_failed": 0}
    return {"drafts_created": 0, **pages}

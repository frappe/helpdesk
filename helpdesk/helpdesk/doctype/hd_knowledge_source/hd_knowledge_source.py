# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import IfNull
from frappe.realtime import get_doctype_room
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.background_jobs import is_job_enqueued

from helpdesk.helpdesk.doctype.hd_crawled_page.hd_crawled_page import HDCrawledPage
from helpdesk.knowledge_source.crawler import WebCrawler, validate_url
from helpdesk.knowledge_source.limits import CrawlLimits
from helpdesk.knowledge_source.page import CrawledPage
from helpdesk.knowledge_source.scope import is_storable_url, normalize_url, site_root
from helpdesk.knowledge_source.urls import display_url
from helpdesk.notifications import notify_sync_failed

SOURCE = "HD Knowledge Source"
RUNNING = ("Queued", "Crawling")
SYNC_EVERY_DAYS = {"Daily": 1, "Weekly": 7}
SITEMAP_MODES = {"Only": "only", "Also": "include", "Ignore": "skip"}
PROGRESS_EVENT = "helpdesk:knowledge-source"
PROGRESS_FIELDS = (
    "status",
    "stopped_reason",
    "error",
    "page_limit",
    "pages_crawled",
    "pages_failed",
    "last_synced_on",
    "favicon",
)


class HDKnowledgeSource(Document):
    def validate(self):
        if self.has_value_changed("url"):
            self.url = validate_url(self.url)
            self.validate_not_imported()
        # raises when the limit is over the HD Settings cap
        CrawlLimits.from_settings(self.page_limit)

    def validate_not_imported(self):
        if set(self.names_for_url(self.url)) - {self.name}:
            frappe.throw(
                _("{0} is already imported. Sync it instead.").format(self.url)
            )

    @staticmethod
    def names_for_url(url: str) -> list[str]:
        """The imports of a website, newest first, however its address is spelled."""
        sources = frappe.get_all(
            SOURCE, fields=["name", "url"], order_by="creation desc"
        )
        return [
            source.name
            for source in sources
            if normalize_url(source.url) == normalize_url(url)
        ]

    def on_trash(self):
        if self.is_running:
            frappe.throw(_("Cancel the crawl before deleting this website."))
        frappe.db.delete("HD Crawled Page", {"source": self.name})

    @property
    def is_running(self) -> bool:
        return self.status in RUNNING

    @property
    def is_in_use(self) -> bool:
        """Whether it is being read, or has articles left that a sync would keep up to date."""
        return self.is_running or bool(
            frappe.db.exists(
                "HD Crawled Page", {"source": self.name, "article": ("is", "set")}
            )
        )

    @property
    def cancel_key(self) -> str:
        # In the cache, not the row: the crawl writes the row, and a stop written there mid-batch fails its next update.
        return f"hd_knowledge_source:cancel:{self.name}"

    @property
    def is_cancel_requested(self) -> bool:
        return bool(frappe.cache.get_value(self.cancel_key, expires=True))

    @property
    def can_resume(self) -> bool:
        """The last crawl ran out of time, or out of pages and the limit was raised since."""
        return (
            self.status == "Stopped"
            and self.stopped_reason in ("page_limit", "time_limit")
            and self.allowed_pages > self.pages_crawled
        )

    @property
    def allowed_pages(self) -> int:
        """Its page limit, or the HD Settings cap when that was lowered since."""
        return min(self.page_limit, CrawlLimits.from_settings().max_pages)

    @property
    def job_timeout(self) -> int:
        return CrawlLimits.from_settings(self.allowed_pages).job_timeout()

    def start_crawl(self, resume: bool = False):
        """Queues a crawl of the site. `resume` reads on from a crawl stopped at a limit."""
        self.lock_row()
        self.validate_can_start(resume)
        frappe.cache.delete_value(self.cancel_key)
        job_id = f"hd_knowledge_source::{self.name}"
        self.update_status(
            "Queued",
            stopped_reason=None,
            error=None,
            job_id=job_id,
            **starting_counts(resume),
        )
        frappe.enqueue(
            "helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source.run_crawl",
            source=self.name,
            resume=resume,
            queue="long",
            timeout=self.job_timeout,
            job_id=job_id,
            deduplicate=True,
            enqueue_after_commit=True,
        )

    def lock_row(self):
        """Holds the source until the commit, so a second start waits and then finds it queued."""
        self.flags.for_update = True
        self.reload()

    def validate_can_start(self, resume: bool):
        self.reset_if_stuck()
        if self.is_running:
            frappe.throw(_("This website is already being crawled."))
        if resume and not self.can_resume:
            frappe.throw(
                _(
                    "Only a crawl that stopped at a limit, with pages left to read, can go on."
                )
            )

    def start_scheduled_sync(self):
        self.lock_row()
        self.reset_if_stuck()
        if not self.is_running:
            self.start_crawl()

    def cancel_crawl(self):
        """Asks the crawl to stop after its current batch. A crawl that already ended is left as it is."""
        if self.is_running:
            frappe.cache.set_value(self.cancel_key, 1, expires_in_sec=self.job_timeout)

    def reset_if_stuck(self):
        """A crawl whose job is gone, say after a worker restart, is marked Failed."""
        if self.is_stuck:
            self.finish(
                "Failed", error=_("The crawl stopped unexpectedly. Sync to try again.")
            )

    @property
    def is_stuck(self) -> bool:
        # a crawl gets its job only after the commit, so one queued just now has none yet
        has_settled = get_datetime(self.modified) < add_to_date(None, minutes=-1)
        return self.is_running and has_settled and not is_job_enqueued(self.job_id)

    def page_counts(self) -> dict[str, int]:
        """The source's pages, counted by change status."""
        rows = frappe.get_all(
            "HD Crawled Page",
            filters={"source": self.name},
            fields=["change_status", {"COUNT": "*", "as": "count"}],
            group_by="change_status",
        )
        return {row.change_status: row.count for row in rows}

    def crawl(self, resume: bool = False):
        """The background job: reads the site and saves each page as it is read."""
        if self.is_cancel_requested:
            return self.finish("Stopped", "cancelled")
        # again, as a retry of the job finds the failed run's counts
        self.update_status("Crawling", **starting_counts(resume))
        frappe.db.commit()  # nosemgrep: progress shows while the crawl runs
        try:
            self.finish_crawl(self.read_site(resume))
        except Exception:
            self.fail_crawl()
            raise

    def read_site(self, resume: bool) -> WebCrawler:
        crawler = self.make_crawler(resume)
        for page in crawler.crawl():
            self.save_page(page, crawler.pages_found)
            frappe.db.commit()  # nosemgrep: each page is kept if the job dies later
        return crawler

    def make_crawler(self, resume: bool) -> WebCrawler:
        return WebCrawler(
            self.url,
            sitemap=SITEMAP_MODES[self.sitemap],
            # a resumed crawl keeps its count, so only the raise is left to read
            limit=(
                self.allowed_pages - self.pages_crawled
                if resume
                else self.allowed_pages
            ),
            known=self.known_pages() if resume else None,
            revisit=self.pages_to_revisit(),
            include_paths=tuple((self.include_paths or "").split()),
            exclude_paths=tuple((self.exclude_paths or "").split()),
            should_stop=lambda: self.is_cancel_requested,
        )

    def known_pages(self) -> dict[str, list[str]]:
        """The pages the stopped crawl read, under each address they answer to, with their links. Unreadable ones are tried again."""
        pages = frappe.get_all(
            "HD Crawled Page",
            filters={"source": self.name},
            fields=["url", "final_url", "links", "change_status"],
            order_by="last_crawled_on desc",
        )
        known = {}
        # the latest ones; the rest were last read by an earlier crawl
        for page in pages[: self.pages_crawled]:
            if page.change_status != "Failed":
                for url in filter(None, (page.url, page.final_url)):
                    known[normalize_url(url)] = (page.links or "").split()
        return known

    def pages_to_revisit(self) -> list[str]:
        return frappe.get_all(
            "HD Crawled Page",
            filters={
                "source": self.name,
                "content_hash": ("is", "set"),
                "change_status": ("!=", "Removed"),
            },
            pluck="url",
            order_by="last_crawled_on asc",
        )

    def save_page(self, crawled: CrawledPage, pages_found: int):
        HDCrawledPage.for_url(self.name, crawled.url).record(crawled)
        values = {"pages_crawled": self.pages_crawled + 1}
        if not crawled.ok:
            values["pages_failed"] = self.pages_failed + 1
        if crawled.icon and is_storable_url(crawled.icon) and not self.favicon:
            values["favicon"] = crawled.icon
        self.db_set(values)
        self.publish_progress(
            pages_found=max(pages_found, self.pages_crawled),
            page={"title": crawled.title, "url": crawled.url, "error": crawled.error},
        )

    def fail_crawl(self):
        frappe.db.rollback()
        self.finish(
            "Failed", error=_("The crawl failed. The Error Log has the details.")
        )
        frappe.db.commit()  # nosemgrep: the job rolls back for the re-raised error; Failed must stay

    def finish_crawl(self, crawler: WebCrawler):
        if not self.favicon:
            self.db_set("favicon", f"{site_root(crawler.url)}/favicon.ico")
        drafts_created = self.draft_new_pages()
        reason = crawler.stopped_reason
        status = "Stopped" if reason else "Completed"
        error = turned_away_error(reason, self.url)
        if self.has_only_failures and not error and reason != "cancelled":
            status, reason, error = "Failed", None, unreadable_error(self.url)
        self.finish(status, reason, error, drafts_created)

    @property
    def has_only_failures(self) -> bool:
        return 0 < self.pages_crawled <= self.pages_failed

    def draft_new_pages(self) -> int:
        """Drafts the pages that never were, and shows each draft as it is made."""
        drafts_created = 0
        self.show_drafting(drafts_created)
        for drafts_created, name in enumerate(self.new_pages(), start=1):
            frappe.get_doc("HD Crawled Page", name).create_article(self.category)
            self.show_drafting(drafts_created)
        return drafts_created

    def show_drafting(self, drafts_created: int):
        self.publish_progress(phase="drafting", drafts_created=drafts_created)
        frappe.db.commit()  # nosemgrep: progress is only sent on commit

    def new_pages(self) -> list[str]:
        """Readable pages never drafted, also when an earlier crawl died before it could. One whose article was deleted keeps its import date, so it is not drafted again."""
        return frappe.get_all(
            "HD Crawled Page",
            filters={
                "source": self.name,
                "imported_on": ("is", "not set"),
                "content_hash": ("is", "set"),
                "change_status": ("!=", "Removed"),
            },
            pluck="name",
            order_by="url asc",
        )

    def finish(
        self,
        status: str,
        stopped_reason: str | None = None,
        error: str | None = None,
        drafts_created: int = 0,
    ):
        values = {"status": status, "stopped_reason": stopped_reason, "error": error}
        if self.pages_crawled > self.pages_failed and not error:
            values["last_synced_on"] = now_datetime()
        if error or stopped_reason == "cancelled":
            # not the few it got to: the pages of earlier syncs are still here
            values["pages_crawled"] = self.kept_pages
        self.db_set(values)
        self.publish_progress(drafts_created=drafts_created)
        if error:
            notify_sync_failed(self)

    @property
    def kept_pages(self) -> int:
        return frappe.db.count(
            "HD Crawled Page", {"source": self.name, "change_status": ("!=", "Removed")}
        )

    def update_status(self, status: str, **values):
        self.db_set({"status": status, **values})
        self.publish_progress()

    def publish_progress(self, **details):
        """The source's progress fields, plus `details` of this moment, such as the page just read."""
        frappe.publish_realtime(
            PROGRESS_EVENT,
            {
                "name": self.name,
                **{field: self.get(field) for field in PROGRESS_FIELDS},
                **details,
            },
            room=get_doctype_room(self.doctype),
            after_commit=True,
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
    return _("Couldn't read any page of {0}, so nothing changed.").format(
        display_url(url)
    )


def starting_counts(resume: bool) -> dict[str, int]:
    """A resumed crawl counts on from where it stopped."""
    return {} if resume else {"pages_crawled": 0, "pages_failed": 0}


def run_crawl(source: str, resume: bool = False):
    """The enqueued job."""
    frappe.get_doc(SOURCE, source).crawl(resume)


def sync_due_sources():
    """Daily job: queues a crawl of each source whose automatic sync is due."""
    for every, days in SYNC_EVERY_DAYS.items():
        for name in due_source_names(every, days):
            frappe.get_doc(SOURCE, name).start_scheduled_sync()


def due_source_names(every: str, days: int) -> list[str]:
    source = frappe.qb.DocType(SOURCE)
    # a source that never synced counts from when it was added
    last_synced = IfNull(source.last_synced_on, source.creation)
    # an hour of slack, so a sync that took a while is not pushed a whole day
    due_by = add_to_date(now_datetime(), days=-days, hours=1)
    return (
        frappe.qb.from_(source)
        .select(source.name)
        .where(source.auto_sync == every)
        .where(last_synced <= due_by)
        .run(pluck=True)
    )

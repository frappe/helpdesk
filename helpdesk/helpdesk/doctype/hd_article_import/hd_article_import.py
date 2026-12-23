# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import IfNull
from frappe.realtime import get_doctype_room
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.background_jobs import get_job, is_job_enqueued
from pypika.terms import Criterion

from helpdesk.docs_import.crawler import validate_url
from helpdesk.docs_import.limits import CrawlLimits
from helpdesk.docs_import.scope import website_key
from helpdesk.docs_import.source_crawl import PAUSED_BY, SourceCrawl

SOURCE = "HD Article Import"
RUNNING = ("Queued", "Syncing")
RESUMABLE = ("page_limit", *PAUSED_BY)
SYNC_EVERY_DAYS = {"Daily": 1, "Weekly": 7}
PROGRESS_EVENT = "helpdesk:docs-import"
PROGRESS_FIELDS = (
    "status",
    "stopped_reason",
    "error",
    "pages_crawled",
    "pages_failed",
    "drafts_created",
    "last_synced_on",
    "favicon",
)


class HDArticleImport(Document):
    def validate(self):
        if self.has_value_changed("url"):
            self.url = validate_url(self.url)
            self.validate_not_imported()

    def validate_not_imported(self):
        if set(self.names_for_url(self.url)) - {self.name}:
            frappe.throw(
                _("{0} is already imported. Sync it instead.").format(self.url)
            )

    @staticmethod
    def names_for_url(url: str) -> list[str]:
        sources = frappe.get_all(
            SOURCE, fields=["name", "url"], order_by="creation desc"
        )
        return [
            source.name
            for source in sources
            if website_key(source.url) == website_key(url)
        ]

    def on_trash(self):
        self.reset_if_stuck()
        if self.is_running:
            frappe.throw(_("Pause the sync before deleting this source."))
        frappe.db.delete("HD Article Import Page", {"source": self.name})
        frappe.cache.delete_value(self.cancel_key)

    @property
    def is_running(self) -> bool:
        return self.status in RUNNING

    @property
    def is_in_use(self) -> bool:
        return self.is_running or bool(
            frappe.db.exists(
                "HD Article Import Page",
                {"source": self.name, "article": ("is", "set")},
            )
        )

    @property
    def cancel_key(self) -> str:
        # In the cache, not the row: the crawl writes the row, and a stop written there mid-batch fails its next update.
        return f"hd_article_import:cancel:{self.name}"

    @property
    def is_cancel_requested(self) -> bool:
        return bool(frappe.cache.get_value(self.cancel_key, expires=True))

    @property
    def can_resume(self) -> bool:
        return (
            self.status == "Stopped"
            and self.stopped_reason in RESUMABLE
            and self.allowed_pages > self.pages_crawled
        )

    @property
    def is_paused(self) -> bool:
        return self.status == "Stopped" and self.stopped_reason in PAUSED_BY

    @property
    def allowed_pages(self) -> int:
        return CrawlLimits.from_settings().max_pages

    @property
    def job_id(self) -> str:
        return f"hd_article_import::{self.name}"

    @property
    def job_timeout(self) -> int:
        return CrawlLimits.from_settings().job_timeout()

    def start_crawl(self, resume: bool = False):
        self.lock_row()
        self.validate_can_start(resume)
        frappe.cache.delete_value(self.cancel_key)
        counts = SourceCrawl(self, resume).starting_counts
        self.update_status("Queued", stopped_reason=None, error=None, **counts)
        frappe.enqueue(
            "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.run_crawl",
            source=self.name,
            resume=resume,
            queue="long",
            timeout=self.job_timeout,
            job_id=self.job_id,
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
            frappe.throw(_("This source is already being synced."))
        if resume and not self.can_resume:
            frappe.throw(
                _("Only a sync that stopped with pages left to read can continue.")
            )

    def cancel_crawl(self):
        self.reset_if_stuck()
        if not self.is_running:
            return
        # no expiry: a job a worker took just now must still find it
        frappe.cache.set_value(self.cancel_key, 1)
        if self.status == "Queued":
            self.remove_queued_job()
            self.finish("Stopped", "cancelled")

    def remove_queued_job(self):
        """Left in the queue, it keeps the next start out and runs in its place."""
        job = get_job(self.job_id)
        if job and job.is_queued:
            job.delete()

    def discard_unfinished_sync(self):
        """Throws away the pages a stopped sync read and never drafted. An import that has nothing else goes with them."""
        if not self.is_paused:
            frappe.throw(_("Only a paused import can be cancelled."))
        frappe.db.delete(
            "HD Article Import Page",
            {"source": self.name, "imported_on": ("is", "not set")},
        )
        if not self.is_in_use:
            return self.delete()
        self.update_status(
            "Completed",
            stopped_reason=None,
            pages_crawled=self.kept_pages,
            pages_failed=0,
        )

    def reset_if_stuck(self):
        if self.is_stuck:
            self.finish(
                "Failed", error=_("The sync stopped unexpectedly. Sync again to retry.")
            )

    @property
    def is_stuck(self) -> bool:
        # a crawl gets its job only after the commit, so one queued just now has none yet
        has_settled = get_datetime(self.modified) < add_to_date(None, minutes=-1)
        return self.is_running and has_settled and not is_job_enqueued(self.job_id)

    def finish(
        self,
        status: str,
        stopped_reason: str | None = None,
        error: str | None = None,
        drafts_created: int = 0,
    ):
        values = {
            "status": status,
            "stopped_reason": stopped_reason,
            "error": error,
            "drafts_created": drafts_created,
        }
        has_read_a_page = self.pages_crawled > self.pages_failed
        if has_read_a_page and not error:
            values["last_synced_on"] = now_datetime()
        if error:
            # not the few it got to: the pages of earlier syncs are still here
            values["pages_crawled"] = self.kept_pages
        self.db_set(values)
        self.publish_progress()
        self.notify_update()

    @property
    def kept_pages(self) -> int:
        return frappe.db.count(
            "HD Article Import Page", {"source": self.name, "status": ("!=", "Removed")}
        )

    @property
    def failed_pages(self) -> int:
        return frappe.db.count(
            "HD Article Import Page", {"source": self.name, "status": "Failed"}
        )

    def recount_pages(self):
        self.db_set(
            {"pages_crawled": self.kept_pages, "pages_failed": self.failed_pages}
        )
        self.publish_progress()

    def add_skip_path(self, path: str):
        self.exclude_paths = f"{self.exclude_paths or ''}\n{path}".strip()
        self.save()

    def update_status(self, status: str, **values):
        self.db_set({"status": status, **values})
        self.publish_progress()

    def publish_progress(self, **details):
        frappe.publish_realtime(
            PROGRESS_EVENT,
            {
                "name": self.name,
                "page_limit": self.allowed_pages,
                **{field: self.get(field) for field in PROGRESS_FIELDS},
                **details,
            },
            room=get_doctype_room(self.doctype),
            after_commit=True,
        )


def run_crawl(source: str, resume: bool = False):
    # an import cancelled while its job waited in the queue is gone
    if frappe.db.exists(SOURCE, source):
        SourceCrawl(frappe.get_doc(SOURCE, source), resume).run()


def sync_due_source():
    """Hourly job. One website at a time, as a crawl can hold a long worker for its whole time limit."""
    reset_stuck_sources()
    if frappe.db.exists(SOURCE, {"status": ("in", RUNNING)}):
        return
    name = longest_due_source()
    if name:
        source = frappe.get_doc(SOURCE, name)
        # one a limit stopped reads on, or its later pages would never be read
        is_stopped_by_hand = source.stopped_reason == "cancelled"
        source.start_crawl(resume=source.can_resume and not is_stopped_by_hand)


def reset_stuck_sources():
    running = frappe.get_all(SOURCE, filters={"status": ("in", RUNNING)}, pluck="name")
    for name in running:
        frappe.get_doc(SOURCE, name).reset_if_stuck()


def longest_due_source() -> str | None:
    source = frappe.qb.DocType(SOURCE)
    # a source that never synced counts from when it was added
    last_synced = IfNull(source.last_synced_on, source.creation)
    names = (
        frappe.qb.from_(source)
        .select(source.name)
        .where(
            Criterion.any(
                (source.auto_sync == every) & (last_synced <= days_ago(days))
                for every, days in SYNC_EVERY_DAYS.items()
            )
        )
        # a crawl touches its source, so one that failed waits a day and lets the others go first
        .where(source.modified <= days_ago(1))
        .orderby(last_synced)
        .limit(1)
        .run(pluck=True)
    )
    return names[0] if names else None


def days_ago(days: int):
    return add_to_date(now_datetime(), days=-days)

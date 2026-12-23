# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.realtime import get_doctype_room
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.background_jobs import get_job, is_job_enqueued

from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.sync import PAUSED_BY, ArticleImportSync
from helpdesk.article_import.urls import validate_source_url, website_key

RUNNING = ("Queued", "Syncing")
RESUMABLE = ("page_limit", *PAUSED_BY)
PROGRESS_EVENT = "helpdesk:article-import"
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
        self.validate_url()

    def on_trash(self):
        self.validate_not_running()
        self.delete_pages()
        self.clear_pause_request()

    def validate_url(self):
        if not self.has_value_changed("url"):
            return
        self.url = validate_source_url(self.url)
        self.validate_not_imported()

    def validate_not_imported(self):
        if set(self.names_for_url(self.url)) - {self.name}:
            frappe.throw(
                _("{0} is already imported. Sync it instead.").format(self.url)
            )

    @staticmethod
    def names_for_url(url: str) -> list[str]:
        article_imports = frappe.get_all(
            "HD Article Import", fields=["name", "url"], order_by="creation desc"
        )
        return [
            article_import.name
            for article_import in article_imports
            if website_key(article_import.url) == website_key(url)
        ]

    def validate_not_running(self):
        self.fail_if_stuck()
        if self.is_running:
            frappe.throw(_("Pause the sync before deleting this source."))

    def delete_pages(self):
        frappe.db.delete("HD Article Import Page", {"article_import": self.name})

    def clear_pause_request(self):
        frappe.cache.delete_value(self.pause_request_key)

    @property
    def is_running(self) -> bool:
        return self.status in RUNNING

    @property
    def is_in_use(self) -> bool:
        return self.is_running or bool(
            frappe.db.exists(
                "HD Article Import Page",
                {"article_import": self.name, "article": ("is", "set")},
            )
        )

    @property
    def pause_request_key(self) -> str:
        # In the cache, not the row: the sync writes the row, and a pause written there mid-batch fails its next update.
        return f"hd_article_import:pause_request:{self.name}"

    @property
    def is_pause_requested(self) -> bool:
        return bool(frappe.cache.get_value(self.pause_request_key, expires=True))

    @property
    def is_resumable(self) -> bool:
        return (
            self.status == "Stopped"
            and self.stopped_reason in RESUMABLE
            and self.page_limit > self.pages_crawled
        )

    @property
    def is_stopped_by_a_limit(self) -> bool:
        """The scheduled sync reads on from here, or the later pages would never be read. One paused by hand starts over."""
        return self.is_resumable and self.stopped_reason != "cancelled"

    @property
    def is_paused(self) -> bool:
        return self.status == "Stopped" and self.stopped_reason in PAUSED_BY

    @property
    def page_limit(self) -> int:
        return CrawlLimits.from_settings().max_pages

    @property
    def job_id(self) -> str:
        return f"hd_article_import::{self.name}"

    @property
    def job_timeout(self) -> int:
        return CrawlLimits.from_settings().job_timeout()

    def start_sync(self, resume: bool = False):
        self.lock_row()
        self.validate_can_start(resume)
        self.clear_pause_request()
        progress = ArticleImportSync(self, resume).get_starting_progress()
        self.update_status("Queued", stopped_reason=None, error=None, **progress)
        frappe.enqueue(
            "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.run_sync",
            article_import=self.name,
            resume=resume,
            queue="long",
            timeout=self.job_timeout,
            job_id=self.job_id,
            deduplicate=True,
            enqueue_after_commit=True,
        )

    def lock_row(self):
        """Holds the import until the commit, so a second start waits and then finds it queued."""
        self.flags.for_update = True
        self.reload()

    def validate_can_start(self, resume: bool):
        self.fail_if_stuck()
        if self.is_running:
            frappe.throw(_("This source is already being synced."))
        if resume and not self.is_resumable:
            frappe.throw(
                _("Only a sync that stopped with pages left to read can continue.")
            )

    def pause_sync(self):
        self.fail_if_stuck()
        if not self.is_running:
            return
        # no expiry: a job a worker took just now must still find it
        frappe.cache.set_value(self.pause_request_key, 1)
        if self.status == "Queued":
            self.remove_queued_job()
            self.finish("Stopped", "cancelled")

    def remove_queued_job(self):
        """Left in the queue, it keeps the next start out and runs in its place."""
        job = get_job(self.job_id)
        if job and job.is_queued:
            job.delete()

    def discard_unfinished_sync(self):
        """Throws away the pages a paused sync read and never drafted. An import that has nothing else goes with them."""
        if not self.is_paused:
            frappe.throw(_("Only a paused import can be cancelled."))
        frappe.db.delete(
            "HD Article Import Page",
            {"article_import": self.name, "imported_on": ("is", "not set")},
        )
        if self.is_in_use:
            self.update_status(
                "Completed",
                stopped_reason=None,
                pages_crawled=self.kept_page_count,
                pages_failed=0,
            )
        else:
            self.delete()

    def fail_if_stuck(self):
        if self.is_stuck:
            self.finish(
                "Failed", error=_("The sync stopped unexpectedly. Sync again to retry.")
            )

    @property
    def is_stuck(self) -> bool:
        # a sync gets its job only after the commit, so one queued just now has none yet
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
            values["pages_crawled"] = self.kept_page_count
        self.db_set(values)
        self.publish_progress()
        self.notify_update()

    @property
    def kept_page_count(self) -> int:
        return frappe.db.count(
            "HD Article Import Page",
            {"article_import": self.name, "status": ("!=", "Removed")},
        )

    def recount_pages(self):
        pages_failed = frappe.db.count(
            "HD Article Import Page", {"article_import": self.name, "status": "Failed"}
        )
        self.db_set(
            {"pages_crawled": self.kept_page_count, "pages_failed": pages_failed}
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
                "page_limit": self.page_limit,
                **{field: self.get(field) for field in PROGRESS_FIELDS},
                **details,
            },
            room=get_doctype_room(self.doctype),
            after_commit=True,
        )


def run_sync(article_import: str, resume: bool = False):
    # an import discarded while its job waited in the queue is gone
    if frappe.db.exists("HD Article Import", article_import):
        ArticleImportSync(
            frappe.get_doc("HD Article Import", article_import), resume
        ).run()

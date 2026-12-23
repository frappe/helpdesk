import frappe
from frappe.query_builder.functions import IfNull
from frappe.utils import add_days, now_datetime
from pypika.terms import Criterion

from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import RUNNING

SYNC_EVERY_DAYS = {"Daily": 1, "Weekly": 7}


def sync_due_import():
    """Hourly job. One import at a time, as a sync can hold a long worker for its whole time limit."""
    fail_stuck_imports()
    if frappe.db.exists("HD Article Import", {"status": ("in", RUNNING)}):
        return
    name = most_overdue_import()
    if name:
        article_import = frappe.get_doc("HD Article Import", name)
        article_import.start_sync(resume=article_import.is_stopped_by_a_limit)


def fail_stuck_imports():
    running = frappe.get_all(
        "HD Article Import", filters={"status": ("in", RUNNING)}, pluck="name"
    )
    for name in running:
        frappe.get_doc("HD Article Import", name).fail_if_stuck()


def most_overdue_import() -> str | None:
    article_import = frappe.qb.DocType("HD Article Import")
    # an import that never synced counts from when it was added
    last_synced = IfNull(article_import.last_synced_on, article_import.creation)
    now = now_datetime()
    names = (
        frappe.qb.from_(article_import)
        .select(article_import.name)
        .where(
            Criterion.any(
                (article_import.auto_sync == every)
                & (last_synced <= add_days(now, -days))
                for every, days in SYNC_EVERY_DAYS.items()
            )
        )
        # a sync touches its import, so one that failed waits a day and lets the others go first
        .where(article_import.modified <= add_days(now, -1))
        .orderby(last_synced)
        .limit(1)
        .run(pluck=True)
    )
    return names[0] if names else None

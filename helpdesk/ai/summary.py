"""Ticket summary: one HD Ticket Summary row per ticket and the Flow run that fills it."""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.flow.lib.session import ENDED
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk.ai.agents import SUMMARIZER, get_agents
from helpdesk.ai.ticket_text import restore, ticket_as_text
from helpdesk.extends.communication import is_whatsapp_ticket
from helpdesk.utils import get_doc_room, is_agent, publish_event

SUMMARY = "HD Ticket Summary"
TICKET = "HD Ticket"
# data is {"ticket_id", "state"}; viewers refetch get_summary for the text
EVENT = "helpdesk:ticket-summary"
STUCK_AFTER_MINUTES = 5
ON_COMPLETE = "helpdesk.ai.summary.on_complete"
# what a run read when it started; a run older than this was failed as stuck anyway
CONTEXT_TTL = 60 * 60
ROW_FIELDS = (
    "state",
    "summary",
    "generated_on",
    "emails_read",
    "last_email_read",
    "run",
)


@frappe.whitelist(methods=["POST"])
def summarize(ticket: str) -> dict:
    """The manual "Generate summary": starts a run unless one is pending."""
    check_access(ticket)
    if not is_enabled():
        frappe.throw(_("Ticket summary is turned off."))
    if is_whatsapp_ticket(ticket):
        frappe.throw(_("A WhatsApp ticket has no summary."))
    start(ticket)
    return get_summary(ticket)


@frappe.whitelist(methods=["POST"])
def get_summary(ticket: str) -> dict:
    """The ticket page's read. POST, since a stuck run found here is saved as Failed."""
    check_access(ticket)
    config = settings()
    data = {
        # the summary reads emails and comments, never the WhatsApp chat
        "enabled": bool(config.summary_enabled) and not is_whatsapp_ticket(ticket),
        "auto": bool(config.autogenerate_summary),
        "after": config.autogenerate_summary_after,
        "summary": None,
        "new_emails": 0,
    }
    # feature off hides everything but keeps the rows
    if not data["enabled"]:
        return data
    emails_read = 0
    if frappe.db.exists(SUMMARY, ticket):
        row = frappe.get_doc(SUMMARY, ticket)
        if row.state == "Generating":
            is_stuck(row)
        data["summary"] = {field: row.get(field) for field in ROW_FIELDS}
        if row.state == "Generating":
            # seconds until is_stuck fails it; the server counts, as the agent's clock can be off
            stuck_at = add_to_date(run_started(row), minutes=STUCK_AFTER_MINUTES)
            data["summary"]["stuck_in"] = max(
                (stuck_at - now_datetime()).total_seconds(), 0
            )
        # the 👍/👎 on the run on screen; a new run starts unrated
        run = row.run and frappe.db.get_value(
            "Flow Run", row.run, "feedback_rating", as_dict=True
        )
        data["summary"]["rating"] = run and run.feedback_rating
        # Flow deletes a run with its idle session; its summary shows no thumbs
        data["summary"]["can_rate"] = bool(run)
        emails_read = row.emails_read or 0
    data["new_emails"] = max(email_count(ticket) - emails_read, 0)
    return data


def check_access(ticket: str) -> None:
    # customers can read their ticket, but a summary holds internal comments
    if not is_agent():
        frappe.throw(_("Only agents can see ticket summaries."), frappe.PermissionError)
    frappe.has_permission(TICKET, "read", ticket, throw=True)


def settings() -> frappe._dict:
    return frappe.db.get_singles_dict("HD AI Settings", cast=True)


def is_enabled() -> bool:
    return bool(settings().summary_enabled)


def email_filters(ticket: str) -> dict:
    # customer and agent emails; internal comments are Comments and never count
    return {
        "reference_doctype": TICKET,
        "reference_name": ticket,
        "communication_type": "Communication",
    }


def email_count(ticket: str) -> int:
    return frappe.db.count("Communication", email_filters(ticket))


def start(ticket: str) -> bool:
    """Queue a run as Administrator; True when queued. Checks the feature,
    not the caller: triggers call it from any user's request."""
    if not is_enabled() or is_whatsapp_ticket(ticket):
        return False
    if frappe.db.exists(SUMMARY, ticket):
        row = frappe.get_doc(SUMMARY, ticket, for_update=True)
        if row.state == "Generating" and not is_stuck(row):
            # the pending run read the ticket before this trigger; on_complete re-runs
            frappe.cache.set_value(rerun_key(ticket), 1, expires_in_sec=CONTEXT_TTL)
            return False
    else:
        row = frappe.new_doc(SUMMARY)
        row.ticket = ticket
    row.state = "Generating"
    row.pending_run = None
    row.save(ignore_permissions=True)
    frappe.cache.delete_value(rerun_key(ticket))
    publish(ticket, "Generating")
    frappe.enqueue(
        "helpdesk.ai.summary.run_summary",
        queue="short",
        ticket=ticket,
        enqueue_after_commit=True,
    )
    return True


def run_summary(ticket: str) -> None:
    """Job. Administrator owns every run, so no customer or agent owns a Flow
    Session that holds the ticket's internal comments."""
    if not frappe.db.exists(SUMMARY, ticket):
        return
    row = frappe.get_doc(SUMMARY, ticket, for_update=True)
    if row.state != "Generating" or row.pending_run:
        return
    try:
        frappe.set_user("Administrator")  # nosemgrep: frappe-setuser
        context = {
            "emails_read": email_count(ticket),
            "last_email_read": frappe.db.get_value(
                "Communication",
                email_filters(ticket),
                "name",
                order_by="creation desc",
            ),
        }
        text, context["mapping"] = ticket_as_text(ticket)
        summarizer = next(a for a in get_agents() if a.name == SUMMARIZER)
        run = summarizer.run(text, on_complete=ON_COMPLETE)
    except Exception:
        # no rollback: new_session commits its Flow Session midway
        frappe.log_error(
            title="Ticket summary run did not start",
            reference_doctype=TICKET,
            reference_name=ticket,
        )
        fail(row)
        return
    frappe.cache.set_value(context_key(run.name), context, expires_in_sec=CONTEXT_TTL)
    # a run that ends before this commits is caught later by is_stuck
    row.pending_run = run.name
    row.save(ignore_permissions=True)


def on_complete(run) -> None:
    """Flow calls this as Administrator, the session owner, once the run ends."""
    context = frappe.cache.get_value(context_key(run.name))
    frappe.cache.delete_value(context_key(run.name))
    ticket = frappe.db.get_value(SUMMARY, {"pending_run": run.name}, "name")
    # no row: is_stuck gave up on this run, or the ticket is gone
    if not ticket:
        return
    row = frappe.get_doc(SUMMARY, ticket, for_update=True)
    if row.pending_run != run.name:
        return
    text = ""
    if context and run.status == "Completed":
        text = restore(run.output or "", context["mapping"]).strip()
    if not text:
        fail(row)
    else:
        row.update(
            {
                "summary": text,
                "last_email_read": context["last_email_read"],
                "emails_read": context["emails_read"],
                "generated_on": run.creation,
                "run": run.name,
                "pending_run": None,
                "state": "Ready",
            }
        )
        row.save(ignore_permissions=True)
        publish(ticket, "Ready")
    # a merged ticket keeps its summary; its merge note is an email of its own
    if frappe.db.get_value(TICKET, ticket, "is_merged"):
        return
    if frappe.cache.get_value(rerun_key(ticket)) or (
        context and enough_new_emails(ticket, context["emails_read"])
    ):
        start(ticket)


def enough_new_emails(ticket: str, emails_read: int) -> bool:
    """The "after N" trigger. Counts emails, not dates: merged-in emails keep old dates."""
    config = settings()
    if not config.autogenerate_summary:
        return False
    return email_count(ticket) - emails_read >= config.autogenerate_summary_after


def has_summary(ticket: str) -> bool:
    return bool(frappe.db.get_value(SUMMARY, ticket, "summary"))


def emails_read(ticket: str) -> int:
    return frappe.db.get_value(SUMMARY, ticket, "emails_read") or 0


def on_ticket_update(doc, method=None) -> None:
    """HD Ticket on_update. An email arrives here as flags.new_communication, also
    one redirected from a merged ticket, which a Communication hook would miss."""
    # a merged ticket keeps its summary and never runs again by itself
    if frappe.flags.summary_triggers_paused or doc.is_merged:
        return
    config = settings()
    if config.summary_enabled and should_run(doc, config):
        start(doc.name)


def should_run(doc, config) -> bool:
    before = doc.get_doc_before_save()
    was = before.status_category if before else doc.status_category
    if was != doc.status_category:
        if doc.status_category == "Resolved" and config.summary_on_resolve:
            # N is the "after N" setting; with that unticked every resolve runs
            return (
                not config.autogenerate_summary
                or has_summary(doc.name)
                or email_count(doc.name) >= config.autogenerate_summary_after
            )
        # reopened: the summary says resolved, so it re-runs whatever the count
        if was == "Resolved" and config.autogenerate_summary and has_summary(doc.name):
            return True
    return bool(doc.flags.new_communication) and enough_new_emails(
        doc.name, emails_read(doc.name)
    )


@contextmanager
def triggers_paused():
    """Merge and split copy or move many emails; each would fire a trigger."""
    frappe.flags.summary_triggers_paused = True
    try:
        yield
    finally:
        frappe.flags.summary_triggers_paused = False


def after_move(ticket: str) -> bool:
    """The one check after a merge or split; True when the ticket had a summary."""
    if not is_enabled():
        return False
    if has_summary(ticket):
        start(ticket)
        return True
    if enough_new_emails(ticket, emails_read(ticket)):
        start(ticket)
    return False


def after_split(ticket: str, new_ticket: str) -> None:
    # the moved emails left this ticket; else "after N" waits for them again
    if frappe.db.exists(SUMMARY, ticket):
        frappe.db.set_value(
            SUMMARY,
            ticket,
            "emails_read",
            min(emails_read(ticket), email_count(ticket)),
            update_modified=False,
        )
    # the new ticket's first summary, at any size, when the old one had a summary
    if after_move(ticket):
        start(new_ticket)
    else:
        after_move(new_ticket)


def is_stuck(row) -> bool:
    """True, and the row Failed, when its run will never call on_complete: the
    Flow Run is missing, ended, or older than the limit. Call only on a Generating row.
    """
    started = run_started(row)
    stuck = not started or started < add_to_date(
        now_datetime(), minutes=-STUCK_AFTER_MINUTES
    )
    if stuck:
        fail(row)
    return stuck


def run_started(row):
    """When the stuck clock of a Generating row starts: its Flow Run's creation, or
    the row's modified while the job is still queued. None when the run is missing or ended.
    """
    if not row.pending_run:
        return get_datetime(row.modified)
    run = frappe.db.get_value(
        "Flow Run", row.pending_run, ["status", "creation"], as_dict=True
    )
    if run and run.status not in ENDED:
        return get_datetime(run.creation)


def fail(row) -> None:
    """The old text stays on screen, with Try again."""
    row.pending_run = None
    row.state = "Failed"
    row.save(ignore_permissions=True)
    publish(row.ticket, "Failed")


def publish(ticket: str, state: str) -> None:
    # never the text: customers can join the ticket's room too
    publish_event(
        EVENT,
        room=get_doc_room(TICKET, ticket),
        data={"ticket_id": ticket, "state": state},
    )


def context_key(run: str) -> str:
    return f"helpdesk:summary-run:{run}"


def rerun_key(ticket: str) -> str:
    return f"helpdesk:summary-rerun:{ticket}"

"""Ticket summary: one HD Ticket Summary row per ticket and the Flow run that fills it."""

import frappe
from frappe.flow.lib.session import ENDED
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk.ai.agents import get_agents
from helpdesk.ai.summary.prompt import SUMMARIZER
from helpdesk.ai.ticket_input import restore, ticket_as_text
from helpdesk.extends.communication import is_whatsapp_ticket
from helpdesk.utils import get_doc_room, publish_event

SUMMARY = "HD Ticket Summary"
TICKET = "HD Ticket"
# data is {"ticket_id", "state"}; viewers refetch get_summary for the text
EVENT = "helpdesk:ticket-summary"
STUCK_AFTER_MINUTES = 5
ON_COMPLETE = "helpdesk.ai.summary.run.on_complete"
# what a run read when it started; a run older than this was failed as stuck anyway
CONTEXT_TTL = 60 * 60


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
        "helpdesk.ai.summary.run.run_summary",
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

"""What starts a ticket summary by itself: new emails, resolve, reopen, merge and split."""

from contextlib import contextmanager

import frappe

from helpdesk.ai.summary.run import (
    SUMMARY,
    email_count,
    enough_new_emails,
    is_enabled,
    settings,
    start,
)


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

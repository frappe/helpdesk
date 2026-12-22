"""👍/👎 on a ticket summary, stored on its Flow Run, and the Feedback tab's numbers."""

import frappe
from frappe import _
from frappe.flow.api.api import FEEDBACK_COMMENT_LIMIT
from frappe.query_builder.functions import Count
from frappe.utils import add_days, now_datetime

from helpdesk.ai import ai_user
from helpdesk.ai.agents import SUMMARIZER
from helpdesk.ai.summary import SUMMARY, check_access

REASONS = ("Wrong facts", "Missed something", "Too long", "Unclear")
REASONS_PREFIX = "Reasons: "
PERIODS = (7, 30, 90)


@frappe.whitelist(methods=["POST"])
def rate(ticket: str, run: str, rating: str) -> None:
    """The first rating locks it. Flow's submit_feedback refuses agents, since the
    Helpdesk AI user owns the run, and it would also write agent memory."""
    if rating not in ("Up", "Down"):
        frappe.throw(_("Rating must be Up or Down."))
    current = locked_run(ticket, run)
    if current.feedback_rating:
        frappe.throw(_("Feedback already given."))
    # update_modified=False: modified_by would store who rated
    frappe.db.set_value(
        "Flow Run", run, "feedback_rating", rating, update_modified=False
    )


@frappe.whitelist(methods=["POST"])
def add_reason(
    ticket: str, run: str, reasons: list[str] | None = None, note: str | None = None
) -> None:
    """Once, on a 👎 that has none. Stored as 'Reasons: A, B', then the note."""
    reasons = [r for r in REASONS if r in (reasons or [])]
    note = (note or "").strip()
    if not reasons and not note:
        frappe.throw(_("Pick a reason or write a note."))
    current = locked_run(ticket, run)
    if current.feedback_rating != "Down" or current.feedback_comment:
        frappe.throw(_("Feedback already given."))
    lines = [REASONS_PREFIX + ", ".join(reasons)] if reasons else []
    comment = "\n".join(lines + ([note] if note else []))
    if len(comment) > FEEDBACK_COMMENT_LIMIT:
        frappe.throw(
            _("Keep feedback under {0} characters.").format(FEEDBACK_COMMENT_LIMIT)
        )
    frappe.db.set_value(
        "Flow Run", run, "feedback_comment", comment, update_modified=False
    )


def locked_run(ticket: str, run: str) -> frappe._dict:
    check_access(ticket)
    # only the summary on screen; a run from another ticket or an older one is refused
    if not run or frappe.db.get_value(SUMMARY, ticket, "run") != run:
        frappe.throw(_("This summary changed. Reload the ticket to rate the new one."))
    # the row lock makes two agents' first clicks take turns
    current = frappe.db.get_value(
        "Flow Run",
        run,
        ["feedback_rating", "feedback_comment"],
        as_dict=True,
        for_update=True,
    )
    if not current:
        # Flow deleted the run with its idle session
        frappe.throw(_("This summary can no longer be rated."))
    return current


@frappe.whitelist(methods=["GET"])
def get_stats(days: int = 30) -> dict:
    """Counts only: no single ratings, tickets or agents leave this endpoint."""
    frappe.only_for("System Manager")
    if days not in PERIODS:
        frappe.throw(_("Pick 7, 30 or 90 days."))
    run = frappe.qb.DocType("Flow Run")
    session = frappe.qb.DocType("Flow Session")
    query = (
        frappe.qb.from_(run)
        .join(session)
        .on(run.session == session.name)
        .where(session.agent == SUMMARIZER)
        # the Helpdesk AI user owns ticket runs; evals and chats run as others
        .where(session.owner == ai_user())
        .where(run.status == "Completed")
        .where(run.creation >= add_days(now_datetime(), -days))
    )
    summaries = query.select(Count("*")).run()[0][0]
    # reads every rated run in the period; the Summarizer keeps runs 90 days
    rated = (
        query.select(run.feedback_rating, run.feedback_comment)
        .where(run.feedback_rating.isin(("Up", "Down")))
        .run(as_dict=True)
    )
    down = [r for r in rated if r.feedback_rating == "Down"]
    counts = dict.fromkeys(REASONS, 0)
    for r in down:
        first = (r.feedback_comment or "").split("\n", 1)[0]
        if first.startswith(REASONS_PREFIX):
            for reason in first[len(REASONS_PREFIX) :].split(", "):
                if reason in counts:
                    counts[reason] += 1
    return {
        "summaries": summaries,
        "rated": len(rated),
        "up": len(rated) - len(down),
        "down": len(down),
        "down_with_reason": sum(bool(r.feedback_comment) for r in down),
        "reasons": counts,
        "no_reason": sum(not r.feedback_comment for r in down),
    }

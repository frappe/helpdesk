"""Every whitelisted Ticket summary method: the ticket page, 👍/👎 and its settings."""

import frappe
from frappe import _
from frappe.flow.api.api import FEEDBACK_COMMENT_LIMIT
from frappe.query_builder.functions import Count
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk.ai.features import _only_system_manager
from helpdesk.ai.summary.prompt import RETENTION_DAYS, SUMMARIZER
from helpdesk.ai.summary.run import (
    STUCK_AFTER_MINUTES,
    SUMMARY,
    TICKET,
    email_count,
    is_enabled,
    is_stuck,
    run_started,
    settings,
    start,
)
from helpdesk.extends.communication import is_whatsapp_ticket
from helpdesk.utils import is_agent

ROW_FIELDS = (
    "state",
    "summary",
    "generated_on",
    "emails_read",
    "last_email_read",
    "run",
)
SUMMARY_FIELDS = (
    "summary_enabled",
    "autogenerate_summary",
    "autogenerate_summary_after",
    "summary_on_resolve",
)
REASONS = ("Wrong facts", "Missed something", "Too long", "Unclear")
REASONS_PREFIX = "Reasons: "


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


@frappe.whitelist(methods=["POST"])
def rate(ticket: str, run: str, rating: str) -> None:
    """The first rating locks it. Flow's submit_feedback refuses agents, since
    Administrator owns the run, and it would also write agent memory."""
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
def get_stats() -> dict:
    """Counts of the runs Flow still keeps. Counts only: no single ratings,
    tickets or agents leave this endpoint."""
    frappe.only_for("System Manager")
    run = frappe.qb.DocType("Flow Run")
    session = frappe.qb.DocType("Flow Session")
    query = (
        frappe.qb.from_(run)
        .join(session)
        .on(run.session == session.name)
        .where(session.agent == SUMMARIZER)
        # Administrator owns ticket runs; its own Summarizer chats count too
        .where(session.owner == "Administrator")
        .where(run.status == "Completed")
        .where(run.creation >= add_days(now_datetime(), -RETENTION_DAYS))
    )
    summaries = query.select(Count("*")).run()[0][0]
    # reads every rated run in the window; Flow keeps no older ones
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


@frappe.whitelist(methods=["GET"])
def get_summary_settings() -> dict:
    _only_system_manager()
    settings = frappe.get_doc("HD AI Settings")
    agent = frappe.db.get_value(
        "Flow Agent", SUMMARIZER, ["model", "additional_instructions"], as_dict=True
    )
    return {
        **{field: settings.get(field) for field in SUMMARY_FIELDS},
        "model": agent.model if agent else None,
        "instructions": (agent.additional_instructions if agent else None) or "",
    }


@frappe.whitelist(methods=["POST"])
def save_summary_settings(
    summary_enabled: bool,
    autogenerate_summary: bool,
    autogenerate_summary_after: int,
    summary_on_resolve: bool,
    model: str | None,
    instructions: str | None,
) -> dict:
    """Model and instructions live on the Summarizer Flow Agent, so Flow shows them too."""
    _only_system_manager()
    if not frappe.db.exists("Flow Agent", SUMMARIZER):
        frappe.throw(_("The Summarizer agent is missing. Run a migrate to add it."))
    # Flow checks the agent's link filters only in the form; a disabled model fails every run.
    # An unchanged model passes, so a model disabled later in Flow does not block other settings.
    if (
        model
        and model != frappe.db.get_value("Flow Agent", SUMMARIZER, "model")
        and not frappe.db.exists(
            "Flow Model", {"name": model, "enabled": 1, "embedding": 0}
        )
    ):
        frappe.throw(_("Pick an enabled chat model."))
    settings = frappe.get_doc("HD AI Settings")
    settings.update(
        {
            "summary_enabled": int(summary_enabled),
            "autogenerate_summary": int(autogenerate_summary),
            "autogenerate_summary_after": autogenerate_summary_after,
            "summary_on_resolve": int(summary_on_resolve),
        }
    )
    settings.save()
    agent = frappe.get_doc("Flow Agent", SUMMARIZER)
    agent.model = model or None
    agent.additional_instructions = (instructions or "").strip()
    agent.save()
    return get_summary_settings()

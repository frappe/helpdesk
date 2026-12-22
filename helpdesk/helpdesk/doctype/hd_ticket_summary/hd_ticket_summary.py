# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from pypika.terms import Criterion

from helpdesk.utils import is_admin, is_agent

TICKET = "HD Ticket"


class HDTicketSummary(Document):
    pass


def has_permission(
    doc: Document, ptype: str | None = None, user: str | None = None
) -> bool:
    """Agents only; a summary follows its ticket, so a team restriction hides both."""
    if not is_agent(user):
        return False
    return frappe.has_permission(TICKET, "read", doc.ticket, user=user)


def permission_query(
    user: str | None = None, doctype: str | None = None
) -> Criterion | None:
    user = user or frappe.session.user
    if is_admin(user):
        return None
    summary = frappe.qb.DocType("HD Ticket Summary")
    if not is_agent(user):
        return summary.name.isnull()
    tickets = frappe.get_list(TICKET, fields=["name"], user=user, run=False)
    return summary.ticket.isin(tickets)


def delete_with_ticket(doc: Document, method: str | None = None) -> None:
    # on_trash runs before Frappe checks links, so the ticket can still go
    frappe.delete_doc(
        "HD Ticket Summary", doc.name, ignore_permissions=True, ignore_missing=True
    )

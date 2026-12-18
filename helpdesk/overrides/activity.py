import frappe
from frappe import _
from frappe.desk.form import activity, load
from frappe.utils.user import is_website_user

from helpdesk.utils import is_agent

# Who else an email went to; a customer never sees it, so the response must not carry it.
RECIPIENT_FIELDS = ("to", "cc", "bcc")


@frappe.whitelist(allow_website_user=True)
def get_activity_timeline(
    doctype: str,
    name: str | int,
    visible_types: list[str | dict[str, list[str]]] | str | None = None,
) -> dict:
    """Desk's activity timeline for a document, minus email recipients for customers.
    On HD Ticket, non-agents get email rows without to, cc and bcc. Portal users get
    only a ticket's emails, as the portal's ticket page shows them."""
    if is_website_user():
        deny_other_doctypes_to_portal(doctype)
        visible_types = ["email"]
    result = activity.get_activity_timeline(doctype, name, visible_types)
    return strip_recipients(doctype, result)


@frappe.whitelist(allow_website_user=True)
def get_more_email_activities(doctype: str, name: str | int, start: int) -> dict:
    """Desk's email activities from `start`, without recipients for customers.
    On HD Ticket, non-agents get them without to, cc and bcc. Portal users get them
    only for a ticket."""
    if is_website_user():
        deny_other_doctypes_to_portal(doctype)
    result = activity.get_more_email_activities(doctype, name, start)
    return strip_recipients(doctype, result)


def deny_other_doctypes_to_portal(doctype: str) -> None:
    # Frappe keeps the timeline from Website Users; the portal shows it only on tickets.
    if doctype != "HD Ticket":
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def strip_recipients(doctype: str, result: dict) -> dict:
    if doctype != "HD Ticket" or is_agent():
        return result
    for row in result["activities"]:
        if row["type"] == "email":
            for field in RECIPIENT_FIELDS:
                row["data"].pop(field, None)
    return result


# The desk form loaders send docinfo (recipients, assignments, versions); customers have no desk form.
@frappe.whitelist()
def getdoc(doctype: str, name: str | int):
    """Desk's getdoc (document plus docinfo), refused on HD Ticket to non-agents."""
    deny_ticket_form_to_customers(doctype)
    return load.getdoc(doctype, name)


@frappe.whitelist(allow_website_user=True)
def getdoctype(doctype: str, with_parent: int | bool = False):
    """Desk's getdoctype: a doctype's meta, with its linked doctypes and scripts.
    Portal users asking for HD Ticket get only its own meta."""
    if doctype != "HD Ticket" or not is_website_user():
        return load.getdoctype(doctype, with_parent)
    frappe.response.docs.append(frappe.get_meta(doctype).as_dict(no_nulls=True))


@frappe.whitelist()
def get_docinfo(
    doc: str | dict | None = None,
    doctype: str | None = None,
    name: str | int | None = None,
):
    """Desk's docinfo for a document: versions, assignments, emails and more.
    Refused on HD Ticket to non-agents."""
    if isinstance(doc, dict):
        doctype = doctype or doc.get("doctype")
    deny_ticket_form_to_customers(doctype)
    return load.get_docinfo(doc, doctype, name)


@frappe.whitelist()
def get_communications(
    doctype: str, name: str | int, start: str | int = 0, limit: str | int = 20
):
    """Desk's communications for a document, `limit` of them from `start`.
    Refused on HD Ticket to non-agents."""
    deny_ticket_form_to_customers(doctype)
    return load.get_communications(doctype, name, start, limit)


def deny_ticket_form_to_customers(doctype: str | None) -> None:
    if doctype == "HD Ticket" and not is_agent():
        frappe.throw(_("Not permitted"), frappe.PermissionError)

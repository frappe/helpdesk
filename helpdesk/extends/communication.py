import frappe
from frappe import _
from frappe.core.doctype.communication import email
from frappe.model.document import Document
from frappe.utils import get_url, get_url_to_form

from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE


class HelpdeskCommunication:
    """Mixed into Communication through `extend_doctype_class`."""

    def get_inbound_notification(self) -> dict:
        """The email telling assignees about a customer's reply opens the ticket in
        Helpdesk, not its desk form."""
        notification = super().get_inbound_notification()
        if self.reference_doctype == "HD Ticket":
            notification["content"] = notification["content"].replace(
                get_url_to_form("HD Ticket", self.reference_name),
                get_url(f"/helpdesk/tickets/{self.reference_name}"),
            )
        return notification


@frappe.whitelist()
def make(**kwargs) -> dict:
    """The framework's email endpoint, refused for a WhatsApp ticket whatever the caller sets."""
    if kwargs.get("doctype") == "HD Ticket":
        refuse_whatsapp_ticket(kwargs.get("name"))
    return email.make(**kwargs)


def before_insert(doc: Document, method: str | None = None) -> None:
    """A WhatsApp ticket has no email thread, so only a Notification rule's email may land on it."""
    if doc.reference_doctype == "HD Ticket" and not is_notification(doc):
        refuse_whatsapp_ticket(doc.reference_name)


def refuse_whatsapp_ticket(ticket: str | None) -> None:
    if is_whatsapp_ticket(ticket):
        frappe.throw(_("Reply to this ticket on WhatsApp."))


def is_whatsapp_ticket(ticket: str | None) -> bool:
    return frappe.db.get_value("HD Ticket", ticket, "source") == WHATSAPP_SOURCE


def is_notification(doc: Document) -> bool:
    # caller controlled, so `make` above refuses it; Notification rules call _make
    return (
        doc.communication_type == "Automated Message" and doc.sent_or_received == "Sent"
    )

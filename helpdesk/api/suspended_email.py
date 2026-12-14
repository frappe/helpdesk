from email.utils import getaddresses

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.database.database import savepoint
from frappe.email.receive import InboundMail
from frappe.utils import cint
from frappe.utils.html_utils import sanitize_html

from helpdesk.helpdesk.utils.email import get_ticket_email_accounts
from helpdesk.overrides.email_account import is_blocked
from helpdesk.utils import agent_manager_only, agent_only, get_customers

LIST_FIELDS = ("name", "sender", "sender_full_name", "subject", "creation")
# what the list may filter and sort held mail by; anything else is refused
FILTER_FIELDS = ("sender", "subject")
SENDER_FIELDS = ("sender", "sender_full_name")
SORT_FIELDS = ("sender", "subject", "creation")
MAX_PAGE_LENGTH = 100


@frappe.whitelist()
@agent_only
def get_suspended_emails(
    filters: list | None = None,
    order_by: str = "creation desc",
    start: int = 0,
    page_length: int = 20,
) -> dict:
    """A page of held mail, narrowed by the list's filters and sorted, and how many match."""
    if order_by.split(" ")[0] not in SORT_FIELDS:
        frappe.throw(_("Held mail cannot be sorted by {0}").format(order_by))
    filters, or_filters = get_list_filters(frappe.parse_json(filters or "[]"))
    # get_all: agents read held mail of every ticket inbox, which Communication's own permission refuses
    rows = frappe.get_all(
        "Communication",
        filters=filters,
        or_filters=or_filters,
        fields=LIST_FIELDS,
        order_by=order_by,
        start=cint(start),
        page_length=min(cint(page_length), MAX_PAGE_LENGTH),
    )
    (count,) = frappe.get_all(
        "Communication",
        filters=filters,
        or_filters=or_filters,
        fields=[{"COUNT": "*", "as": "total"}],
    )
    return {"data": rows, "total_count": count.total}


@frappe.whitelist()
@agent_only
def get_suspended_email(name: str) -> dict:
    """A held mail as the agent reads it: safe content, file names and why it was held."""
    email = get_held_email(name)
    blocked = is_blocked(email.sender)
    return {
        "name": email.name,
        "sender": email.sender,
        "sender_full_name": email.sender_full_name,
        "subject": email.subject,
        "creation": email.creation,
        "to": [
            {"name": name, "email": address}
            for name, address in getaddresses([email.recipients or ""])
            if address
        ],
        "customer": get_sender_customer(email.sender),
        "blocked": blocked,
        "content": get_content(email),
        "attachments": [
            {"name": file.name, "file_name": file.file_name or _("Unnamed file")}
            for file in get_files(email)
        ],
        **get_hold_note(blocked),
    }


def recover_suspended_email(name: str) -> str:
    """Put a held mail on a ticket, without acknowledging it, and return the ticket."""
    # locked, so two agents cannot make two tickets from one mail
    email = get_held_email(name, for_update=True)
    ticket = get_answered_ticket(email) or create_ticket_from(email)
    email.update(
        {
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "email_status": "Open",
        }
    )
    email.save(ignore_permissions=True)
    return ticket


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def recover_suspended_emails(names: list[str]) -> dict[str, str]:
    """Recover each mail that can go on a ticket; map each recovered mail to its ticket."""
    tickets = {}
    for name in names:
        # one refusal is reported to the agent and must not undo the others
        with savepoint(catch=(frappe.ValidationError, frappe.PermissionError)):
            tickets[name] = recover_suspended_email(name)
    return tickets


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def delete_suspended_emails(names: list[str]) -> None:
    """Move held mail to Trash, where it stays so a server sending it again is ignored."""
    filters = {"name": ["in", names], **get_held_filters()}
    frappe.db.set_value("Communication", filters, "email_status", "Trash")


@frappe.whitelist()
@agent_manager_only
def get_blocked_senders() -> list[str]:
    # Email Rule is readable by System Managers only
    return frappe.get_all(
        "Email Rule", {"is_spam": 1}, pluck="email_id", order_by="creation desc"
    )


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def block_senders(addresses: list[str]) -> list[str]:
    """Block each address, and return them as stored."""
    addresses = {address.strip().lower() for address in addresses if address.strip()}
    if not addresses:
        frappe.throw(_("There is no sender address to block."))
    return [block(address) for address in sorted(addresses)]


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def unblock_sender(address: str) -> None:
    unblock(address)


def block(address: str) -> str:
    """Mark the address as spam in Email Rule, Frappe's list of blocked senders."""
    address = (address or "").strip().lower()
    if not address:
        frappe.throw(_("Enter an email address to block."))
    if rule := frappe.db.exists("Email Rule", {"email_id": address}):
        frappe.db.set_value("Email Rule", rule, "is_spam", 1)
        return address
    frappe.get_doc({"doctype": "Email Rule", "email_id": address, "is_spam": 1}).insert(
        ignore_permissions=True
    )
    return address


def unblock(address: str | None) -> None:
    if rule := frappe.db.exists("Email Rule", {"email_id": address or ""}):
        frappe.delete_doc("Email Rule", rule, ignore_permissions=True)


def get_held_filters() -> dict:
    """Held mail of the inboxes that open tickets."""
    return {
        "email_status": "Spam",
        "sent_or_received": "Received",
        "reference_name": ["is", "not set"],
        "email_account": ["in", get_ticket_email_accounts()],
    }


def get_list_filters(filters: list) -> tuple[dict, list]:
    """Held mail narrowed by the list's filters; a sender also matches by name."""
    held, either = get_held_filters(), []
    for field, operator, value in filters:
        if field not in FILTER_FIELDS or operator.upper() not in ("LIKE", "="):
            frappe.throw(_("Held mail cannot be filtered by {0}").format(field))
        if field == "sender":
            either = [[column, operator, value] for column in SENDER_FIELDS]
        else:
            held[field] = [operator, value]
    return held, either


def get_held_email(name: str, for_update: bool = False):
    # one query checks the mail is still held and locks it
    filters = {"name": name, **get_held_filters()}
    if not frappe.db.get_value("Communication", filters, for_update=for_update):
        frappe.throw(_("This email is no longer held."), frappe.DoesNotExistError)
    return frappe.get_doc("Communication", name)


def get_answered_ticket(email) -> str | None:
    """The ticket a held reply answers, if it answers one."""
    if not email.in_reply_to:
        return None
    parent = frappe.db.get_value(
        "Communication",
        email.in_reply_to,
        ["reference_doctype", "reference_name"],
        as_dict=True,
    )
    if parent and parent.reference_doctype == "HD Ticket":
        return parent.reference_name


def create_ticket_from(email) -> str:
    """A new ticket for a held mail, filled as the inbox fills one, with no acknowledgement."""
    if not email.sender:
        frappe.throw(_("This mail has no sender, so it cannot become a ticket."))
    fields = InboundMail.get_email_fields("HD Ticket")
    ticket = frappe.new_doc("HD Ticket")
    for field, value in (
        (fields.subject_field, (email.subject or "")[:140]),
        (fields.sender_field, email.sender),
        (fields.sender_name_field, email.sender_full_name),
        (fields.recipient_account_field, email.email_account),
    ):
        if field:
            ticket.set(field, value)
    ticket.flags.ignore_mandatory = True
    ticket.flags.skip_acknowledgement = True
    ticket.insert(ignore_permissions=True)
    return ticket.name


def get_hold_note(blocked: bool) -> dict:
    if blocked:
        return {
            "hold_title": _("Held from a blocked sender"),
            "hold_description": _(
                "The sender is blocked, so no ticket was created and no reply was sent."
            ),
        }
    return {
        "hold_title": _("Held as automated mail"),
        "hold_description": _(
            "A machine sent this, such as an alert or a delivery failure, so no ticket was created and no reply was sent."
        ),
    }


def get_sender_customer(address: str | None) -> str | None:
    if not address:
        return None
    contacts = frappe.get_all(
        "Contact Email",
        filters={"email_id": address, "parenttype": "Contact"},
        pluck="parent",
    )
    for contact in contacts:
        if customers := get_customers(contact=contact):
            return frappe.db.get_value("HD Customer", customers[0], "customer_name")


def get_files(email) -> list:
    return frappe.get_all(
        "File",
        {"attached_to_doctype": "Communication", "attached_to_name": email.name},
        ["name", "file_name"],
        order_by="creation asc",
    )


def get_content(email) -> str:
    """The mail's body as safe HTML, with nothing that loads, its images included."""
    content = email.content or ""
    if not BeautifulSoup(content, "html.parser").find():
        # plain text, which the inbox stored escaped
        return f'<div style="white-space: pre-wrap">{content}</div>'

    soup = BeautifulSoup(sanitize_html(content, always_sanitize=True), "html.parser")
    # an image keeps its alt text, so the agent still sees what it was
    for tag in soup.find_all(src=True):
        del tag["src"]
    return str(soup)

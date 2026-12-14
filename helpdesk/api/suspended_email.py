import mimetypes
from base64 import b64encode
from email.utils import getaddresses
from functools import reduce
from operator import or_ as operator_or
from urllib.parse import parse_qs, urlparse

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.database.database import savepoint
from frappe.email.receive import InboundMail
from frappe.query_builder import Order
from frappe.query_builder.functions import Count, IfNull
from frappe.utils import cint
from frappe.utils.html_utils import sanitize_html

from helpdesk.helpdesk.utils.email import get_ticket_email_accounts
from helpdesk.overrides.email_account import is_blocked
from helpdesk.utils import agent_manager_only, agent_only, get_customers

INLINE_IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
LIST_FIELDS = ("name", "sender", "sender_full_name", "subject", "creation")
# what the list may filter and sort held mail by; anything else is refused
FILTER_FIELDS = ("sender", "subject")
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
    Communication = frappe.qb.DocType("Communication")
    query = get_held_query(frappe.parse_json(filters or "[]"))
    if query is None:
        return {"data": [], "total_count": 0}
    field, order = parse_order_by(order_by)
    rows = (
        query.select(*(Communication[name] for name in LIST_FIELDS))
        .orderby(Communication[field], order=order)
        .offset(cint(start))
        .limit(min(cint(page_length), MAX_PAGE_LENGTH))
        .run(as_dict=True)
    )
    total = query.select(Count("*")).run()[0][0]
    return {"data": rows, "total_count": total}


@frappe.whitelist()
@agent_only
def get_suspended_email(name: str) -> dict:
    email = get_held_email(name)
    files = get_files(email)
    content, shown = get_content(email, files)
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
        "blocked": (blocked := is_blocked(email.sender)),
        "content": content,
        # names only: a held mail's files cannot be opened, only seen to be there
        "attachments": [
            {"name": file.name, "file_name": file.file_name or _("Unnamed file")}
            for file in files
            if file.name not in shown
        ],
        **get_hold_note(blocked),
    }


@frappe.whitelist(methods=["POST"])
@agent_manager_only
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
def block_senders(names: list[str]) -> list[str]:
    """Block the address behind each held mail, and return those addresses."""
    senders = get_senders(names)
    if not senders:
        frappe.throw(_("There is no sender address to block."))
    for sender in senders:
        block(sender)
    return senders


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def unblock_sender(name: str) -> str:
    """Unblock the address behind a held mail, and return that address."""
    sender = get_held_email(name).sender
    unblock(sender)
    return sender


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def delete_suspended_emails(names: list[str]) -> None:
    """Move held mail to Trash, where it stays so a server sending it again is ignored."""
    Communication = frappe.qb.DocType("Communication")
    query = get_held_query([])
    if not names or query is None:
        return
    held = (
        query.select(Communication.name)
        .where(Communication.name.isin(names))
        .run(pluck=True)
    )
    if held:
        frappe.db.set_value(
            "Communication", {"name": ("in", held)}, "email_status", "Trash"
        )


@frappe.whitelist()
@agent_manager_only
def get_blocked_senders() -> list[str]:
    # Email Rule is readable by System Managers only
    return frappe.get_all(
        "Email Rule", {"is_spam": 1}, pluck="email_id", order_by="creation desc"
    )


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def add_blocked_sender(address: str) -> str:
    return block(address)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def remove_blocked_sender(address: str) -> None:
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


def parse_order_by(order_by: str) -> tuple[str, Order]:
    """The field and direction of a list's `order_by`, such as "creation desc"."""
    field, _sep, direction = (order_by or "creation desc").strip().partition(" ")
    direction = direction.strip().lower() or "asc"
    if field not in SORT_FIELDS or direction not in ("asc", "desc"):
        frappe.throw(_("Held mail cannot be sorted by {0}").format(order_by))
    return field, Order.asc if direction == "asc" else Order.desc


def get_held_query(filters: list):
    """Held mail of the inboxes that open tickets, narrowed by the list's filters."""
    Communication = frappe.qb.DocType("Communication")
    accounts = get_ticket_email_accounts()
    if not accounts:
        return None
    query = (
        frappe.qb.from_(Communication)
        .where(Communication.email_status == "Spam")
        .where(Communication.sent_or_received == "Received")
        .where(IfNull(Communication.reference_name, "") == "")
        .where(Communication.email_account.isin(accounts))
    )
    for field, operator, value in filters:
        query = query.where(get_filter_condition(field, operator, value))
    return query


def get_filter_condition(field: str, operator: str, value):
    """One list filter as a condition; a sender also matches by name."""
    operator = operator.upper()
    if field not in FILTER_FIELDS or operator not in ("LIKE", "="):
        frappe.throw(_("Held mail cannot be filtered by {0}").format(field))
    Communication = frappe.qb.DocType("Communication")
    columns = [Communication[field]]
    if field == "sender":
        columns.append(Communication.sender_full_name)
    matches = [
        column.like(value) if operator == "LIKE" else column == value
        for column in columns
    ]
    return reduce(operator_or, matches)


def get_held_email(name: str, for_update: bool = False):
    Communication = frappe.qb.DocType("Communication")
    query = get_held_query([])
    held = query and query.select(Communication.name).where(Communication.name == name)
    if not (held and (held.for_update() if for_update else held).run()):
        frappe.throw(_("This email is no longer held."), frappe.DoesNotExistError)
    return frappe.get_doc("Communication", name)


def get_senders(names: list[str]) -> list[str]:
    Communication = frappe.qb.DocType("Communication")
    query = get_held_query([])
    if not names or query is None:
        return []
    return (
        query.select(Communication.sender)
        .distinct()
        .where(Communication.name.isin(names))
        .where(IfNull(Communication.sender, "") != "")
        .run(pluck=True)
    )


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
        ["name", "file_name", "file_url"],
        order_by="creation asc",
    )


def get_content(email, files: list) -> tuple[str, set[str]]:
    """The mail's body as safe HTML, and the names of the files shown inside it."""
    content = email.content or ""
    if not BeautifulSoup(content, "html.parser").find():
        # plain text, which the inbox stored escaped
        return f'<div style="white-space: pre-wrap">{content}</div>', set()

    soup = BeautifulSoup(sanitize_html(content, always_sanitize=True), "html.parser")
    by_name = {file.name: file for file in files}
    shown = set()
    for tag in soup.find_all(True):
        file = by_name.get(get_file_id(tag.get("src")))
        image = file and get_inline_image(file)
        if tag.name == "img" and image:
            tag["src"] = image
            shown.add(file.name)
        else:
            tag.attrs.pop("src", None)
    return str(soup), shown


def get_file_id(src) -> str | None:
    """The File the inbox linked an inline image to, as `?fid=` on its URL."""
    return parse_qs(urlparse(str(src or "")).query).get("fid", [None])[0]


def get_inline_image(file) -> str | None:
    """The image as a data URL: agents cannot load a held mail's private files."""
    content_type = mimetypes.guess_type(file.file_name or "")[0]
    if content_type not in INLINE_IMAGE_TYPES:
        return None
    content = frappe.get_doc("File", file.name).get_content()
    return f"data:{content_type};base64,{b64encode(content).decode()}"

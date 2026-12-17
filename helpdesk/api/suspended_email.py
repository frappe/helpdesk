import re

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.core.doctype.communication.communication import get_emails
from frappe.database.database import savepoint
from frappe.email.receive import InboundMail
from frappe.utils.html_utils import sanitize_html

from helpdesk.api.ticket import assign_ticket_to_agent
from helpdesk.helpdesk.utils.email import get_helpdesk_inboxes
from helpdesk.overrides.email_account import is_blocked
from helpdesk.utils import agent_manager_only, agent_only

SUSPENDED_EMAIL_LIST_FIELDS = (
    "name",
    "sender",
    "sender_full_name",
    "subject",
    "creation",
)
# what the list may filter and sort held mail by; anything else is refused
SUSPENDED_EMAIL_FILTER_FIELDS = ("sender", "subject", "held_as")
# the "Held as" filter's options
BLOCKED_SENDER = "Blocked sender"
MARKED_AS_SPAM = "Marked as spam"
AUTOMATED_MAIL = "Automated mail"
# the delivery status kept on mail an agent marked; received mail has no other use for it
SPAM_MARK = "Marked As Spam"
SENDER_FIELDS = ("sender", "sender_full_name")
SORT_FIELDS = ("sender", "subject", "creation")
# a semicolon inside brackets, as in url(a;b), ends no declaration
STYLE_DECLARATION = re.compile(r"(?:[^;(]|\([^)]*\)?)+")
# px widths over 300 can overflow the panel or a phone; smaller ones are icons and buttons
MAX_FIXED_WIDTH = 300
PIXEL_WIDTH = re.compile(
    r"(?<![\w-])(min-)?width\s*:\s*(\d+)(?:\.\d+)?px", re.IGNORECASE
)
COLOR_FUNCTION = re.compile(r"\b(?:rgb|hsl)a?\([^()]*\)", re.IGNORECASE)


@frappe.whitelist()
@agent_only
def get_suspended_emails(
    filters: list | None = None,
    order_by: str = "creation desc",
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
        fields=SUSPENDED_EMAIL_LIST_FIELDS,
        order_by=order_by,
        limit=page_length,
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
    marked_as_spam = email.delivery_status == SPAM_MARK
    return {
        "name": email.name,
        "sender": email.sender,
        "sender_full_name": email.sender_full_name,
        "subject": email.subject,
        "creation": email.creation,
        # "undisclosed-recipients:;" parses to a blank address
        "to": [address for address in get_emails([email.recipients]) if address],
        "cc": [address for address in get_emails([email.cc]) if address],
        "blocked": blocked,
        "marked_as_spam": marked_as_spam,
        **get_hold_note(blocked, marked_as_spam),
        "content": get_stripped_content(email),
        "attachments": [
            {
                "name": file.name,
                "file_name": file.file_name or _("Unnamed file"),
                "file_size": file.file_size,
            }
            for file in get_files(email)
        ],
    }


def recover_as_ticket(name: str) -> str:
    """Put a held mail on a ticket, without acknowledging it, and return the ticket."""
    # locked, so two agents cannot make two tickets from one mail
    email = get_held_email(name, for_update=True)
    ticket = get_existing_ticket(email)
    if not ticket:
        ticket = create_ticket_from_suspended_email(email)
        # whoever recovers a mail takes the ticket it starts
        if frappe.db.exists("HD Agent", frappe.session.user):
            assign_ticket_to_agent(ticket)
    email.update(
        {
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "email_status": "Open",
            "delivery_status": "",
        }
    )
    # as when it was received: To and Cc may hold text that is no address
    email.flags.in_receive = True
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
            tickets[name] = recover_as_ticket(name)
    return tickets


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def delete_suspended_emails(names: list[str]) -> None:
    """Move held mail to Trash, where it stays so a server sending it again is ignored."""
    filters = {"name": ["in", names], **get_held_filters()}
    frappe.db.set_value("Communication", filters, "email_status", "Trash")


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def mark_ticket_as_spam(ticket: str, block_sender: bool = False) -> None:
    """Hold a ticket's mail in Suspended emails again, delete the ticket, and maybe block its sender."""
    # locked, so a reply cannot land on the ticket while it goes
    sender = frappe.db.get_value("HD Ticket", ticket, "raised_by", for_update=True)
    if sender is None:
        frappe.throw(_("This ticket no longer exists."), frappe.DoesNotExistError)
    on_ticket = {"reference_doctype": "HD Ticket", "reference_name": ticket}
    # only what an inbox received can be held
    received = {
        **on_ticket,
        "sent_or_received": "Received",
        "email_account": ["in", get_helpdesk_inboxes()],
    }
    if not frappe.db.exists("Communication", received):
        frappe.throw(_("This ticket has no received emails to mark as spam."))
    frappe.db.set_value(
        "Communication",
        received,
        {"email_status": "Spam", "delivery_status": SPAM_MARK},
    )
    # frappe unlinks the rest in a job; until then a new ticket given this number would show them
    frappe.db.set_value(
        "Communication", on_ticket, {"reference_doctype": None, "reference_name": None}
    )
    # checks the manager may delete it; a refusal undoes the changes above
    frappe.delete_doc("HD Ticket", ticket, force=True)
    if block_sender:
        block(sender)


@frappe.whitelist()
@agent_manager_only
def get_blocked_senders() -> list[str]:
    # Email Rule is readable by System Managers only
    return frappe.get_all(
        "Email Rule", {"is_spam": 1}, pluck="email_id", order_by="creation desc"
    )


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def block(address: str) -> str:
    """Mark the address as spam in Email Rule, Frappe's blocked senders; return it as stored."""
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


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def unblock(address: str | None) -> None:
    address = (address or "").strip().lower()
    if address and (rule := frappe.db.exists("Email Rule", {"email_id": address})):
        frappe.delete_doc("Email Rule", rule, ignore_permissions=True)


def get_held_filters() -> dict:
    """Held mail of the inboxes that open tickets."""
    return {
        "email_status": "Spam",
        "sent_or_received": "Received",
        "reference_name": ["is", "not set"],
        "email_account": ["in", get_helpdesk_inboxes()],
    }


def get_list_filters(filters: list) -> tuple[dict, list]:
    """Held mail narrowed by the list's filters; a sender also matches by name."""
    held, either = get_held_filters(), []
    for field, operator, value in filters:
        if field not in SUSPENDED_EMAIL_FILTER_FIELDS or operator.upper() not in (
            "LIKE",
            "=",
        ):
            frappe.throw(_("Held mail cannot be filtered by {0}").format(field))
        if field == "sender":
            either = [[column, operator, value] for column in SENDER_FIELDS]
        elif field == "held_as":
            held.update(get_held_as_filters(value))
        else:
            held[field] = [operator, value]
    return held, either


def get_held_as_filters(held_as: str) -> dict:
    """The same order as the panel: a block first, then an agent's mark, else a machine."""
    blocked = frappe.get_all("Email Rule", {"is_spam": 1}, pluck="email_id")
    if held_as == BLOCKED_SENDER:
        return {"sender": ["in", blocked]}
    if held_as not in (MARKED_AS_SPAM, AUTOMATED_MAIL):
        frappe.throw(_("Held mail cannot be filtered as {0}").format(held_as))
    operator = "=" if held_as == MARKED_AS_SPAM else "!="
    return {
        "delivery_status": [operator, SPAM_MARK],
        "sender": ["not in", blocked],
    }


def get_held_email(name: str, for_update: bool = False):
    # one query checks the mail is still held and locks it
    filters = {"name": name, **get_held_filters()}
    if not frappe.db.get_value("Communication", filters, for_update=for_update):
        frappe.throw(_("This email is no longer held."), frappe.DoesNotExistError)
    return frappe.get_doc("Communication", name)


def get_existing_ticket(email) -> str | None:
    """find the source of an already existing ticket to which the recovered mail will be appended to"""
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


def get_hold_note(blocked: bool, marked_as_spam: bool) -> dict:
    if blocked:
        return {
            "hold_title": _("Held from a blocked sender"),
            "hold_description": _(
                "The sender is blocked, so no ticket was created and no reply was sent. Images and attachments are blocked."
            ),
        }
    if marked_as_spam:
        return {
            "hold_title": _("Marked as spam"),
            "hold_description": _(
                "An agent marked this as spam, so its ticket was deleted. Images and attachments are blocked."
            ),
        }
    return {
        "hold_title": _("Held as automated mail"),
        "hold_description": _(
            "A machine sent this, such as an alert or a delivery failure, so no ticket was created and no reply was sent. Images and attachments are blocked."
        ),
    }


def create_ticket_from_suspended_email(email) -> str:
    """Create a ticket from a suspended email, without sending the sender an acknowledgement."""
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
    # the sender may be a bot or a no-reply address, so do not answer it automatically
    ticket.flags.skip_acknowledgement = True
    ticket.insert(ignore_permissions=True)
    return ticket.name


def get_files(email) -> list:
    return frappe.get_all(
        "File",
        {"attached_to_doctype": "Communication", "attached_to_name": email.name},
        ["name", "file_name", "file_size"],
        order_by="creation asc",
    )


def get_stripped_content(email) -> str:
    """stripped content for suspended emails recieved from communication into plaintext"""
    soup = BeautifulSoup(
        sanitize_html(email.content or "", always_sanitize=True), "html.parser"
    )
    # an image keeps its alt text, so the agent still sees what it was
    for tag in soup.find_all(True):
        for attribute in ("src", "background", "poster"):
            tag.attrs.pop(attribute, None)
        if "style" in tag.attrs:
            tag["style"] = get_safe_style(tag["style"])
        fit_to_panel(tag)
    return str(soup)


def fit_to_panel(tag) -> None:
    """Let wide fixed-width boxes shrink, and hide the lines the page rules between table rows."""
    if tag.name in ("table", "td", "th", "div"):
        if tag.get("width", "").isdecimal():
            # as a style it can shrink; the mail's own style still wins
            tag["style"] = f"width:{tag.attrs.pop('width')}px;{tag.get('style', '')}"
        if "style" in tag.attrs:
            tag["style"] = PIXEL_WIDTH.sub(
                lambda width: get_fluid_width(tag.name, width), tag["style"]
            )
    elif tag.name == "tr" and is_layout_table(tag.find_parent("table")):
        tag["style"] = f"border-width:0;{tag.get('style', '')}"


def get_fluid_width(tag_name: str, width: re.Match) -> str:
    is_minimum, pixels = width.groups()
    if int(pixels) <= MAX_FIXED_WIDTH:
        return width.group()
    if is_minimum:
        return "min-width:0"
    # a cell takes what its table gives it
    return "width:auto" if tag_name in ("td", "th") else f"width:min(100%, {pixels}px)"


def is_layout_table(table) -> bool:
    """Mail is laid out with nested or unpadded tables; a plain table holds data."""
    return bool(
        table
        and (table.has_attr("cellpadding") or table.find_parent("table") or table.table)
    )


def get_safe_style(style: str) -> str:
    """The style without url(), image-set() and the like, which load files; colors stay."""
    return ";".join(
        declaration
        for declaration in STYLE_DECLARATION.findall(style)
        if "(" not in COLOR_FUNCTION.sub("", declaration)
    )

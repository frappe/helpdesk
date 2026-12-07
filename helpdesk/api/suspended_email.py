from base64 import b64encode
from email.message import EmailMessage

import frappe
from frappe import _
from frappe.database.database import savepoint
from frappe.email.receive import SentEmailInInboxError
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Count
from frappe.utils import add_days, escape_html, nowdate
from frappe.utils.html_utils import sanitize_html

from helpdesk.extends.unhandled_email import get_addresses, parse_mail
from helpdesk.helpdesk.doctype.hd_blocked_sender.hd_blocked_sender import is_blocked
from helpdesk.overrides.email_account import (
    AUTO_SUBMITTED_PREFIX,
    BLOCKED_SENDER,
    BOUNCE_REASONS,
    X_AUTO_GENERATED,
    CustomInboundMail,
)
from helpdesk.utils import agent_only, get_customers

UnhandledEmail = frappe.qb.DocType("Unhandled Email")
RECEIVED_WITHIN_DAYS = {"today": 0, "week": 7, "month": 30}
INLINE_IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
REMOVED = "removed by an agent"


@frappe.whitelist()
@agent_only
def get_suspended_emails(
    sender: str = "",
    subject: str = "",
    held_as: str = "",
    received: str = "",
    page_length: int = 20,
    name: str = "",
) -> dict:
    query = frappe.qb.from_(UnhandledEmail).where(is_held(held_as))
    if name:
        query = query.where(UnhandledEmail.name == name)
    if sender := sender.strip():
        query = query.where(
            UnhandledEmail.sender.like(f"%{sender}%")
            | UnhandledEmail.sender_full_name.like(f"%{sender}%")
        )
    if subject := subject.strip():
        query = query.where(UnhandledEmail.subject.like(f"%{subject}%"))
    if received in RECEIVED_WITHIN_DAYS:
        since = add_days(nowdate(), -RECEIVED_WITHIN_DAYS[received])
        query = query.where(UnhandledEmail.creation >= since)

    data = (
        query.select(
            UnhandledEmail.name,
            UnhandledEmail.sender,
            UnhandledEmail.sender_full_name,
            UnhandledEmail.subject,
            UnhandledEmail.creation,
        )
        .orderby(UnhandledEmail.creation, order=frappe.qb.desc)
        .limit(page_length)
        .run(as_dict=True)
    )
    return {"data": data, "total_count": query.select(Count("*")).run()[0][0]}


@frappe.whitelist()
@agent_only
def get_suspended_email(name: str) -> dict:
    email = get_held_email(name)
    msg = parse_mail(email.raw)
    content, inline = get_content(msg)
    return {
        "name": email.name,
        "sender": email.sender,
        "sender_full_name": email.sender_full_name,
        "subject": email.subject,
        "creation": email.creation,
        "to": get_addresses(msg, "To"),
        "customer": get_sender_customer(email.sender),
        "blocked": is_blocked(email.sender),
        "content": content,
        "attachments": get_attachments(msg, inline),
        **get_hold_note(email.reason),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def recover_suspended_email(name: str) -> str:
    """Turn a held mail into a ticket, without acknowledging it, and return the ticket."""
    # locked, so two agents cannot make two tickets from one mail
    email = get_held_email(name, for_update=True)
    ticket = create_ticket_from(email)
    remove_held_email(email)
    return ticket


@frappe.whitelist(methods=["POST"])
@agent_only
def recover_suspended_emails(names: list[str]) -> dict[str, str]:
    """Recover each mail that can become a ticket; map each recovered mail to its ticket."""
    tickets = {}
    for name in names:
        # one refusal is reported to the agent and must not undo the others
        with savepoint(catch=(frappe.ValidationError, frappe.PermissionError)):
            tickets[name] = recover_suspended_email(name)
    return tickets


@frappe.whitelist(methods=["POST"])
@agent_only
def block_senders(names: list[str]) -> list[str]:
    """Block the exact address behind each held mail, and return those addresses."""
    senders = get_senders(names)
    if not senders:
        frappe.throw(_("There is no sender address to block."))
    for sender in senders:
        if not frappe.db.exists("HD Blocked Sender", sender):
            # agents block from a held mail; only admins edit the list itself
            frappe.get_doc({"doctype": "HD Blocked Sender", "sender": sender}).insert(
                ignore_permissions=True
            )
    return senders


@frappe.whitelist(methods=["POST"])
@agent_only
def delete_suspended_emails(names: list[str]) -> None:
    if not names:
        return
    found = frappe.qb.from_(UnhandledEmail).where(
        UnhandledEmail.name.isin(names) & (UnhandledEmail.reason != REMOVED)
    )
    held = (
        found.where(is_held())
        .select(
            UnhandledEmail.name,
            UnhandledEmail.email_account,
            UnhandledEmail.message_id,
        )
        .run(as_dict=True)
    )
    if len(held) != found.select(Count("*")).run()[0][0]:
        frappe.throw(_("Only held emails can be deleted."), frappe.PermissionError)
    for email in held:
        remove_held_email(email)


def is_held(held_as: str = "") -> Criterion:
    """Held machine mail; parse failures share the doctype and are left out."""
    automated = (
        UnhandledEmail.reason == X_AUTO_GENERATED
    ) | UnhandledEmail.reason.like(f"{AUTO_SUBMITTED_PREFIX}%")
    bounce = UnhandledEmail.reason.isin(BOUNCE_REASONS)
    blocked = UnhandledEmail.reason == BLOCKED_SENDER
    kinds = {"automated": automated, "bounce": bounce, "blocked": blocked}
    return kinds.get(held_as, automated | bounce | blocked)


def get_senders(names: list[str]) -> list[str]:
    if not names:
        return []
    return (
        frappe.qb.from_(UnhandledEmail)
        .select(UnhandledEmail.sender)
        .distinct()
        .where(
            UnhandledEmail.name.isin(names) & (UnhandledEmail.sender != "") & is_held()
        )
        .run(pluck=True)
    )


def get_held_email(name: str, for_update: bool = False) -> dict:
    query = (
        frappe.qb.from_(UnhandledEmail)
        .select("*")
        .where((UnhandledEmail.name == name) & is_held())
    )
    rows = (query.for_update() if for_update else query).run(as_dict=True)
    if not rows:
        frappe.throw(_("This email is no longer held."), frappe.DoesNotExistError)
    return rows[0]


def create_ticket_from(email: dict) -> str:
    """Process a held mail as the inbox would have, had it not been held."""
    if not (
        email.email_account
        and frappe.db.exists("Email Account", email.email_account)
    ):
        frappe.throw(_("The email account that received this mail no longer exists."))
    account = frappe.get_doc("Email Account", email.email_account)
    # IMAP appends per folder, which is not recorded; other accounts per account
    if not account.use_imap:
        account.append_to = "HD Ticket"
    mail = CustomInboundMail(email.raw.encode(), account, append_to="HD Ticket")
    if not mail.from_email:
        frappe.throw(_("This mail has no sender, so it cannot become a ticket."))

    frappe.flags.skip_ticket_acknowledgement = True
    try:
        communication = mail.process()
    except SentEmailInInboxError:
        frappe.throw(_("This mail was sent from your own inbox."))
    finally:
        frappe.flags.skip_ticket_acknowledgement = False

    if communication.reference_doctype != "HD Ticket":
        frappe.throw(_("This mail is a reply to something other than a ticket."))
    return communication.reference_name


def remove_held_email(email: dict) -> None:
    if not is_fetched_again(email):
        frappe.delete_doc(
            "Unhandled Email",
            email.name,
            ignore_permissions=True,
            delete_permanently=True,
        )
        return
    # an empty marker, so the next pull does not hold the same mail again
    blank = dict.fromkeys(("raw", "sender", "sender_full_name", "subject"), "")
    frappe.db.set_value("Unhandled Email", email.name, {**blank, "reason": REMOVED})


def is_fetched_again(email: dict) -> bool:
    """IMAP "ALL" sync pulls held mail again; see CustomEmailAccount.is_parked."""
    return bool(
        email.message_id
        and frappe.db.exists(
            "Email Account",
            {"name": email.email_account, "use_imap": 1, "email_sync_option": "ALL"},
        )
    )


def get_hold_note(reason: str) -> dict:
    if reason == BLOCKED_SENDER:
        return {
            "hold_title": _("Held from a blocked sender"),
            "hold_description": _(
                "The sender was blocked when this arrived, so no ticket was created and no reply was sent."
            ),
        }
    if reason in BOUNCE_REASONS:
        return {
            "hold_title": _("Held as a delivery failure"),
            "hold_description": _(
                "A mail server returned this as undelivered, so no ticket was created and no reply was sent."
            ),
        }
    return {
        "hold_title": _("Held as automated mail"),
        "hold_description": _(
            "The sender marked it as machine-generated, so no ticket was created and no reply was sent."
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


def get_content(msg: EmailMessage) -> tuple[str, list[EmailMessage]]:
    """The mail's body as safe HTML, and the parts shown inside it."""
    body = msg.get_body(preferencelist=("html", "plain"))
    if not body:
        return "", []

    text = get_text(body)
    if body.get_content_subtype() == "plain":
        content = f'<div style="white-space: pre-wrap">{escape_html(text)}</div>'
        return content, [body]

    content = sanitize_html(text, always_sanitize=True)
    inline = [body]
    # after sanitizing, which drops data: URLs
    for part in msg.walk():
        source = f'"cid:{str(part.get("Content-ID", "")).strip("<> ")}"'
        if part.get_content_type() in INLINE_IMAGE_TYPES and source in content:
            data = b64encode(part.get_payload(decode=True)).decode()
            content = content.replace(
                source, f'"data:{part.get_content_type()};base64,{data}"'
            )
            inline.append(part)
    return content, inline


def get_text(part: EmailMessage) -> str:
    try:
        return part.get_content()
    except LookupError:
        # a charset Python does not know
        return part.get_payload(decode=True).decode(errors="replace")


def get_attachments(msg: EmailMessage, inline: list[EmailMessage]) -> list[dict]:
    return [
        {
            "file_name": part.get_filename() or _("Unnamed file"),
            "file_size": get_size(part),
        }
        for part in msg.walk()
        if part.get_content_maintype() != "multipart"
        and part not in inline
        and (part.get_filename() or part.get_content_maintype() == "image")
    ]


def get_size(part: EmailMessage) -> int:
    # an attached email holds a message, not bytes
    if part.is_multipart():
        return sum(len(message.as_bytes()) for message in part.get_payload())
    return len(part.get_payload(decode=True) or b"")

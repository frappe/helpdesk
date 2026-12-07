from email import message_from_bytes, policy
from email.message import EmailMessage

import frappe


def before_insert(doc, method=None):
    # holding the mail matters more than indexing it
    try:
        doc.update(get_header_fields(doc.raw))
    except Exception:
        frappe.log_error(title="Could not read the headers of a held email")


def parse_mail(raw: str | None) -> EmailMessage:
    # parsed from bytes, as the str parser garbles 8-bit UTF-8 bodies
    return message_from_bytes((raw or "").encode(), policy=policy.default)


def get_header_fields(raw: str | None) -> dict:
    msg = parse_mail(raw)
    # mailing lists rewrite From and keep the sender in X-Original-From
    senders = get_addresses(msg, "X-Original-From") or get_addresses(msg, "From")
    sender = senders[0] if senders else {"name": "", "email": ""}
    return {
        "sender": sender["email"].lower(),
        "sender_full_name": sender["name"],
        "subject": get_header(msg, "Subject").strip(),
    }


def get_header(msg: EmailMessage, name: str) -> str:
    try:
        return str(msg.get(name) or "")
    except Exception:
        # the header parser raises on some malformed mail
        return ""


def get_addresses(msg: EmailMessage, header: str) -> list[dict]:
    try:
        addresses = msg[header].addresses if msg[header] else ()
    except Exception:
        return []
    return [
        {"name": address.display_name, "email": address.addr_spec}
        for address in addresses
        if address.addr_spec not in ("", "<>")
    ]

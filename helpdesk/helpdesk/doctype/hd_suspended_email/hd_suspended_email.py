# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

import frappe
from frappe import _
from frappe.model.document import Document

# the reasons mail is held under
X_AUTO_GENERATED = "X-Auto-Generated"
AUTO_SUBMITTED_PREFIX = "Auto-Submitted: "
DELIVERY_REPORT = "delivery status notification"
NULL_RETURN_PATH = "null return-path"
BOUNCE_REASONS = (DELIVERY_REPORT, NULL_RETURN_PATH)
BLOCKED_SENDER = "blocked sender"

# what agents filter held mail by
AUTOMATED = "Automated mail"
DELIVERY_FAILURE = "Delivery failure"
BLOCKED = "Blocked sender"

HELD = "Held"
DELETED = "Deleted"


class HDSuspendedEmail(Document):
    """Mail kept out of tickets for agents to review. Pass its bytes in `flags.raw`."""

    def before_insert(self):
        self.set_header_fields()
        self.set_held_as()

    def after_insert(self):
        self.save_raw_email()

    def set_header_fields(self):
        # holding the mail matters more than indexing it
        try:
            self.update(get_header_fields(self.flags.raw))
        except Exception:
            frappe.log_error(title="Could not read the headers of a held email")

    def set_held_as(self):
        self.held_as = get_held_as(self.reason)

    def save_raw_email(self):
        """The message as it arrived, byte for byte, so recovery loses nothing."""
        file = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": "message.eml",
                "is_private": 1,
                "content": self.flags.raw,
                "attached_to_doctype": self.doctype,
                "attached_to_name": self.name,
                "attached_to_field": "raw_email",
            }
        )
        file.flags.skip_file_size_check = True
        file.insert(ignore_permissions=True)
        self.db_set("raw_email", file.file_url)

    def get_raw_email(self) -> bytes:
        # File.get_content decodes text, which would change the bytes
        file = frappe.get_doc(
            "File",
            {
                "file_url": self.raw_email,
                "attached_to_doctype": self.doctype,
                "attached_to_name": self.name,
            },
        )
        return Path(file.get_full_path()).read_bytes()

    def discard(self):
        """Delete the mail; keep an empty placeholder where the server will send it again."""
        if not self.is_fetched_again:
            frappe.delete_doc(
                self.doctype,
                self.name,
                ignore_permissions=True,
                delete_permanently=True,
            )
            return
        files = frappe.get_all(
            "File",
            {"attached_to_doctype": self.doctype, "attached_to_name": self.name},
            pluck="name",
        )
        # first, as a File still set in an Attach field cannot be deleted
        cleared = dict.fromkeys(
            ("sender", "sender_full_name", "sender_search", "subject", "raw_email"),
            "",
        )
        self.db_set({**cleared, "status": DELETED})
        for file in files:
            frappe.delete_doc(
                "File", file, ignore_permissions=True, delete_permanently=True
            )

    @property
    def is_fetched_again(self) -> bool:
        """IMAP "ALL" sync pulls held mail again; see CustomEmailAccount.is_parked."""
        return bool(
            self.message_id
            and frappe.db.exists(
                "Email Account",
                {"name": self.email_account, "use_imap": 1, "email_sync_option": "ALL"},
            )
        )

    @staticmethod
    def default_list_data():
        columns = [
            {"label": "Sender", "key": "sender", "type": "Data", "width": "9rem"},
            {"label": "Subject", "key": "subject", "type": "Data", "width": "14rem"},
            {"label": "Held As", "key": "held_as", "type": "Select", "width": "8rem"},
            {
                "label": "Received",
                "key": "creation",
                "type": "Datetime",
                "width": "7.5rem",
            },
        ]
        rows = ["name", "sender", "sender_full_name", "subject", "held_as", "creation"]
        return {"columns": columns, "rows": rows}

    @staticmethod
    def list_fields() -> list[dict]:
        """What the list filters, sorts and shows; the rest is mail internals."""
        meta = frappe.get_meta("HD Suspended Email")
        fields = [
            meta.get_field(fieldname).as_dict()
            for fieldname in ("sender_full_name", "sender", "subject", "held_as")
        ]
        for field in fields:
            field.label = _(field.label)
        received = {
            "fieldname": "creation",
            "fieldtype": "Datetime",
            "label": _("Received"),
        }
        return [*fields, received]


def get_held_as(reason: str | None) -> str:
    reason = reason or ""
    if reason == X_AUTO_GENERATED or reason.startswith(AUTO_SUBMITTED_PREFIX):
        return AUTOMATED
    if reason in BOUNCE_REASONS:
        return DELIVERY_FAILURE
    return BLOCKED if reason == BLOCKED_SENDER else ""


# deleted placeholders hold nothing to read
def permission_query(user: str | None = None) -> str:
    return f"`tabHD Suspended Email`.`status` = '{HELD}'"


def parse_mail(raw: bytes | None) -> EmailMessage:
    return message_from_bytes(raw or b"", policy=policy.default)


def get_header_fields(raw: bytes | None) -> dict:
    msg = parse_mail(raw)
    senders = get_addresses(msg, "From")
    sender = senders[0] if senders else {"name": "", "email": ""}
    fields = {
        "sender": sender["email"].lower(),
        "sender_full_name": sender["name"],
        "subject": get_header(msg, "Subject").strip(),
        "sender_search": f"{sender['name']} {sender['email']}".strip(),
    }
    # raw 8-bit headers parse to surrogates, which the database refuses
    return {
        field: value.encode("utf-8", "replace").decode()
        for field, value in fields.items()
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

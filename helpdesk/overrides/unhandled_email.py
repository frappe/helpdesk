import frappe
from frappe import _
from frappe.email.doctype.unhandled_email.unhandled_email import UnhandledEmail

from helpdesk.extends.unhandled_email import get_header_fields
from helpdesk.overrides.email_account import (
    AUTO_SUBMITTED_PREFIX,
    BLOCKED_SENDER,
    BOUNCE_REASONS,
    X_AUTO_GENERATED,
)
from helpdesk.utils import is_agent

# the kinds of held mail; a parse failure has none and is never listed
AUTOMATED = "Automated mail"
DELIVERY_FAILURE = "Delivery failure"
BLOCKED = "Blocked sender"
HELD_AS = (AUTOMATED, DELIVERY_FAILURE, BLOCKED)


class HDUnhandledEmail(UnhandledEmail):
    def before_insert(self):
        self.set_header_fields()
        self.set_held_as()

    def set_header_fields(self):
        # holding the mail matters more than indexing it
        try:
            self.update(get_header_fields(self.raw))
        except Exception:
            frappe.log_error(title="Could not read the headers of a held email")

    def set_held_as(self):
        self.held_as = get_held_as(self.reason)

    @staticmethod
    def default_list_data():
        columns = [
            {"label": "Sender", "key": "sender", "type": "Data", "width": "12rem"},
            {"label": "Subject", "key": "subject", "type": "Data", "width": "25rem"},
            {
                "label": "Received",
                "key": "creation",
                "type": "Datetime",
                "width": "8rem",
            },
        ]
        rows = ["name", "sender", "sender_full_name", "subject", "creation"]
        return {"columns": columns, "rows": rows}


def get_held_as(reason: str | None) -> str:
    reason = reason or ""
    if reason == X_AUTO_GENERATED or reason.startswith(AUTO_SUBMITTED_PREFIX):
        return AUTOMATED
    if reason in BOUNCE_REASONS:
        return DELIVERY_FAILURE
    return BLOCKED if reason == BLOCKED_SENDER else ""


def get_list_fields() -> list[dict]:
    """What the list filters, sorts and shows; the rest of the doctype is mail internals."""
    meta = frappe.get_meta("Unhandled Email")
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


# agents read held mail only; System Managers keep the whole doctype
def permission_query(user: str | None = None) -> str:
    user = user or frappe.session.user
    if "System Manager" in frappe.get_roles(user):
        return ""
    if not is_agent(user):
        return "1=0"
    return "`tabUnhandled Email`.`held_as` != ''"


def has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
    user = user or frappe.session.user
    if "System Manager" in frappe.get_roles(user):
        return True
    return is_agent(user) and bool(doc.held_as)

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.query_builder.functions import IfNull
from frappe.utils import create_batch

from helpdesk.extends.unhandled_email import get_header_fields
from helpdesk.overrides.email_account import (
    AUTO_SUBMITTED_PREFIX,
    BLOCKED_SENDER,
    BOUNCE_REASONS,
    X_AUTO_GENERATED,
)
from helpdesk.overrides.unhandled_email import AUTOMATED, BLOCKED, DELIVERY_FAILURE
from helpdesk.setup.install import add_unhandled_email_permissions, get_custom_fields


def execute():
    create_custom_fields(get_custom_fields())
    add_unhandled_email_permissions()
    set_held_as()
    set_header_fields()


def set_held_as():
    email = frappe.qb.DocType("Unhandled Email")
    kinds = {
        AUTOMATED: (email.reason == X_AUTO_GENERATED)
        | email.reason.like(f"{AUTO_SUBMITTED_PREFIX}%"),
        DELIVERY_FAILURE: email.reason.isin(BOUNCE_REASONS),
        BLOCKED: email.reason == BLOCKED_SENDER,
    }
    for held_as, condition in kinds.items():
        frappe.qb.update(email).set(email.held_as, held_as).where(condition).run()


def set_header_fields():
    email = frappe.qb.DocType("Unhandled Email")
    unread = (
        frappe.qb.from_(email)
        .select(email.name)
        .where(IfNull(email.sender, "") == "")
        .where(IfNull(email.held_as, "") != "")
        .run(pluck=True)
    )
    # raw mail can be large, so read it a chunk at a time
    for names in create_batch(unread, 200):
        rows = frappe.qb.from_(email).select(email.name, email.raw)
        for row in rows.where(email.name.isin(names)).run(as_dict=True):
            frappe.db.set_value(
                "Unhandled Email",
                row.name,
                get_header_fields(row.raw),
                update_modified=False,
            )

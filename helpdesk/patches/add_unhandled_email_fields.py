import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from helpdesk.extends.unhandled_email import get_header_fields
from helpdesk.overrides.unhandled_email import get_held_as
from helpdesk.setup.install import add_unhandled_email_permissions, get_custom_fields


def execute():
    create_custom_fields(get_custom_fields())
    add_unhandled_email_permissions()
    for email in frappe.get_all("Unhandled Email", fields=["name", "reason"]):
        raw = frappe.db.get_value("Unhandled Email", email.name, "raw")
        values = {**get_header_fields(raw), "held_as": get_held_as(email.reason)}
        frappe.db.set_value(
            "Unhandled Email", email.name, values, update_modified=False
        )

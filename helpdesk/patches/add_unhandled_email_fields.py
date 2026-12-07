import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from helpdesk.extends.unhandled_email import get_header_fields
from helpdesk.setup.install import get_custom_fields


def execute():
    create_custom_fields(get_custom_fields())
    for name in frappe.get_all("Unhandled Email", pluck="name"):
        raw = frappe.db.get_value("Unhandled Email", name, "raw")
        frappe.db.set_value(
            "Unhandled Email", name, get_header_fields(raw), update_modified=False
        )

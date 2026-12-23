import frappe

from helpdesk.article_import.limits import SETTINGS_CEILINGS


def execute():
    """Fill the empty crawl limits: a migrate leaves new fields of a Single without their defaults."""
    current = frappe.db.get_singles_dict("HD Settings")
    meta = frappe.get_meta("HD Settings")
    missing = {
        field: meta.get_field(field).default
        for field in SETTINGS_CEILINGS
        if current.get(field) is None
    }
    if missing:
        frappe.db.set_single_value("HD Settings", missing)

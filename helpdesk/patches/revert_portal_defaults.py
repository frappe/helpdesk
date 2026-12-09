import frappe

from helpdesk.helpdesk.doctype.hd_customer.hd_customer import CUSTOMER_ROLES

HELPDESK_PORTAL_DEFAULTS = {
    "default_portal_home": "/helpdesk",
    "default_role": "HD Customer",
}
HELPDESK_ROLE_HOME_PAGE = "/helpdesk"


def execute():
    """Older installs sent every user to /helpdesk after login.
    Clears only the values that still match what Helpdesk wrote."""
    clear_portal_settings()
    # Administrator holds every role, so this home page took over its login too
    frappe.db.set_value(
        "Role",
        {"name": ["in", CUSTOMER_ROLES], "home_page": HELPDESK_ROLE_HOME_PAGE},
        "home_page",
        None,
    )
    frappe.cache.delete_key("home_page")


def clear_portal_settings() -> None:
    """Early installs saved these with a Version, so the value is the only reliable sign."""
    current = frappe.db.get_singles_dict("Portal Settings")
    fields = [
        field
        for field, value in HELPDESK_PORTAL_DEFAULTS.items()
        if current.get(field) == value
    ]
    if fields:
        frappe.db.set_single_value("Portal Settings", dict.fromkeys(fields))

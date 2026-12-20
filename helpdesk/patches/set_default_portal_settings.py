from frappe.website.doctype.website_settings.website_settings import get_signup_roles

from helpdesk.setup.install import set_portal_defaults


def execute():
    """Make whoever signs up a customer, unless the site already picked its signup
    roles (Frappe moves the old Portal Settings default role there first)."""
    if not get_signup_roles():
        set_portal_defaults()

import frappe
from frappe.website.doctype.website_settings.website_settings import get_signup_roles

from helpdesk.setup.install import set_portal_defaults


def execute():
    """Sites installed on Frappe 17 wrote the signup role to Portal Settings, which
    was already gone, so people who signed up got no role. A site that picked its
    own signup roles keeps them."""
    if get_signup_roles():
        return
    old_default = frappe.db.get_value(
        "Singles",
        {"doctype": "Portal Settings", "field": "default_role"},
        "value",
        order_by=None,  # Singles has no creation column
    )
    if old_default == "HD Customer":
        set_portal_defaults()

import frappe
from frappe.studio.sync import sync_studio_apps

COMPONENT_IDS = ["header", "footer", "kb_settings", "category_grid", "home_article_list"]


def execute():
    """Delete the global portal components; the helpdesk app now owns them."""
    sync_studio_apps("helpdesk")
    for component_id in COMPONENT_IDS:
        if frappe.db.exists("Studio Component", component_id):
            frappe.delete_doc("Studio Component", component_id, force=True)

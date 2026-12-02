import frappe
from frappe.studio.sync import sync_studio_apps

COMPONENT_IDS = [
    "header",
    "footer",
    "kb_settings",
    "category_grid",
    "home_article_list",
]


def execute():
    """Delete the unused global portal components; the helpdesk app now owns them."""
    sync_studio_apps("helpdesk")
    for component_id in COMPONENT_IDS:
        if not frappe.db.exists("Studio Component", component_id):
            continue
        component = frappe.get_doc("Studio Component", component_id)
        # Another Studio app on the site may still use the global one.
        if component.is_standard and not component.get_usages():
            component.delete(force=True)

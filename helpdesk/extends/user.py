import frappe
from frappe.model.document import Document

SKIPPED_USERS = ("Administrator", "Guest")


def on_update(user: Document, method: str | None = None):
    """A user given the Agent role gets an HD Agent, so agent lists and assignment see them."""
    if not needs_agent(user):
        return
    frappe.get_doc(
        {
            "doctype": "HD Agent",
            "user": user.name,
            "agent_name": user.full_name or user.name,
            "is_active": 1,
        }
    ).insert(ignore_permissions=True)


def needs_agent(user: Document) -> bool:
    # set by HD Agent's own save of the user: that agent is being made
    if user.flags.creating_agent or user.name in SKIPPED_USERS or not user.enabled:
        return False
    if "Agent" not in {row.role for row in user.roles}:
        return False
    return not frappe.db.exists("HD Agent", {"user": user.name})

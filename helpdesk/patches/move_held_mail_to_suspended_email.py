import frappe
from frappe.utils import create_batch

from helpdesk.helpdesk.doctype.hd_suspended_email.hd_suspended_email import get_held_as


def execute():
    """Mail parked as Unhandled Email before HD Suspended Email existed; parse failures stay."""
    parked = frappe.get_all("Unhandled Email", fields=["name", "reason"])
    names = [row.name for row in parked if get_held_as(row.reason)]
    # raw mail can be large, so read it a chunk at a time
    for batch in create_batch(names, 200):
        for email in frappe.get_all(
            "Unhandled Email",
            filters={"name": ["in", batch]},
            fields=[
                "name",
                "creation",
                "email_account",
                "uid",
                "message_id",
                "reason",
                "raw",
            ],
        ):
            move(email)


def move(email):
    held = frappe.get_doc(
        {
            "doctype": "HD Suspended Email",
            "email_account": email.email_account,
            "uid": email.uid,
            "message_id": email.message_id,
            "reason": email.reason,
        }
    )
    held.flags.raw = (email.raw or "").encode()
    held.insert(ignore_permissions=True)
    # the list shows when the mail arrived
    held.db_set("creation", email.creation, update_modified=False)
    frappe.delete_doc(
        "Unhandled Email", email.name, ignore_permissions=True, delete_permanently=True
    )

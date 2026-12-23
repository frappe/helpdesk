import frappe

from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import (
    remove_guest_ticket_creation_permission,
    set_guest_ticket_creation_permission,
)


def execute():
    """Guest could read and edit every ticket raised without login, and older
    versions added a Guest row on each save of HD Settings. Leaves one create-only
    row while anyone may create tickets, none otherwise."""
    if frappe.db.get_single_value("HD Settings", "allow_anyone_to_create_tickets"):
        set_guest_ticket_creation_permission()
    else:
        remove_guest_ticket_creation_permission()

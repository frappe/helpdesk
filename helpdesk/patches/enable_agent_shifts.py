import frappe


def execute():
    # A Single reads a missing Check as 0, so the field default never reaches existing sites.
    frappe.db.set_single_value("HD Settings", "enable_agent_shifts", 1)

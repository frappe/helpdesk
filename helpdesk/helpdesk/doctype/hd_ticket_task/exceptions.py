import frappe


class OpenTasksError(frappe.ValidationError):
    """A ticket was moved into a Resolved-category status while it has open tasks."""

    http_status_code = 417


class OpenSubtasksError(frappe.ValidationError):
    """A task was marked Done while some of its subtasks are still open."""

    http_status_code = 417


class ResolvedTicketError(frappe.ValidationError):
    """A task was added, changed or deleted on a ticket in a Resolved-category status."""

    http_status_code = 417

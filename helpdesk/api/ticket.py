import frappe
from frappe import _

from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE
from helpdesk.utils import agent_only, is_admin


@frappe.whitelist()
@agent_only
def bulk_reply(ticket_ids: list, message: str, attachments: list | None = None):
    """Send the same agent reply by email to each of the given tickets.
    Goes to each ticket's raised_by, attachments (File names) copied onto every
    ticket. Checks write access on all tickets first. A ticket whose reply fails is
    left untouched and logged; the rest still go out. Returns `sent` (ticket names)
    and `failed` (`ticket`, `reason`). Refuses WhatsApp tickets, which are answered
    on WhatsApp. Agents only."""

    if not ticket_ids:
        return

    # dedupe but keep the order the agent picked. set() orders by hash, which varies
    # per process, and duplicates would attach the same file to a ticket twice
    ticket_ids = list(dict.fromkeys(ticket_ids))

    # Check every ticket before writing anything, so one ticket the agent cannot
    # reply to does not leave the rest of the batch half done
    tickets = []
    for ticket_id in ticket_ids:
        frappe.has_permission("HD Ticket", "write", doc=ticket_id, throw=True)
        tickets.append(frappe.get_doc("HD Ticket", ticket_id))

    whatsapp = [doc.name for doc in tickets if doc.source == WHATSAPP_SOURCE]
    if whatsapp:
        frappe.throw(
            _("Bulk reply is unavailable for tickets raised via WhatsApp: {0}").format(
                ", ".join(whatsapp)
            )
        )

    sent, failed = [], []
    for doc in tickets:
        # One ticket's failure undoes that ticket only: its reply, its queued
        # email and its copy of the attachments.
        frappe.db.savepoint("bulk_reply")
        messages_before = len(frappe.local.message_log)
        try:
            link_attachments_to_ticket(attachments, doc.name, copy=bool(sent))
            doc.reply_via_agent(
                message, to=doc.raised_by, attachments=attachments or []
            )
        except Exception as e:
            frappe.db.rollback(save_point="bulk_reply")
            # the reason goes back in the result, not as a popup per ticket
            del frappe.local.message_log[messages_before:]
            frappe.log_error(title=f"Bulk reply failed for ticket {doc.name}")
            failed.append({"ticket": doc.name, "reason": str(e)})
        else:
            sent.append(doc.name)

    return {"sent": sent, "failed": failed}


def link_attachments_to_ticket(attachments: list | None, ticket_id, copy: bool):
    """Attach the uploaded Files to a ticket. The upload is one File per
    attachment, so the first ticket takes it and each later one gets a copy."""
    for a in attachments or []:
        file_doc = frappe.get_doc("File", a)
        if copy:
            file_doc = frappe.copy_doc(file_doc)
        file_doc.attached_to_doctype = "HD Ticket"
        file_doc.attached_to_name = ticket_id
        file_doc.save()


def assign_ticket_to_agent(ticket_id, agent_id=None):
    if not ticket_id:
        return

    ticket_doc = frappe.get_doc("HD Ticket", ticket_id)

    if not agent_id:
        # assign to self
        agent_id = frappe.session.user

    if not frappe.db.exists("HD Agent", agent_id):
        frappe.throw(_("Tickets can only be assigned to agents"))

    ticket_doc.assign_agent(agent_id)
    return ticket_doc


@frappe.whitelist()
def delete_ticket(name: str):
    """Delete a ticket even if other documents link to it.
    Administrator user only."""
    if not is_admin():
        frappe.throw(
            msg=_("Only administrators can delete tickets."),
            title=_("Not Allowed"),
            exc=frappe.PermissionError,
        )
    frappe.delete_doc("HD Ticket", name, force=True, ignore_permissions=True)

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.email.receive import SentEmailInInboxError
from frappe.utils import create_batch

from helpdesk.helpdesk.utils.email import get_ticket_email_accounts
from helpdesk.overrides.email_account import (
    AUTO_SUBMITTED_PREFIX,
    BOUNCE_REASONS,
    X_AUTO_GENERATED,
    CustomInboundMail,
)
from helpdesk.setup.install import get_custom_fields


def execute():
    """Mail parked as Unhandled Email is held as Spam now; parse failures stay."""
    create_custom_fields(get_custom_fields())
    parked = frappe.get_all("Unhandled Email", fields=["name", "reason"])
    names = [row.name for row in parked if is_parked_machine_mail(row.reason)]
    accounts = get_ticket_email_accounts()
    if not accounts:
        return
    # raw mail can be large, so read it a chunk at a time
    for batch in create_batch(names, 200):
        for email in frappe.get_all(
            "Unhandled Email",
            filters={"name": ["in", batch], "email_account": ["in", accounts]},
            fields=["name", "creation", "email_account", "uid", "raw"],
        ):
            # one odd mail stays where it is and must not stop the upgrade
            frappe.db.savepoint("hold_parked_mail")
            try:
                hold(email)
            except Exception:
                frappe.db.rollback(save_point="hold_parked_mail")
                frappe.log_error(title="Could not hold a parked email")


def is_parked_machine_mail(reason: str | None) -> bool:
    """The inbox parked machine mail under these reasons, and only that mail."""
    reason = reason or ""
    return reason in (X_AUTO_GENERATED, *BOUNCE_REASONS) or reason.startswith(
        AUTO_SUBMITTED_PREFIX
    )


def hold(email) -> None:
    account = frappe.get_doc("Email Account", email.email_account)
    # parked mail kept no IMAP folder; its account opens tickets
    mail = CustomInboundMail(
        (email.raw or "").encode(), account, email.uid, append_to="HD Ticket"
    )
    # never a ticket: parked text is not byte-exact, and may no longer read as machine mail
    if not mail.hold_reason:
        return
    try:
        communication = mail.process()
    except SentEmailInInboxError:
        return
    # it arrived when it was parked
    communication.db_set("creation", email.creation, update_modified=False)
    frappe.delete_doc(
        "Unhandled Email", email.name, ignore_permissions=True, delete_permanently=True
    )

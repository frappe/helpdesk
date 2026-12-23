import frappe
from frappe.query_builder import DocType, Query


def query_get_one(q: Query) -> dict:
    r = q.run(as_dict=True)

    if len(r) != 1:
        return

    return r.pop()


def default_outgoing_email_account():
    QBEmailAccount = DocType("Email Account")

    r = (
        frappe.qb.from_(QBEmailAccount)
        .select(QBEmailAccount.star)
        .where(QBEmailAccount.default_outgoing == 1)
        .limit(1)
    )

    return query_get_one(r)


def default_ticket_outgoing_email_account():
    """The Helpdesk inbox replies go out from when a ticket has none of its own:
    one that both receives and sends, the default outgoing account first, then
    the oldest."""
    accounts = frappe.get_all(
        "Email Account",
        filters={
            "name": ["in", get_helpdesk_inboxes()],
            "enable_incoming": 1,
            "enable_outgoing": 1,
        },
        fields=["*"],
        order_by="default_outgoing desc, creation asc",
        limit=1,
    )
    return accounts[0] if accounts else None


def get_helpdesk_inboxes() -> list[str]:
    """Email Accounts whose incoming mail goes to Helpdesk.

    Read the way frappe reads them when fetching mail: an IMAP account sends each
    folder's mail where that folder says, and ignores its own Append To, which the
    form hides. Any other account uses its own Append To.
    """
    non_imap_inboxes = frappe.get_all(
        "Email Account", {"use_imap": 0, "append_to": "HD Ticket"}, pluck="name"
    )
    imap_inboxes = frappe.get_all(
        "Email Account",
        [["use_imap", "=", 1], ["IMAP Folder", "append_to", "=", "HD Ticket"]],
        pluck="name",
        distinct=True,
    )
    return sorted(set(non_imap_inboxes + imap_inboxes))

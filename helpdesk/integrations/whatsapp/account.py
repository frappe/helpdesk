import re

import frappe

APP = "helpdesk"
TICKET_DOCTYPE = "HD Ticket"


def creates_tickets(account: str | None) -> bool:
    """Whether the account's incoming messages become tickets: it appends to HD Ticket."""
    return (
        bool(account)
        and frappe.get_cached_value("WA Account", account, "append_to")
        == TICKET_DOCTYPE
    )


def get_business_number(last_incoming: dict | None) -> str | None:
    """Digits of the Business Number a ticket's customer last wrote to (get_last_incoming), for a wa.me link."""
    account = (last_incoming or {}).get("whatsapp_account") or get_default_account()
    number = account and frappe.db.get_value(
        "WA Account", account, "display_phone_number"
    )
    return re.sub(r"\D", "", number or "") or None


def get_default_account() -> str | None:
    """Helpdesk's default number, else its only one, as the whatsapp app picks a first message's."""
    accounts = frappe.get_all(
        "WA Account",
        filters={"app": APP, "disabled": 0},
        fields=["name", "is_default"],
        order_by="is_default desc, creation asc",
        limit=2,
    )
    if accounts and (accounts[0].is_default or len(accounts) == 1):
        return accounts[0].name
    return None


def keep_tickets_off_profiles(doc, method=None) -> None:
    """A ticket shows only the messages filed under it, so no conversation links to one."""
    doc.links = [link for link in doc.links if link.link_doctype != TICKET_DOCTYPE]

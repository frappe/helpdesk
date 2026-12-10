import re

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.model.document import Document

SETTINGS = "WA Settings"
CLOSED_TICKET_PROMPT = "helpdesk_closed_ticket_prompt"
NEW_TICKET_BUTTON_TEXT = "helpdesk_new_ticket_button"
NO_TICKET_BUTTON_TEXT = "helpdesk_no_ticket_button"
NO_TICKET_REPLY = "helpdesk_no_ticket_reply"
NEW_TICKET_REPLY = "helpdesk_new_ticket_reply"
# Meta caps button titles at 20 characters
BUTTON_LENGTH = 20
FIELDS = {
    CLOSED_TICKET_PROMPT: ("Small Text", 0),
    NEW_TICKET_BUTTON_TEXT: ("Data", BUTTON_LENGTH),
    NO_TICKET_BUTTON_TEXT: ("Data", BUTTON_LENGTH),
    NO_TICKET_REPLY: ("Small Text", 0),
    NEW_TICKET_REPLY: ("Small Text", 0),
}


def get_message(fieldname: str, **variables: str) -> str:
    """The text an admin set for an automated message, else its default, with its variable filled in."""
    text = frappe.db.get_single_value(SETTINGS, fieldname) or get_defaults()[fieldname]
    for name, value in variables.items():
        text = re.sub(r"\{\{\s*" + name + r"\s*\}\}", lambda _match: value, text)
    return text


def validate_button_titles(doc: Document, method: str | None = None) -> None:
    """Meta refuses a longer button title, and a single's length is not checked on save."""
    for fieldname in (NEW_TICKET_BUTTON_TEXT, NO_TICKET_BUTTON_TEXT):
        if len(doc.get(fieldname) or "") > BUTTON_LENGTH:
            frappe.throw(
                _("{0} can have at most {1} characters").format(
                    _(doc.meta.get_label(fieldname)), BUTTON_LENGTH
                ),
                frappe.CharacterLengthExceededError,
            )
    # the answer is matched by the tapped button's title, so equal titles can't be told apart
    defaults = get_defaults()
    titles = {
        (doc.get(fieldname) or defaults[fieldname]).strip().casefold()
        for fieldname in (NEW_TICKET_BUTTON_TEXT, NO_TICKET_BUTTON_TEXT)
    }
    if len(titles) == 1:
        frappe.throw(_("The two buttons need different titles"))


@frappe.whitelist()
def get_defaults() -> dict[str, str]:
    """Each automated message's default text, sent while its field on WA Settings is empty."""
    return {
        CLOSED_TICKET_PROMPT: _(
            "Your previous ticket #{{ closed_ticket }} is closed. Do you want to raise a new one?"
        ),
        NEW_TICKET_BUTTON_TEXT: _("Create new ticket"),
        NO_TICKET_BUTTON_TEXT: _("No, thanks"),
        NO_TICKET_REPLY: _(
            "Okay, we won't open a new ticket. Message us anytime if you need help."
        ),
        NEW_TICKET_REPLY: _(
            "A new ticket #{{ new_ticket }} has been created. We will reply to you shortly."
        ),
    }


def add_message_fields() -> None:
    """Keep the texts on WA Settings, hidden from its form: Helpdesk's settings tab edits them."""
    create_custom_fields(
        {
            SETTINGS: [
                {
                    "fieldname": fieldname,
                    "label": frappe.unscrub(fieldname),
                    "fieldtype": fieldtype,
                    "length": length,
                    "hidden": 1,
                    # uninstalling Helpdesk removes what its module owns
                    "module": "Helpdesk",
                }
                for fieldname, (fieldtype, length) in FIELDS.items()
            ]
        },
        update=True,
    )


def remove_message_fields() -> None:
    """Drop the texts with the whatsapp app, so no field outlives WA Settings."""
    frappe.db.delete(
        "Custom Field", {"dt": SETTINGS, "fieldname": ("in", list(FIELDS))}
    )

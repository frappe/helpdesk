import frappe

from helpdesk.integrations.whatsapp.messages import (
    BUTTON_LENGTH,
    FIELDS,
    NO_TICKET_BUTTON_TEXT,
    get_defaults,
)
from helpdesk.test_utils import WhatsAppIncomingTestCase, requires_whatsapp


@requires_whatsapp
class TestAutomatedMessages(WhatsAppIncomingTestCase):
    """The texts an admin sets on the Automated messages tab, kept on WA Settings."""

    def test_sends_the_texts_an_admin_set_with_their_variable_filled_in(self) -> None:
        self.set_texts(
            helpdesk_closed_ticket_prompt="Ticket {{closed_ticket}} is closed. More help?",
            helpdesk_new_ticket_button="Yes, new ticket",
            helpdesk_new_ticket_reply="Opened #{{ new_ticket }}, {{ closed_ticket }} stays",
        )
        closed = self.close(self.ticket_of(self.receive("First problem")))
        self.receive("New problem")

        prompt = frappe.get_doc("WA Message", self.prompts()[-1].name)
        self.assertEqual(prompt.message, f"Ticket {closed} is closed. More help?")
        # an empty field still sends the default
        self.assertEqual(
            [row.title for row in prompt.interactive_buttons],
            ["Yes, new ticket", get_defaults()[NO_TICKET_BUTTON_TEXT]],
        )
        new_ticket = self.create_new_ticket()
        notice = frappe.get_last_doc(
            "WA Message", {"direction": "Outgoing", "to": self.profile()}
        )
        # each message fills in only its own variable
        self.assertEqual(
            notice.message, f"Opened #{new_ticket}, {{{{ closed_ticket }}}} stays"
        )

    def test_fields_are_hidden_and_buttons_keep_to_meta_limit(self) -> None:
        meta = frappe.get_meta("WA Settings")
        for fieldname in FIELDS:
            self.assertTrue(meta.get_field(fieldname).hidden, fieldname)
        with self.assertRaises(frappe.CharacterLengthExceededError):
            self.set_texts(**{NO_TICKET_BUTTON_TEXT: "x" * (BUTTON_LENGTH + 1)})
        # an empty field sends its default, so it counts as that title
        with self.assertRaises(frappe.ValidationError):
            self.set_texts(**{NO_TICKET_BUTTON_TEXT: " create NEW ticket "})

    @staticmethod
    def set_texts(**texts: str) -> None:
        settings = frappe.get_single("WA Settings")
        settings.update(texts)
        settings.save()

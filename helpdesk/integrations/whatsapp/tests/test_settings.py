import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.integrations.whatsapp.account import (
    APP,
    creates_tickets,
    get_default_account,
)
from helpdesk.test_utils import (
    make_agent_manager,
    make_whatsapp_account,
    requires_whatsapp,
)


@requires_whatsapp
class TestWhatsAppSettingsAccess(IntegrationTestCase):
    """The settings page writes WA Account and WA Settings through the standard API."""

    def test_only_system_managers_can_change_accounts_and_webhook_settings(
        self,
    ) -> None:
        manager = make_agent_manager("whatsapp-settings")
        for doctype in ("WA Account", "WA Settings"):
            for ptype in ("create", "write"):
                with self.subTest(doctype=doctype, ptype=ptype):
                    self.assertTrue(
                        frappe.has_permission(doctype, ptype, user="Administrator")
                    )
                    self.assertFalse(
                        frappe.has_permission(doctype, ptype, user=manager)
                    )


@requires_whatsapp
class TestWhatsAppAccounts(IntegrationTestCase):
    """Helpdesk's own accounts: which create tickets and which is the default number."""

    def tearDown(self) -> None:
        frappe.db.rollback()

    def test_only_an_account_appending_to_hd_ticket_creates_tickets(self) -> None:
        self.assertTrue(creates_tickets(make_whatsapp_account()))
        self.assertFalse(creates_tickets(make_whatsapp_account(append_to=None)))
        self.assertFalse(creates_tickets(None))

    def test_the_default_number_is_the_marked_one_else_the_only_one(self) -> None:
        frappe.db.delete("WA Account", {"app": APP})
        first = make_whatsapp_account()
        self.assertEqual(get_default_account(), first)
        second = make_whatsapp_account()
        self.assertIsNone(get_default_account())
        # disabling clears the mark, so a disabled number is never the default
        make_whatsapp_account(is_default=1, disabled=1)
        self.assertIsNone(get_default_account())
        frappe.db.set_value("WA Account", second, "is_default", 1)
        self.assertEqual(get_default_account(), second)

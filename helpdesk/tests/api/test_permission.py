import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_user_by_email

from helpdesk.api.permission import has_app_permission
from helpdesk.patches.grant_email_domain_and_telephony_agent_access import (
    execute as grant_settings_access,
)
from helpdesk.test_utils import create_agent, get_or_make_user, unique_email


class TestPermission(IntegrationTestCase):
    website_user = "helpdesk-website-user@example.com"
    manager_user = "helpdesk-manager@example.com"
    customer_user = "helpdesk-customer@example.com"
    original_user = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.original_user = frappe.session.user

    def tearDown(self):
        frappe.set_user(self.original_user or "Administrator")

    def test_agent_can_access_helpdesk_app(self):
        frappe.set_user(create_agent("helpdesk-agent@example.com").name)

        self.assertTrue(has_app_permission())

    def test_agent_manager_can_access_helpdesk_app(self):
        user = self._get_or_create_user(self.manager_user)
        user.add_roles("Agent Manager")

        frappe.set_user(get_user_by_email(self.manager_user))

        self.assertTrue(has_app_permission())

    def test_regular_website_user_cannot_access_helpdesk_app(self):
        self._get_or_create_user(self.website_user)

        frappe.set_user(get_user_by_email(self.website_user))

        self.assertFalse(has_app_permission())

    def _get_or_create_user(self, email):
        return get_or_make_user(email)

    def test_customer_sees_the_helpdesk_app(self):
        # its route, /helpdesk, redirects a customer to the portal
        user = self._get_or_create_user(self.customer_user)
        user.add_roles("HD Customer", "HD Customer Manager")

        frappe.set_user(get_user_by_email(self.customer_user))

        self.assertTrue(has_app_permission())


class TestSettingsPermissions(IntegrationTestCase):
    """What the settings pages read as the roles that see them."""

    def setUp(self) -> None:
        grant_settings_access()
        # a second run must not add rows
        grant_settings_access()

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_agent_manager_reads_email_domains_only(self) -> None:
        manager = create_agent(unique_email("domain-manager")).name
        frappe.get_doc("User", manager).add_roles("Agent Manager")

        frappe.set_user(manager)
        self.assertTrue(frappe.has_permission("Email Domain", "read"))
        for ptype in ("write", "create", "delete", "export"):
            self.assertFalse(frappe.has_permission("Email Domain", ptype))

    def test_agent_opens_only_their_own_telephony_record(self) -> None:
        from telephony.api import create_telephony_agent

        agent = create_agent(unique_email("telephony-agent")).name
        other = create_agent(unique_email("telephony-other")).name
        frappe.set_user(other)
        create_telephony_agent()

        frappe.set_user(agent)
        create_telephony_agent()
        own = frappe.get_doc("TP Telephony Agent", agent)
        for ptype in ("read", "write"):
            self.assertTrue(own.has_permission(ptype))
        self.assertFalse(own.has_permission("delete"))
        own.default_medium = "Twilio"
        own.save()

        theirs = frappe.get_doc("TP Telephony Agent", other)
        for ptype in ("read", "write"):
            self.assertFalse(theirs.has_permission(ptype))
        self.assertEqual(frappe.get_list("TP Telephony Agent", pluck="name"), [agent])
        rows = frappe.get_all(
            "Custom DocPerm",
            {
                "parent": "TP Telephony Agent",
                "role": ["in", ["Agent", "Agent Manager"]],
            },
        )
        self.assertEqual(len(rows), 2)

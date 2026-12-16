import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_user_by_email

from helpdesk.api.permission import has_app_permission
from helpdesk.test_utils import create_agent, get_or_make_user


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

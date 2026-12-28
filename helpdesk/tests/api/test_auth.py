from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.utils import change_settings

from helpdesk.api.auth import (
    get_current_user_email_info,
    set_user_email_accounts,
    update_profile,
)
from helpdesk.api.config import get_config
from helpdesk.helpdesk.doctype.hd_form_script.hd_form_script import get_form_script
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    create_user,
    get_linked_email_accounts,
    make_email_account,
    make_form_script,
    unique_email,
)

EMAIL_ACCOUNT_MODULE = "frappe.email.doctype.email_account.email_account"


class TestUpdateProfile(IntegrationTestCase):
    def setUp(self) -> None:
        self.person = create_contact("Profile Owner", unique_email("profile-owner"))
        self.enterContext(self.set_user(self.person["user"]))

    def test_the_name_reaches_the_user_and_the_contact(self) -> None:
        update_profile(first_name="Renamed", last_name="Person")

        self.assertEqual(
            frappe.db.get_value("User", self.person["user"], "full_name"),
            "Renamed Person",
        )
        self.assertEqual(
            frappe.db.get_value("Contact", self.person["contact"], "first_name"),
            "Renamed",
        )

    def test_an_uploaded_picture_is_kept(self) -> None:
        update_profile(image="/files/me.png")

        self.assertEqual(
            frappe.db.get_value("User", self.person["user"], "user_image"),
            "/files/me.png",
        )

    def test_language_and_time_zone_are_saved(self) -> None:
        update_profile(language="en", time_zone="Asia/Kolkata")

        self.assertEqual(
            frappe.db.get_value("User", self.person["user"], ["language", "time_zone"]),
            ("en", "Asia/Kolkata"),
        )

    def test_an_unknown_time_zone_is_refused(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            update_profile(time_zone="Mars/Olympus_Mons")

        self.assertNotEqual(
            frappe.db.get_value("User", self.person["user"], "time_zone"),
            "Mars/Olympus_Mons",
        )

    def test_a_linked_picture_is_refused(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            update_profile(image="https://tracker.example.com/pixel.png")


class TestConfig(IntegrationTestCase):
    def test_a_guest_gets_only_the_knowledge_base_settings(self) -> None:
        with self.set_user("Guest"):
            config = get_config()
        self.assertEqual(config.session_user, "Guest")
        self.assertFalse(config.is_agent)
        self.assertFalse(config.can_edit_settings)
        self.assertTrue(config.date_format)
        self.assertIn("public_knowledge_base", config)
        self.assertNotIn("allow_customer_managers_to_invite", config)
        self.assertNotIn("restrict_tickets_by_agent_group", config)

    def test_the_desk_workflow_settings_reach_only_agents(self) -> None:
        customer = create_contact("Config Customer", unique_email("config-customer"))
        with self.set_user(customer["user"]):
            config = get_config()
        self.assertIn("allow_customer_managers_to_invite", config)
        self.assertNotIn("restrict_tickets_by_agent_group", config)
        self.assertNotIn("enable_agent_shifts", config)

        agent = create_agent(unique_email("config-agent"))
        with self.set_user(agent.name):
            config = get_config()
        self.assertIn("restrict_tickets_by_agent_group", config)
        # Settings hides the agent and working hours links on it
        self.assertIn("enable_agent_shifts", config)

    def test_knowledge_base_scripts_reach_guests_only_on_a_public_kb(self) -> None:
        make_form_script(self, "Test KB Script", "kb", apply_to_knowledge_base=True)
        make_form_script(
            self, "Test Portal Script", "portal", apply_to_customer_portal=True
        )

        with change_settings("HD Settings", {"public_knowledge_base": 1}):
            with self.set_user("Guest"):
                scripts = get_config().knowledge_base_form_scripts
            self.assertTrue(any(script.endswith("// kb") for script in scripts))
            self.assertFalse(any(script.endswith("// portal") for script in scripts))

        with change_settings("HD Settings", {"public_knowledge_base": 0}):
            with self.set_user("Guest"):
                self.assertNotIn("knowledge_base_form_scripts", get_config())
            self.assertIn("knowledge_base_form_scripts", get_config())

    def test_knowledge_base_scripts_stay_off_the_ticket_pages(self) -> None:
        make_form_script(self, "Test KB Script", "kb", apply_to_knowledge_base=True)
        for portal in (False, True):
            scripts = get_form_script("HD Ticket", is_customer_portal=portal) or []
            self.assertFalse(any(script.endswith("// kb") for script in scripts))

    def test_only_those_who_can_write_hd_settings_may_edit_them(self) -> None:
        self.assertTrue(get_config().can_edit_settings)
        agent = create_agent(unique_email("config-agent"))
        with self.set_user(agent.name):
            self.assertFalse(get_config().can_edit_settings)

    def test_config_has_the_permissions_on_customers_and_contacts(self) -> None:
        agent = create_agent(unique_email("permission-agent"))
        for doctype in ("HD Customer", "Contact"):
            self.assertTrue(get_config().permissions[doctype]["write"])
            with self.set_user(agent.name):
                # an agent may edit own contacts only, which is no permission on the doctype
                self.assertFalse(get_config().permissions[doctype]["write"])


class TestSetUserEmailAccounts(IntegrationTestCase):
    """Agents manage links to outgoing accounts only; other links stay."""

    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.enterContext(patch(f"{EMAIL_ACCOUNT_MODULE}.EmailServer"))
        self.agent = create_agent(unique_email("email-agent")).name
        self.support = make_email_account(enable_incoming=0)
        self.sales = make_email_account(enable_incoming=0)
        self.incoming_only = make_email_account(enable_outgoing=0)

    def test_agent_replaces_outgoing_links_and_keeps_other_links(self) -> None:
        user = frappe.get_doc("User", self.agent)
        user.append("user_emails", {"email_account": self.incoming_only})
        user.save()

        with self.set_user(self.agent):
            set_user_email_accounts([self.support])
            self.assertEqual(
                get_linked_email_accounts(self.agent),
                {self.incoming_only, self.support},
            )
            # the settings screen lists only the outgoing links
            outgoing = get_current_user_email_info()["outgoing_emails"]
            self.assertEqual([row.email_account for row in outgoing], [self.support])

            set_user_email_accounts([self.sales, self.sales])
            self.assertEqual(
                get_linked_email_accounts(self.agent), {self.incoming_only, self.sales}
            )

    def test_accounts_without_outgoing_email_are_not_linked(self) -> None:
        with self.set_user(self.agent):
            set_user_email_accounts([self.incoming_only, "No Such Account"])

        self.assertEqual(get_linked_email_accounts(self.agent), set())

    def test_non_agent_cannot_set_email_accounts(self) -> None:
        user = create_user(unique_email("not-an-agent")).name

        with self.set_user(user), self.assertRaises(frappe.PermissionError):
            set_user_email_accounts([self.support])

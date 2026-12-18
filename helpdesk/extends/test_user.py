import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.test_utils import create_user, unique_email


class TestAgentFromRole(IntegrationTestCase):
    def test_the_role_on_an_existing_user_makes_one_agent(self):
        user = create_user(unique_email("role-later"))
        self.assertEqual(agents_of(user.name), [])

        user.add_roles("Agent")
        self.assertEqual(len(agents_of(user.name)), 1)

        user.save()
        self.assertEqual(len(agents_of(user.name)), 1)
        roles = [row.role for row in frappe.get_doc("User", user.name).roles]
        self.assertEqual(roles.count("Agent"), 1)

    def test_a_new_user_with_the_role_gets_an_agent(self):
        user = make_user("role-new")
        self.assertEqual(len(agents_of(user.name)), 1)

    def test_administrator_and_disabled_users_get_none(self):
        before = agents_of("Administrator")
        frappe.get_doc("User", "Administrator").save()
        self.assertEqual(agents_of("Administrator"), before)

        disabled = make_user("role-disabled", enabled=0)
        self.assertEqual(agents_of(disabled.name), [])

    def test_an_inactive_agent_stays_inactive(self):
        user = make_user("role-inactive")
        agent = agents_of(user.name)[0].name
        frappe.db.set_value("HD Agent", agent, "is_active", 0)

        frappe.get_doc("User", user.name).save()
        self.assertEqual(agents_of(user.name), [{"name": agent, "is_active": 0}])

    def test_a_new_agent_record_adds_the_role_once(self):
        user = create_user(unique_email("agent-first"))
        frappe.get_doc(
            {"doctype": "HD Agent", "user": user.name, "agent_name": "Agent First"}
        ).insert(ignore_permissions=True)

        self.assertEqual(len(agents_of(user.name)), 1)
        roles = [row.role for row in frappe.get_doc("User", user.name).roles]
        self.assertEqual(roles.count("Agent"), 1)


def make_user(prefix: str, enabled: int = 1):
    return frappe.get_doc(
        {
            "doctype": "User",
            "email": unique_email(prefix),
            "first_name": "Rhea",
            "enabled": enabled,
            "send_welcome_email": 0,
            "roles": [{"role": "Agent"}],
        }
    ).insert(ignore_permissions=True)


def agents_of(user: str) -> list[dict]:
    return frappe.get_all(
        "HD Agent", filters={"user": user}, fields=["name", "is_active"]
    )

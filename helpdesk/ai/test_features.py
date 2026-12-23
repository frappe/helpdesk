import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.ai.agents import get_agents, set_summarizer_roles
from helpdesk.ai.features import get_features, set_feature_enabled
from helpdesk.ai.summary.prompt import SUMMARIZER


def summarizer_roles() -> list[str]:
    return sorted(
        frappe.get_all(
            "Has Role",
            {"parenttype": "Flow Agent", "parent": SUMMARIZER},
            pluck="role",
        )
    )


class TestAIFeatures(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        get_agents()[0].sync()

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_feature_switch_shows_in_the_list(self):
        set_feature_enabled("ticket_summary", True)
        (feature,) = get_features()
        self.assertEqual(feature["name"], "ticket_summary")
        self.assertTrue(feature["enabled"])
        set_feature_enabled("ticket_summary", False)
        self.assertFalse(get_features()[0]["enabled"])
        with self.assertRaises(frappe.ValidationError):
            set_feature_enabled("no_such_feature", True)

    def test_summarizer_prompt_and_retention(self):
        agent = frappe.get_doc("Flow Agent", SUMMARIZER)
        self.assertTrue(agent.instructions.endswith("SITE INSTRUCTIONS"))
        self.assertIn('"Write in:"', agent.instructions)
        self.assertEqual(agent.session_retention_days, 7)
        self.assertFalse(agent.tools)

    def test_roles_are_set_once(self):
        agent = frappe.get_doc("Flow Agent", SUMMARIZER)
        agent.set("roles", [])
        agent.save(ignore_permissions=True)
        set_summarizer_roles()
        self.assertEqual(summarizer_roles(), ["Agent", "Agent Manager"])

        agent = frappe.get_doc("Flow Agent", SUMMARIZER)
        agent.set("roles", [{"role": "Agent Manager"}])
        agent.save(ignore_permissions=True)
        set_summarizer_roles()
        self.assertEqual(summarizer_roles(), ["Agent Manager"])

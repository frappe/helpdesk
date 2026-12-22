import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.ai import AI_USER_EMAIL, ai_user, create_ai_user
from helpdesk.ai.agents import SUMMARIZER, get_agents, set_summarizer_roles
from helpdesk.ai.settings import (
    get_features,
    get_summary_settings,
    save_summary_settings,
    set_feature_enabled,
)
from helpdesk.test_utils import make_agent_manager, make_flow_model

SETTINGS = {
    "summary_enabled": True,
    "autogenerate_summary": True,
    "autogenerate_summary_after": 5,
    "summary_on_resolve": False,
}


def summarizer_roles() -> list[str]:
    return sorted(
        frappe.get_all(
            "Has Role",
            {"parenttype": "Flow Agent", "parent": SUMMARIZER},
            pluck="role",
        )
    )


class TestAISettings(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        get_agents()[0].sync()

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_every_api_refuses_an_hd_admin(self):
        frappe.set_user(make_agent_manager())
        calls = (
            get_features,
            get_summary_settings,
            lambda: set_feature_enabled("ticket_summary", True),
            lambda: save_summary_settings(**SETTINGS, model=None, instructions=""),
        )
        for call in calls:
            with self.assertRaises(frappe.PermissionError):
                call()

    def test_save_writes_settings_and_the_flow_agent(self):
        model = make_flow_model()
        saved = save_summary_settings(
            **SETTINGS, model=model, instructions="  Keep it short.  "
        )
        self.assertEqual(saved["model"], model)
        self.assertEqual(saved["instructions"], "Keep it short.")
        self.assertEqual(saved["autogenerate_summary_after"], 5)
        agent = frappe.get_doc("Flow Agent", SUMMARIZER)
        self.assertEqual(agent.model, model)
        self.assertEqual(agent.additional_instructions, "Keep it short.")
        settings = frappe.get_doc("HD AI Settings")
        self.assertEqual(settings.summary_enabled, 1)
        self.assertEqual(settings.summary_on_resolve, 0)

        save_summary_settings(**SETTINGS, model=None, instructions="")
        self.assertIsNone(frappe.db.get_value("Flow Agent", SUMMARIZER, "model"))

    def test_save_refuses_a_disabled_or_embedding_model(self):
        disabled = make_flow_model("Helpdesk Disabled Model")
        frappe.db.set_value("Flow Model", disabled, "enabled", 0)
        embedding = make_flow_model("Helpdesk Embedding Model")
        frappe.db.set_value("Flow Model", embedding, "embedding", 1)
        for model in (disabled, embedding, "No Such Model"):
            with self.assertRaises(frappe.ValidationError):
                save_summary_settings(**SETTINGS, model=model, instructions="")
        self.assertNotIn(
            frappe.db.get_value("Flow Agent", SUMMARIZER, "model"),
            (disabled, embedding),
        )

    def test_message_count_must_be_one_to_ten(self):
        for count in (0, 11, 10**11):
            with self.assertRaises(frappe.ValidationError):
                save_summary_settings(
                    **{**SETTINGS, "autogenerate_summary_after": count},
                    model=None,
                    instructions="",
                )
        save_summary_settings(
            **{**SETTINGS, "autogenerate_summary_after": 10},
            model=None,
            instructions="",
        )

    def test_a_model_disabled_later_still_saves_other_settings(self):
        model = make_flow_model("Helpdesk Later Disabled Model")
        save_summary_settings(**SETTINGS, model=model, instructions="")
        frappe.db.set_value("Flow Model", model, "enabled", 0)
        saved = save_summary_settings(
            **{**SETTINGS, "summary_enabled": False}, model=model, instructions=""
        )
        self.assertFalse(saved["summary_enabled"])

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

    def test_ai_user_exists_once_with_no_password(self):
        # install or the patch made it already
        self.assertTrue(ai_user())
        create_ai_user()
        create_ai_user()
        self.assertEqual(frappe.db.count("User", {"email": AI_USER_EMAIL}), 1)
        user = frappe.get_doc("User", ai_user())
        self.assertEqual(user.full_name, "Helpdesk AI")
        self.assertEqual(user.user_type, "System User")
        self.assertIn("System Manager", frappe.get_roles(user.name))
        auth = frappe.qb.Table("__Auth")
        password = (
            frappe.qb.from_(auth)
            .select(auth.password)
            .where((auth.doctype == "User") & (auth.name == user.name))
            .run()
        )
        self.assertFalse(password)

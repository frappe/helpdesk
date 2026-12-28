from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk.ai.agents import get_agents
from helpdesk.ai.features import get_features, set_feature_enabled
from helpdesk.ai.summary.api import (
    add_reason,
    get_stats,
    get_summary,
    get_summary_settings,
    rate,
    save_summary_settings,
    summarize,
)
from helpdesk.ai.summary.prompt import SUMMARIZER
from helpdesk.ai.summary.run import STUCK_AFTER_MINUTES, SUMMARY, start
from helpdesk.ai.summary.test_run import SummaryTestCase
from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE
from helpdesk.test_utils import (
    create_agent,
    make_agent_manager,
    make_contact,
    make_flow_model,
    make_flow_run,
    make_team,
    make_ticket,
    unique_email,
    unique_name,
)

SETTINGS = {
    "summary_enabled": True,
    "autogenerate_summary": True,
    "autogenerate_summary_after": 5,
    "summary_on_resolve": False,
}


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


class TestSummaryFeedback(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        # patched, not saved: a fresh site has the feature off, and e2e runs save this Single
        self.enterContext(
            patch(
                "helpdesk.ai.summary.api.settings",
                return_value=frappe._dict(
                    summary_enabled=1,
                    autogenerate_summary=1,
                    autogenerate_summary_after=3,
                ),
            )
        )
        if not frappe.db.exists("Flow Agent", SUMMARIZER):
            get_agents()[0].sync()
        frappe.db.set_value(
            "Flow Agent", SUMMARIZER, {"model": make_flow_model(), "enabled": 1}
        )
        self.customer = make_contact("feedback-customer")
        self.ticket = make_ticket(raised_by=self.customer["email"]).name
        self.agent = create_agent(unique_email("feedback-agent")).name
        self.run = make_flow_run(SUMMARIZER)
        frappe.get_doc(
            doctype=SUMMARY,
            ticket=self.ticket,
            summary="Text",
            state="Ready",
            run=self.run,
        ).insert()

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()

    def feedback(self) -> tuple:
        return frappe.db.get_value(
            "Flow Run", self.run, ["feedback_rating", "feedback_comment"]
        )

    def test_the_first_rating_locks_it(self):
        frappe.set_user(self.agent)
        rate(self.ticket, self.run, "Up")
        self.assertEqual(get_summary(self.ticket)["summary"]["rating"], "Up")
        for rating in ("Up", "Down"):
            with self.assertRaisesRegex(frappe.ValidationError, "already given"):
                rate(self.ticket, self.run, rating)
        self.assertEqual(self.feedback(), ("Up", None))
        # nothing records who rated
        self.assertNotEqual(
            frappe.db.get_value("Flow Run", self.run, "modified_by"), self.agent
        )
        with self.assertRaisesRegex(frappe.ValidationError, "already given"):
            add_reason(self.ticket, self.run, ["Too long"])

    def test_a_reason_is_added_once_to_a_thumbs_down(self):
        frappe.set_user(self.agent)
        rate(self.ticket, self.run, "Down")
        add_reason(
            self.ticket, self.run, ["Too long", "Wrong facts", "Made up"], " Says 18%. "
        )
        self.assertEqual(
            self.feedback(), ("Down", "Reasons: Wrong facts, Too long\nSays 18%.")
        )
        with self.assertRaisesRegex(frappe.ValidationError, "already given"):
            add_reason(self.ticket, self.run, ["Unclear"])

    def test_a_reason_needs_a_chip_or_a_note(self):
        frappe.set_user(self.agent)
        rate(self.ticket, self.run, "Down")
        with self.assertRaisesRegex(frappe.ValidationError, "reason or write"):
            add_reason(self.ticket, self.run, [], "  ")
        add_reason(self.ticket, self.run, note="Only a note")
        self.assertEqual(self.feedback(), ("Down", "Only a note"))

    def test_only_the_summary_on_screen_is_rated(self):
        other = make_flow_run(SUMMARIZER)
        frappe.set_user(self.agent)
        with self.assertRaisesRegex(frappe.ValidationError, "summary changed"):
            rate(self.ticket, other, "Up")
        with self.assertRaisesRegex(frappe.ValidationError, "Up or Down"):
            rate(self.ticket, self.run, "None")

    def test_a_deleted_run_is_not_rated(self):
        frappe.set_user(self.agent)
        self.assertTrue(get_summary(self.ticket)["summary"]["can_rate"])
        frappe.db.delete("Flow Run", self.run)
        self.assertFalse(get_summary(self.ticket)["summary"]["can_rate"])
        with self.assertRaisesRegex(frappe.ValidationError, "no longer be rated"):
            rate(self.ticket, self.run, "Up")

    def test_refused_without_the_ticket(self):
        frappe.set_user(self.customer["user"])
        with self.assertRaises(frappe.PermissionError):
            rate(self.ticket, self.run, "Up")

        frappe.set_user("Administrator")
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)
        team = make_team(unique_name("Feedback Team"), members=[self.agent]).name
        frappe.db.set_value("HD Ticket", self.ticket, "agent_group", team)
        frappe.set_user(create_agent(unique_email("feedback-other")).name)
        with self.assertRaises(frappe.PermissionError):
            rate(self.ticket, self.run, "Down")
        self.assertEqual(self.feedback(), ("", None))

    def test_stats_count_the_summarizer_runs(self):
        before = get_stats()
        make_flow_run(SUMMARIZER, "Up")
        make_flow_run(SUMMARIZER, "Down", "Reasons: Too long, Unclear\nA note")
        make_flow_run(SUMMARIZER, "Down", "Only a note")
        make_flow_run(SUMMARIZER, "Down")
        after = get_stats()
        delta = {
            k: after[k] - before[k]
            for k in (
                "summaries",
                "rated",
                "up",
                "down",
                "down_with_reason",
                "no_reason",
            )
        }
        self.assertEqual(
            delta,
            {
                "summaries": 4,
                "rated": 4,
                "up": 1,
                "down": 3,
                "down_with_reason": 2,
                "no_reason": 1,
            },
        )
        reasons = {
            k: after["reasons"][k] - before["reasons"][k] for k in after["reasons"]
        }
        self.assertEqual(
            reasons,
            {"Wrong facts": 0, "Missed something": 0, "Too long": 1, "Unclear": 1},
        )

    def test_stats_are_for_system_managers_only(self):
        frappe.set_user(self.agent)
        with self.assertRaises(frappe.PermissionError):
            get_stats()

    def test_stats_count_the_last_7_days(self):
        before = get_stats()["rated"]
        for days in (6, 8):
            run = make_flow_run(SUMMARIZER, "Up")
            frappe.db.set_value(
                "Flow Run", run, "creation", add_days(now_datetime(), -days)
            )
        self.assertEqual(get_stats()["rated"] - before, 1)


class TestSummaryApi(SummaryTestCase):
    def test_feature_off_starts_no_run(self):
        self.set_settings(summary_enabled=0)
        frappe.set_user(self.agent)
        with self.assertRaisesRegex(frappe.ValidationError, "turned off"):
            summarize(self.ticket)
        self.assertFalse(start(self.ticket))
        self.assertFalse(frappe.db.exists(SUMMARY, self.ticket))
        self.assertEqual(self.jobs(), 0)
        self.assertIsNone(get_summary(self.ticket)["summary"])

    def test_a_whatsapp_ticket_has_no_summary(self):
        self.set_settings(summary_on_resolve=1)
        self.make_summary()
        self.add_emails(3)
        # the e2e site has no whatsapp app, so its source option is patched in
        source = frappe.get_meta("HD Ticket").get_field("source")
        self.enterContext(
            patch.object(source, "options", f"{source.options}\n{WHATSAPP_SOURCE}")
        )
        frappe.db.set_value("HD Ticket", self.ticket, "source", WHATSAPP_SOURCE)

        frappe.set_user(self.agent)
        self.assertFalse(get_summary(self.ticket)["enabled"])
        with self.assertRaisesRegex(frappe.ValidationError, "WhatsApp"):
            summarize(self.ticket)
        frappe.set_user("Administrator")
        # a new message, then resolve and reopen: each would start a run
        doc = frappe.get_doc("HD Ticket", self.ticket)
        doc.flags.new_communication = True
        doc.save()
        self.set_status("Resolved")
        self.set_status("Open")
        self.assertFalse(start(self.ticket))
        self.assertEqual(self.jobs(), 0)
        self.assertEqual(frappe.db.get_value(SUMMARY, self.ticket, "state"), "Ready")

    def test_a_customer_or_an_agent_without_the_ticket_is_refused(self):
        frappe.set_user(self.customer["user"])
        for method in (summarize, get_summary):
            with self.assertRaises(frappe.PermissionError):
                method(self.ticket)

        frappe.set_user("Administrator")
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)
        other = create_agent(unique_email("summary-other")).name
        team = make_team(unique_name("Summary Team"), members=[self.agent]).name
        frappe.db.set_value("HD Ticket", self.ticket, "agent_group", team)
        start(self.ticket)

        frappe.set_user(other)
        for method in (summarize, get_summary):
            with self.assertRaises(frappe.PermissionError):
                method(self.ticket)
        self.assertFalse(frappe.has_permission(SUMMARY, "read", self.ticket))
        self.assertEqual(frappe.get_list(SUMMARY, pluck="name"), [])
        frappe.set_user(self.agent)
        self.assertEqual(frappe.get_list(SUMMARY, pluck="name"), [self.ticket])
        self.assertFalse(frappe.has_permission(SUMMARY, "write", self.ticket))

    def test_the_read_api_sends_when_a_generating_run_turns_stuck(self):
        limit = STUCK_AFTER_MINUTES * 60
        start(self.ticket)
        frappe.set_user(self.agent)
        self.assertAlmostEqual(
            get_summary(self.ticket)["summary"]["stuck_in"], limit, delta=5
        )
        # counted from the start: the queued row's modified, then the run's creation
        frappe.db.set_value(
            SUMMARY,
            self.ticket,
            "modified",
            add_to_date(now_datetime(), minutes=-2),
            update_modified=False,
        )
        queued = get_summary(self.ticket)["summary"]
        self.assertAlmostEqual(queued["stuck_in"], limit - 120, delta=5)

        run = self.run_job()
        frappe.db.set_value(
            "Flow Run", run, "creation", add_to_date(now_datetime(), minutes=-4)
        )
        frappe.set_user(self.agent)
        running = get_summary(self.ticket)["summary"]
        self.assertAlmostEqual(running["stuck_in"], limit - 240, delta=5)

        self.complete(run)
        frappe.set_user(self.agent)
        self.assertNotIn("stuck_in", get_summary(self.ticket)["summary"])

    def test_the_read_api(self):
        self.add_emails(2)
        frappe.set_user(self.agent)
        self.assertEqual(
            get_summary(self.ticket),
            {
                "enabled": True,
                "auto": True,
                "after": 3,
                "summary": None,
                "new_emails": self.emails + 2,
            },
        )

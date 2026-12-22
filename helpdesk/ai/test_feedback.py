from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from helpdesk.ai.agents import SUMMARIZER, get_agents
from helpdesk.ai.feedback import add_reason, get_stats, rate
from helpdesk.ai.summary import SUMMARY, get_summary
from helpdesk.test_utils import (
    create_agent,
    make_contact,
    make_flow_model,
    make_flow_run,
    make_team,
    make_ticket,
    unique_email,
    unique_name,
)


class TestSummaryFeedback(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        # patched, not saved: a fresh site has the feature off, and e2e runs save this Single
        self.enterContext(
            patch(
                "helpdesk.ai.summary.settings",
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

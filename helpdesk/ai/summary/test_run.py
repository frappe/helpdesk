from contextlib import nullcontext
from unittest.mock import patch

import frappe
from frappe.flow.daemon.client import DaemonClient, DaemonError
from frappe.flow.lib.session import call_on_complete
from frappe.flow.tests.test_fake_daemon import FakeDaemon
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk.ai.agents import get_agents
from helpdesk.ai.summary.api import get_summary, summarize
from helpdesk.ai.summary.prompt import SUMMARIZER
from helpdesk.ai.summary.run import (
    EVENT,
    SUMMARY,
    email_count,
    is_stuck,
    run_summary,
    start,
)
from helpdesk.ai.summary.triggers import triggers_paused
from helpdesk.test_utils import (
    add_message,
    create_agent,
    flow_answer,
    make_contact,
    make_flow_model,
    make_ticket,
    unique_email,
)


class SummaryTestCase(IntegrationTestCase):
    """A fake Flow server and patched settings; test_api and test_triggers use it too."""

    def setUp(self):
        frappe.set_user("Administrator")
        self.enterContext(
            patch.dict(frappe.local.conf, {"flow_server_secret": "site-token"})
        )
        self.enterContext(
            patch("frappe.flow.lib.model.resolve_provider_credentials", return_value={})
        )
        self.answer = flow_answer("⟦CUSTOMER⟧ waits for a refund.")
        self.daemon = FakeDaemon()
        self.enterContext(
            patch.object(DaemonClient, "for_site", side_effect=lambda: self.daemon)
        )
        self.enqueue = self.enterContext(
            patch("helpdesk.ai.summary.run.frappe.enqueue")
        )
        self.published = self.enterContext(
            patch("helpdesk.ai.summary.run.publish_event")
        )
        model = make_flow_model()
        # migrate syncs it; a full save here races other runs on the same site
        if not frappe.db.exists("Flow Agent", SUMMARIZER):
            get_agents()[0].sync()
        # e2e specs on this site switch its model and disable theirs
        frappe.db.set_value("Flow Agent", SUMMARIZER, {"model": model, "enabled": 1})
        self.settings = self.enterContext(patch("helpdesk.ai.summary.run.settings"))
        # api and triggers import settings by name, so each copy is patched
        for module in ("api", "triggers"):
            self.enterContext(
                patch(f"helpdesk.ai.summary.{module}.settings", self.settings)
            )
        self.set_settings()
        self.customer = make_contact("summary-customer")
        self.ticket = make_ticket(raised_by=self.customer["email"]).name
        self.agent = create_agent(unique_email("summary-agent")).name
        # the ticket's first email
        self.emails = email_count(self.ticket)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()

    def set_settings(self, **values):
        # patched, not saved: e2e runs on the same site save this Single too
        defaults = {"summary_enabled": 1, "autogenerate_summary": 1}
        self.settings.return_value = frappe._dict(
            {**defaults, "autogenerate_summary_after": 3, **values}
        )

    def add_emails(self, count: int, ticket: str | None = None, triggers=False):
        # most tests start runs by hand, so the "after N" trigger stays out of the way
        with nullcontext() if triggers else triggers_paused():
            for i in range(count):
                add_message(
                    ticket or self.ticket,
                    "Received",
                    self.customer["email"],
                    f"Mail {i}",
                )

    def jobs(self, ticket: str | None = None) -> int:
        """Summary jobs queued; frappe.enqueue is patched for the whole module."""
        return sum(
            c.args[:1] == ("helpdesk.ai.summary.run.run_summary",)
            and (not ticket or c.kwargs["ticket"] == ticket)
            for c in self.enqueue.call_args_list
        )

    def make_summary(self, ticket: str | None = None):
        ticket = ticket or self.ticket
        frappe.get_doc(
            doctype=SUMMARY,
            ticket=ticket,
            summary="Old text",
            state="Ready",
            emails_read=email_count(ticket),
        ).insert()

    def set_status(self, status: str, ticket: str | None = None):
        doc = frappe.get_doc("HD Ticket", ticket or self.ticket)
        doc.status = status
        doc.save()

    def states(self) -> list[str]:
        return [
            c.kwargs["data"]["state"]
            for c in self.published.call_args_list
            if c.args[0] == EVENT
        ]

    def complete(self, run: str):
        """What the flow server's run-ended callback does: sync, then on_complete as the owner."""
        session = frappe.get_doc(
            "Flow Session", frappe.db.get_value("Flow Run", run, "session")
        )
        frappe.set_user(session.owner)
        session.sync()
        call_on_complete(session)
        frappe.set_user("Administrator")

    def run_job(self) -> str:
        """Run the queued job on a fresh fake server (its log is not per session)."""
        self.daemon = FakeDaemon(answer=self.answer)
        run_summary(self.ticket)
        frappe.set_user("Administrator")
        return frappe.db.get_value(SUMMARY, self.ticket, "pending_run")

    def start_run(self) -> str:
        """Start as the agent, run the queued job, return the pending Flow Run."""
        frappe.set_user(self.agent)
        summarize(self.ticket)
        frappe.set_user("Administrator")
        return self.run_job()


class TestSummaryRun(SummaryTestCase):
    def test_the_run_belongs_to_administrator(self):
        run = self.start_run()
        session = frappe.db.get_value("Flow Run", run, "session")
        self.assertEqual(
            frappe.db.get_value("Flow Session", session, "owner"), "Administrator"
        )
        self.assertEqual(self.jobs(), 1)

    def test_on_complete_saves_the_summary_and_publishes(self):
        self.add_emails(3)
        last = frappe.db.get_value(
            "Communication",
            {"reference_name": self.ticket, "communication_type": "Communication"},
            "name",
            order_by="creation desc",
        )
        run = self.start_run()
        self.assertEqual(
            frappe.db.get_value(SUMMARY, self.ticket, "state"), "Generating"
        )
        self.add_emails(1)  # after the run started: not read
        self.complete(run)

        summary = frappe.get_doc(SUMMARY, self.ticket)
        customer = frappe.db.get_value("Contact", self.customer["contact"], "full_name")
        self.assertEqual(summary.summary, f"{customer} waits for a refund.")
        self.assertEqual(
            (summary.state, summary.run, summary.pending_run, summary.emails_read),
            ("Ready", run, None, self.emails + 3),
        )
        self.assertEqual(summary.last_email_read, last)
        self.assertIsNotNone(summary.generated_on)
        self.assertEqual(self.states(), ["Generating", "Ready"])
        frappe.set_user(self.agent)
        self.assertEqual(get_summary(self.ticket)["new_emails"], 1)

    def test_a_run_skips_while_one_is_pending(self):
        self.assertTrue(start(self.ticket))
        self.assertFalse(start(self.ticket))
        self.run_job()
        self.assertFalse(start(self.ticket))
        self.assertEqual(self.jobs(), 1)

    def test_failure_keeps_the_old_text(self):
        frappe.get_doc(
            doctype=SUMMARY, ticket=self.ticket, summary="Old text", run="old-run"
        ).insert()
        for output, reason in (("   ", "done"), ("Half a summary", "error")):
            self.answer = flow_answer(output, reason)
            self.complete(self.start_run())
            summary = frappe.get_doc(SUMMARY, self.ticket)
            self.assertEqual(
                (summary.state, summary.summary, summary.run, summary.pending_run),
                ("Failed", "Old text", "old-run", None),
            )
        self.assertEqual(self.states()[-1], "Failed")

    def test_a_run_that_does_not_start_fails(self):
        def down(*args):
            raise DaemonError(503, "down")

        self.answer = down
        self.start_run()
        self.assertEqual(frappe.db.get_value(SUMMARY, self.ticket, "state"), "Failed")
        self.assertEqual(self.states(), ["Generating", "Failed"])

    def test_emails_that_came_in_during_the_run_start_the_next_one(self):
        run = self.start_run()
        self.add_emails(3)
        self.complete(run)
        self.assertEqual(
            frappe.db.get_value(SUMMARY, self.ticket, "state"), "Generating"
        )
        self.assertEqual(self.jobs(), 2)

        # a manual-only site never re-runs by itself
        self.set_settings(autogenerate_summary=0)
        run = self.run_job()
        self.add_emails(3)
        self.complete(run)
        self.assertEqual(frappe.db.get_value(SUMMARY, self.ticket, "state"), "Ready")
        self.assertEqual(self.jobs(), 2)

    def test_a_stuck_run_is_failed(self):
        start(self.ticket)
        summary = frappe.get_doc(SUMMARY, self.ticket)
        # queued a moment ago: the job will start it
        self.assertFalse(is_stuck(summary))

        summary.db_set("pending_run", "missing-run")
        self.assertTrue(is_stuck(summary))
        self.assertEqual((summary.state, summary.pending_run), ("Failed", None))

        self.run_job()  # a Failed row starts nothing
        self.assertIsNone(frappe.db.get_value(SUMMARY, self.ticket, "pending_run"))
        start(self.ticket)
        self.run_job()
        summary.reload()
        self.assertFalse(is_stuck(summary))
        frappe.db.set_value(
            "Flow Run",
            summary.pending_run,
            "creation",
            add_to_date(now_datetime(), minutes=-6),
        )
        frappe.set_user(self.agent)
        data = get_summary(self.ticket)  # the ticket page finds it stuck
        self.assertEqual(data["summary"]["state"], "Failed")
        self.assertIsNone(frappe.db.get_value(SUMMARY, self.ticket, "pending_run"))

        # a trigger on a stuck row starts again
        frappe.set_user("Administrator")
        frappe.db.set_value(SUMMARY, self.ticket, "state", "Generating")
        frappe.db.set_value(
            SUMMARY,
            self.ticket,
            "modified",
            add_to_date(now_datetime(), minutes=-6),
            update_modified=False,
        )
        self.assertTrue(start(self.ticket))

    def test_the_summary_is_deleted_with_its_ticket(self):
        start(self.ticket)
        frappe.delete_doc("HD Ticket", self.ticket, force=True)
        self.assertFalse(frappe.db.exists(SUMMARY, self.ticket))

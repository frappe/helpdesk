from contextlib import nullcontext
from unittest.mock import patch

import frappe
from frappe.flow.daemon.client import DaemonClient, DaemonError
from frappe.flow.lib.session import call_on_complete
from frappe.flow.tests.test_fake_daemon import FakeDaemon
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk.ai.agents import SUMMARIZER, get_agents
from helpdesk.ai.summary import (
    EVENT,
    STUCK_AFTER_MINUTES,
    SUMMARY,
    email_count,
    get_summary,
    is_stuck,
    run_summary,
    start,
    summarize,
    triggers_paused,
)
from helpdesk.helpdesk.doctype.hd_ticket.api import merge_ticket, split_ticket
from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE
from helpdesk.test_utils import (
    add_comment,
    add_message,
    create_agent,
    flow_answer,
    make_contact,
    make_flow_model,
    make_team,
    make_ticket,
    unique_email,
    unique_name,
)


class TestTicketSummary(IntegrationTestCase):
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
        self.enqueue = self.enterContext(patch("helpdesk.ai.summary.frappe.enqueue"))
        self.published = self.enterContext(patch("helpdesk.ai.summary.publish_event"))
        model = make_flow_model()
        # migrate syncs it; a full save here races other runs on the same site
        if not frappe.db.exists("Flow Agent", SUMMARIZER):
            get_agents()[0].sync()
        # e2e specs on this site switch its model and disable theirs
        frappe.db.set_value("Flow Agent", SUMMARIZER, {"model": model, "enabled": 1})
        self.settings = self.enterContext(patch("helpdesk.ai.summary.settings"))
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
            c.args[:1] == ("helpdesk.ai.summary.run_summary",)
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

    def test_the_summary_is_deleted_with_its_ticket(self):
        start(self.ticket)
        frappe.delete_doc("HD Ticket", self.ticket, force=True)
        self.assertFalse(frappe.db.exists(SUMMARY, self.ticket))

    def test_n_new_emails_start_a_run(self):
        self.make_summary()
        add_comment(self.ticket, "Internal notes never count")
        self.add_emails(2, triggers=True)
        self.assertEqual(self.jobs(), 0)
        self.add_emails(1, triggers=True)
        self.assertEqual(self.jobs(), 1)
        self.assertEqual(
            frappe.db.get_value(SUMMARY, self.ticket, "state"), "Generating"
        )

    def test_no_trigger_fires_when_turned_off(self):
        self.set_settings(autogenerate_summary=0, summary_on_resolve=1)
        self.add_emails(3, triggers=True)
        self.assertEqual(self.jobs(), 0)

        self.set_settings(summary_enabled=0, summary_on_resolve=1)
        self.add_emails(3, triggers=True)
        self.set_status("Resolved")
        self.assertEqual(self.jobs(), 0)
        self.assertFalse(frappe.db.exists(SUMMARY, self.ticket))

    def test_resolve_runs_on_every_ticket_when_after_n_is_off(self):
        self.set_settings(autogenerate_summary=0, summary_on_resolve=1)
        self.add_emails(1)
        self.set_status("Resolved")  # 1 email, no summary
        self.assertEqual(self.jobs(), 1)

        self.set_settings(autogenerate_summary=0, summary_on_resolve=0)
        other = make_ticket(raised_by=self.customer["email"]).name
        self.make_summary(other)
        self.set_status("Resolved", other)
        self.assertEqual(self.jobs(other), 0)

    def test_resolve_uses_n_when_after_n_is_on(self):
        self.set_settings(summary_on_resolve=1)
        self.add_emails(1)
        self.set_status("Resolved")  # 1 of N=3 emails, no summary
        self.assertEqual(self.jobs(), 0)

        long = make_ticket(raised_by=self.customer["email"]).name
        self.add_emails(3, ticket=long)
        self.set_status("Resolved", long)
        self.assertEqual(self.jobs(long), 1)

        short = make_ticket(raised_by=self.customer["email"]).name
        self.make_summary(short)
        self.set_status("Resolved", short)
        self.assertEqual(self.jobs(short), 1)

    def test_reopen_runs_at_once_when_after_n_is_on(self):
        self.make_summary()
        self.set_status("Resolved")  # "Update when resolved" is off
        self.assertEqual(self.jobs(), 0)
        self.set_status("Open")
        self.assertEqual(self.jobs(), 1)

        self.set_settings(autogenerate_summary=0)
        other = make_ticket(raised_by=self.customer["email"]).name
        self.make_summary(other)
        self.set_status("Resolved", other)
        self.set_status("Open", other)
        self.assertEqual(self.jobs(other), 0)

    def test_merge_reruns_the_target_once_and_never_the_source(self):
        source = make_ticket(raised_by=self.customer["email"]).name
        self.add_emails(3, ticket=source)
        self.make_summary(source)
        self.make_summary()
        merge_ticket(source, self.ticket)
        self.assertEqual((self.jobs(self.ticket), self.jobs(source)), (1, 0))
        self.assertEqual(frappe.db.get_value(SUMMARY, source, "summary"), "Old text")

        # a reply to the merged ticket moves to the target and never runs the source
        frappe.db.set_value(SUMMARY, self.ticket, "state", "Ready")
        self.add_emails(3, ticket=source, triggers=True)
        self.assertEqual(self.jobs(source), 0)
        self.assertEqual(self.jobs(self.ticket), 2)

    def test_a_trigger_during_a_run_starts_the_next_one(self):
        self.set_settings(summary_on_resolve=1)
        self.make_summary()
        run = self.start_run()
        self.set_status("Resolved")
        self.assertEqual(self.jobs(), 1)
        self.complete(run)
        self.assertEqual(
            frappe.db.get_value(SUMMARY, self.ticket, "state"), "Generating"
        )
        self.assertEqual(self.jobs(), 2)

    def test_a_source_merged_during_its_run_never_runs_again(self):
        source = make_ticket(raised_by=self.customer["email"]).name
        self.make_summary(source)
        # the merge note on the source is one new email
        self.set_settings(autogenerate_summary_after=1)
        self.daemon = FakeDaemon(answer=self.answer)
        start(source)
        run_summary(source)
        frappe.set_user("Administrator")
        run = frappe.db.get_value(SUMMARY, source, "pending_run")
        merge_ticket(source, self.ticket)
        self.complete(run)
        self.assertEqual(self.jobs(source), 1)
        self.assertEqual(frappe.db.get_value(SUMMARY, source, "state"), "Ready")

    def test_merge_into_a_ticket_without_a_summary_follows_the_normal_rules(self):
        source = make_ticket(raised_by=self.customer["email"]).name
        merge_ticket(source, self.ticket)  # two emails: under N
        self.assertEqual(self.jobs(), 0)

        source = make_ticket(raised_by=self.customer["email"]).name
        self.add_emails(3, ticket=source)
        merge_ticket(source, self.ticket)
        self.assertEqual(self.jobs(), 1)

    def test_split_reruns_both_tickets_when_one_had_a_summary(self):
        self.add_emails(1)
        self.make_summary()
        email = frappe.get_all(
            "Communication",
            {"reference_name": self.ticket, "communication_type": "Communication"},
            pluck="name",
            order_by="creation desc",
            limit=1,
        )[0]
        new = split_ticket("Split off", email)
        self.assertEqual((self.jobs(self.ticket), self.jobs(new)), (1, 1))

    def test_split_with_the_feature_off_lowers_emails_read(self):
        self.add_emails(3)
        self.make_summary()
        self.set_settings(summary_enabled=0)
        email = frappe.get_all(
            "Communication",
            {"reference_name": self.ticket, "communication_type": "Communication"},
            pluck="name",
            order_by="creation desc",
            limit=3,
        )[-1]
        split_ticket("Split off", email)
        self.assertEqual(
            frappe.db.get_value(SUMMARY, self.ticket, "emails_read"),
            email_count(self.ticket),
        )
        self.set_settings()
        self.add_emails(3, triggers=True)
        self.assertEqual(self.jobs(self.ticket), 1)

    def test_split_without_a_summary_follows_the_normal_rules(self):
        self.add_emails(1)
        email = frappe.get_all(
            "Communication",
            {"reference_name": self.ticket, "communication_type": "Communication"},
            pluck="name",
            order_by="creation desc",
            limit=1,
        )[0]
        new = split_ticket("Split off", email)
        self.assertEqual(self.jobs(), 0)
        self.assertFalse(frappe.db.exists(SUMMARY, new))

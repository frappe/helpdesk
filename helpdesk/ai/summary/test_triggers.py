import frappe
from frappe.flow.tests.test_fake_daemon import FakeDaemon

from helpdesk.ai.summary.run import SUMMARY, email_count, run_summary, start
from helpdesk.ai.summary.test_run import SummaryTestCase
from helpdesk.helpdesk.doctype.hd_ticket.api import merge_ticket, split_ticket
from helpdesk.test_utils import add_comment, make_ticket


class TestSummaryTriggers(SummaryTestCase):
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

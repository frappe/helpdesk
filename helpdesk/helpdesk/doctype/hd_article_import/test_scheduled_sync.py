from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from helpdesk.article_import.scheduled_sync import sync_due_import
from helpdesk.article_import.tests.fake_site import FakeSite
from helpdesk.helpdesk.doctype.hd_article_import import hd_article_import
from helpdesk.test_utils import make_article_category, make_article_import


class TestScheduledSync(IntegrationTestCase):
    def setUp(self):
        FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the site's own imports would be due too
        frappe.db.set_value(
            "HD Article Import", {}, {"auto_sync": "Off", "status": "Completed"}
        )
        self.category = make_article_category("Imported").name

    def test_a_new_import_syncs_weekly(self):
        auto_sync = frappe.get_meta("HD Article Import").get_field("auto_sync")
        self.assertEqual(auto_sync.default, "Weekly")

    def test_only_due_imports_are_synced(self):
        for auto_sync, days, is_due in (
            ("Weekly", 8, True),
            ("Weekly", 2, False),
            ("Daily", 2, True),
            ("Daily", 0, False),
            ("Off", 30, False),
        ):
            with self.subTest(auto_sync=auto_sync, days=days):
                name = self.make_import_synced_days_ago(auto_sync, days)
                self.assertEqual(
                    self.sync_due_and_get_queued_import(), name if is_due else None
                )
                frappe.db.set_value(
                    "HD Article Import", name, {"auto_sync": "Off", "status": ""}
                )

    def test_one_import_syncs_at_a_time_the_longest_due_first(self):
        self.make_import_synced_days_ago("Daily", 2)
        longest = self.make_import_synced_days_ago("Weekly", 9)
        self.assertEqual(self.sync_due_and_get_queued_import(), longest)
        with patch.object(hd_article_import, "is_job_enqueued", return_value=True):
            self.assertEqual(self.sync_due_and_get_queued_import(), longest)

    def test_a_failed_sync_lets_the_others_go_first(self):
        failed = self.make_import_synced_days_ago("Weekly", 9)
        other = self.make_import_synced_days_ago("Daily", 2)
        self.assertEqual(self.sync_due_and_get_queued_import(), failed)
        frappe.get_doc("HD Article Import", failed).finish("Failed", error="Blocked")
        self.assertEqual(self.sync_due_and_get_queued_import(), other)

    def test_a_sync_whose_job_is_gone_does_not_hold_up_the_others(self):
        self.make_import_synced_days_ago("Off", 3, status="Syncing")
        due = self.make_import_synced_days_ago("Weekly", 8)
        with patch.object(hd_article_import, "is_job_enqueued", return_value=False):
            self.assertEqual(self.sync_due_and_get_queued_import(), due)

    def test_a_sync_that_ran_out_of_time_continues_at_the_next_one(self):
        name = self.make_stopped_import("time_limit")
        self.assertEqual(self.sync_due_and_get_queued_import(), name)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])

    def test_a_sync_the_site_slowed_down_continues_at_the_next_one(self):
        name = self.make_stopped_import("rate_limited")
        self.assertEqual(self.sync_due_and_get_queued_import(), name)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])

    def test_a_sync_paused_by_hand_starts_over_at_the_next_one(self):
        name = self.make_stopped_import("cancelled")
        self.assertEqual(self.sync_due_and_get_queued_import(), name)
        self.assertFalse(self.enqueue.call_args.kwargs["resume"])

    def test_an_import_that_never_synced_waits_a_full_interval(self):
        self.make_import_synced_days_ago("Weekly", None)
        self.assertIsNone(self.sync_due_and_get_queued_import())
        old = self.make_import_synced_days_ago("Weekly", None)
        self.set_without_touching_modified(old, creation=add_days(now_datetime(), -8))
        self.assertEqual(self.sync_due_and_get_queued_import(), old)

    def sync_due_and_get_queued_import(self) -> str | None:
        sync_due_import()
        return frappe.db.get_value("HD Article Import", {"status": "Queued"})

    def make_stopped_import(self, reason: str) -> str:
        return self.make_import_synced_days_ago(
            "Weekly", 8, status="Stopped", stopped_reason=reason, pages_crawled=3
        )

    def make_import_synced_days_ago(
        self, auto_sync: str, days_since_sync: int | None, **values
    ) -> str:
        url = f"https://example.com/{frappe.generate_hash()}"
        name = make_article_import(
            self.category, url, auto_sync=auto_sync, **values
        ).name
        synced_on = None
        if days_since_sync is not None:
            synced_on = add_days(now_datetime(), -days_since_sync)
        self.set_without_touching_modified(
            name,
            last_synced_on=synced_on,
            modified=add_days(now_datetime(), -(days_since_sync or 8)),
        )
        return name

    def set_without_touching_modified(self, name: str, **values):
        frappe.db.set_value("HD Article Import", name, values, update_modified=False)

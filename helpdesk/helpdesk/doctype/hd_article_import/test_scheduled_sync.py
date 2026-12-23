from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from helpdesk.article_import.tests.fake_site import FakeSite
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    sync_due_import,
)
from helpdesk.test_utils import make_article_category, make_article_import

ARTICLE_IMPORT = "HD Article Import"
IS_JOB_ENQUEUED = (
    "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.is_job_enqueued"
)


class TestScheduledSync(IntegrationTestCase):
    def setUp(self):
        FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the site's own imports would be due too
        frappe.db.set_value(
            ARTICLE_IMPORT, {}, {"auto_sync": "Off", "status": "Completed"}
        )
        self.addCleanup(frappe.db.rollback)
        self.category = make_article_category("Imported").name

    def test_new_import_sync_weekly(self):
        self.assertEqual(
            frappe.get_meta(ARTICLE_IMPORT).get_field("auto_sync").default, "Weekly"
        )

    def test_only_import_due_are_synced(self):
        for auto_sync, days, is_due in (
            ("Weekly", 8, True),
            ("Weekly", 2, False),
            ("Daily", 2, True),
            ("Daily", 0, False),
            ("Off", 30, False),
        ):
            with self.subTest(auto_sync=auto_sync, days=days):
                name = self.article_import(auto_sync, days)
                self.assertEqual(self.synced(), name if is_due else None)
                frappe.db.set_value(
                    ARTICLE_IMPORT, name, {"auto_sync": "Off", "status": ""}
                )

    def test_one_import_syncs_at_a_time_the_longest_due_first(self):
        self.article_import("Daily", 2)
        longest = self.article_import("Weekly", 9)
        self.assertEqual(self.synced(), longest)
        with patch(IS_JOB_ENQUEUED, return_value=True):
            self.assertEqual(self.synced(), longest)

    def test_a_failed_sync_lets_the_others_go_first(self):
        failed = self.article_import("Weekly", 9)
        other = self.article_import("Daily", 2)
        self.assertEqual(self.synced(), failed)
        frappe.get_doc(ARTICLE_IMPORT, failed).finish("Failed", error="Blocked")
        self.assertEqual(self.synced(), other)

    def test_a_crawl_whose_job_is_gone_does_not_hold_up_the_others(self):
        self.article_import("Off", 3, status="Syncing")
        due = self.article_import("Weekly", 8)
        with patch(IS_JOB_ENQUEUED, return_value=False):
            self.assertEqual(self.synced(), due)

    def test_a_sync_that_ran_out_of_time_continues_at_the_next_one(self):
        name = self.stopped("time_limit")
        self.assertEqual(self.synced(), name)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])

    def test_a_sync_the_site_slowed_down_continues_at_the_next_one(self):
        name = self.stopped("rate_limited")
        self.assertEqual(self.synced(), name)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])

    def test_a_sync_stopped_by_hand_starts_over_at_the_next_one(self):
        name = self.stopped("cancelled")
        self.assertEqual(self.synced(), name)
        self.assertFalse(self.enqueue.call_args.kwargs["resume"])

    def test_a_import_that_never_synced_waits_a_full_interval(self):
        self.article_import("Weekly", None)
        self.assertIsNone(self.synced())
        old = self.article_import("Weekly", None)
        self.set_unmodified(old, creation=add_days(now_datetime(), -8))
        self.assertEqual(self.synced(), old)

    def synced(self) -> str | None:
        """The import the hourly job leaves queued."""
        sync_due_import()
        return frappe.db.get_value(ARTICLE_IMPORT, {"status": "Queued"})

    def stopped(self, reason: str) -> str:
        return self.article_import(
            "Weekly", 8, status="Stopped", stopped_reason=reason, pages_crawled=3
        )

    def article_import(
        self, auto_sync: str, days_since_sync: int | None, **values
    ) -> str:
        url = f"https://example.com/{frappe.generate_hash()}"
        name = make_article_import(
            self.category, url, auto_sync=auto_sync, **values
        ).name
        synced_on = days_since_sync is not None and add_days(
            now_datetime(), -days_since_sync
        )
        self.set_unmodified(
            name,
            last_synced_on=synced_on or None,
            modified=add_days(now_datetime(), -(days_since_sync or 8)),
        )
        return name

    def set_unmodified(self, name: str, **values):
        frappe.db.set_value(ARTICLE_IMPORT, name, values, update_modified=False)

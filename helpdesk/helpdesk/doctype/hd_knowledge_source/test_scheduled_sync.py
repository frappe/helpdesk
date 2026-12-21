from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source import (
    sync_due_sources,
)
from helpdesk.test_utils import make_article_category, make_knowledge_source


class TestScheduledSync(IntegrationTestCase):
    def setUp(self):
        self.enterContext(patch("frappe.enqueue"))
        self.category = make_article_category("Imported").name

    def source(self, auto_sync: str, days_since_sync: int | None, **values):
        url = f"https://example.com/{frappe.generate_hash()}"
        source = make_knowledge_source(
            self.category, url, auto_sync=auto_sync, **values
        )
        if days_since_sync is not None:
            source.db_set("last_synced_on", add_days(now_datetime(), -days_since_sync))
        return source.name

    def queued(self, *names) -> list[bool]:
        sync_due_sources()
        return [
            frappe.db.get_value("HD Knowledge Source", name, "status") == "Queued"
            for name in names
        ]

    def test_new_sources_sync_weekly(self):
        self.assertEqual(
            frappe.get_meta("HD Knowledge Source").get_field("auto_sync").default,
            "Weekly",
        )

    def test_only_sources_due_are_synced(self):
        names = (
            self.source("Weekly", 8),
            self.source("Weekly", 2),
            self.source("Daily", 2),
            self.source("Daily", 0),
            self.source("Off", 30),
        )
        self.assertEqual(self.queued(*names), [True, False, True, False, False])

    def test_a_source_that_never_synced_waits_a_full_interval(self):
        fresh = self.source("Weekly", None)
        old = self.source("Weekly", None)
        frappe.db.set_value(
            "HD Knowledge Source",
            old,
            "creation",
            add_days(now_datetime(), -8),
            update_modified=False,
        )
        self.assertEqual(self.queued(fresh, old), [False, True])

    def test_a_running_sync_is_left_alone(self):
        name = self.source(
            "Daily", 3, status="Crawling", job_id="hd_knowledge_source::x"
        )
        with patch(
            "helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source.is_job_enqueued",
            return_value=True,
        ):
            sync_due_sources()
        self.assertEqual(
            frappe.db.get_value("HD Knowledge Source", name, "status"), "Crawling"
        )

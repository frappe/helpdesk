from unittest.mock import patch

import frappe
from frappe.utils import add_to_date

from helpdesk.article_import.import_crawl import ImportCrawl
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    ArticleImportTestCase,
)
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import run_crawl
from helpdesk.test_utils import make_article_category

IS_JOB_ENQUEUED = (
    "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.is_job_enqueued"
)
GET_JOB = "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.get_job"
INDEX_JOB = "helpdesk.search.update_article_indexes"


class TestBusyBench(ArticleImportTestCase):
    """What other users and jobs do while an import waits or runs."""

    def test_a_queued_sync_stops_at_once(self):
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Stopped", "cancelled"),
        )

    def test_a_queued_sync_that_stops_leaves_the_queue(self):
        self.article_import.start_crawl()
        with patch(GET_JOB) as get_job:
            self.article_import.cancel_crawl()
        get_job.return_value.delete.assert_called_once()

    def test_a_job_that_waited_does_not_undo_a_cancel(self):
        self.crawl()
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.article_import.discard_unfinished_sync()
        self.crawl()
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Completed", None),
        )

    def test_a_job_that_waited_finds_its_import_deleted(self):
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.article_import.discard_unfinished_sync()
        run_crawl(self.article_import.name)
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )

    def test_an_import_whose_job_is_gone_can_be_deleted(self):
        self.article_import.start_crawl()
        frappe.db.set_value(
            "HD Article Import",
            self.article_import.name,
            "modified",
            add_to_date(None, minutes=-2),
            update_modified=False,
        )
        with patch(IS_JOB_ENQUEUED, return_value=False):
            self.article_import.reload().delete()
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )

    def test_a_row_changed_meanwhile_does_not_fail_the_sync(self):
        save_page = ImportCrawl.save_page
        conflicts = [frappe.QueryDeadlockError]

        def conflict_once(crawl, *args):
            if conflicts:
                raise conflicts.pop()
            save_page(crawl, *args)

        with (
            patch.object(ImportCrawl, "save_page", conflict_once),
            patch.object(frappe.db, "rollback"),
        ):
            pages = self.crawl()
        self.assertEqual(self.article_import.status, "Completed")
        self.assertTrue(pages[GUIDE].article)

    def test_drafts_go_to_the_category_the_import_has_when_they_are_made(self):
        moved_to = make_article_category("Moved").name
        read_site = ImportCrawl.read_site

        def move_then_read(crawl):
            frappe.db.set_value(
                "HD Article Import", self.article_import.name, "category", moved_to
            )
            return read_site(crawl)

        with patch.object(ImportCrawl, "read_site", move_then_read):
            article = self.import_guide()
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "category"), moved_to
        )

    def test_a_resync_stopped_and_continued_still_rereads_the_other_pages(self):
        article = self.import_guide()
        self.site.page(GUIDE, "<p>Upgrade it.</p>", "Guide")
        self.site.set_max_pages(1)
        self.crawl()
        # stopped by hand after the home page: the count then covers the earlier sync's pages too
        self.article_import.finish("Stopped", "cancelled")
        self.site.set_max_pages(10)
        self.article_import.start_crawl(resume=True)
        self.crawl(resume=True)
        self.assertIn("Upgrade", frappe.db.get_value("HD Article", article, "content"))

    def test_a_sync_queues_one_search_index_job(self):
        self.crawl()
        index_jobs = [
            call
            for call in self.enqueue.call_args_list
            if call.args[:1] == (INDEX_JOB,)
        ]
        self.assertEqual(len(index_jobs), 1)

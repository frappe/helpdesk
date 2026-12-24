from unittest.mock import patch

import frappe

from helpdesk.article_import.sync import ArticleImportSync
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    ArticleImportTestCase,
)
from helpdesk.helpdesk.doctype.hd_article_import import hd_article_import
from helpdesk.test_utils import article_index_jobs, make_article_category


class TestBusyBench(ArticleImportTestCase):
    """What other users and jobs do while an import waits or runs."""

    def test_a_queued_sync_pauses_at_once(self):
        self.article_import.start_sync()
        self.article_import.pause_sync()
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Stopped", "cancelled"),
        )

    def test_a_queued_sync_that_is_paused_leaves_the_queue(self):
        self.article_import.start_sync()
        with patch.object(hd_article_import, "get_job") as get_job:
            self.article_import.pause_sync()
        get_job.return_value.delete.assert_called_once()

    def test_a_job_that_waited_does_not_undo_a_discard(self):
        self.crawl()
        self.article_import.start_sync()
        self.article_import.pause_sync()
        self.article_import.discard_unfinished_sync()
        self.crawl()
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Completed", None),
        )

    def test_a_job_that_waited_finds_its_import_deleted(self):
        self.article_import.start_sync()
        self.article_import.pause_sync()
        self.article_import.discard_unfinished_sync()
        hd_article_import.run_sync(self.article_import.name)
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )

    def test_an_import_whose_job_is_gone_can_be_deleted(self):
        self.article_import.start_sync()
        self.lose_the_job()
        self.article_import.reload().delete()
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )

    def test_a_row_changed_meanwhile_does_not_fail_the_sync(self):
        save_page = ArticleImportSync.save_page
        conflicts = [frappe.QueryDeadlockError]

        def conflict_once(sync, *args):
            if conflicts:
                raise conflicts.pop()
            save_page(sync, *args)

        with (
            patch.object(ArticleImportSync, "save_page", conflict_once),
            patch.object(frappe.db, "rollback"),
        ):
            pages = self.crawl()
        self.assertEqual(self.article_import.status, "Completed")
        self.assertTrue(pages[GUIDE].article)

    def test_drafts_go_to_the_category_the_import_has_when_they_are_made(self):
        moved_to = make_article_category("Moved").name
        read_site = ArticleImportSync.read_site

        def move_then_read(sync):
            frappe.db.set_value(
                "HD Article Import", self.article_import.name, "category", moved_to
            )
            return read_site(sync)

        with patch.object(ArticleImportSync, "read_site", move_then_read):
            article = self.import_guide()
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "category"), moved_to
        )

    def test_a_resync_paused_and_continued_still_rereads_the_other_pages(self):
        article = self.import_guide()
        self.site.page(GUIDE, "<p>Upgrade it.</p>", "Guide")
        self.site.set_limits(max_pages=1)
        self.crawl()
        # paused by hand after the home page: the count then covers the earlier sync's pages too
        self.article_import.finish("Stopped", "cancelled")
        self.site.set_limits(max_pages=10)
        self.read_on()
        self.assertIn("Upgrade", frappe.db.get_value("HD Article", article, "content"))

    def test_a_sync_queues_one_search_index_job(self):
        self.crawl()
        self.assertEqual(len(article_index_jobs(self.enqueue)), 1)

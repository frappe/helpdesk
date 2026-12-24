import frappe

from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
    ArticleImportTestCase,
)
from helpdesk.patches import mark_out_of_sync_import_pages
from helpdesk.test_utils import make_article_feedback

NEW_TEXT = "<p>Install it with one command.</p>"


class TestPageStatus(ArticleImportTestCase):
    """A page whose edited article is behind the website."""

    def setUp(self):
        super().setUp()
        self.import_guide()
        self.article = self.edit_guide_article()
        self.site.page(GUIDE, NEW_TEXT, "Guide")
        self.crawl()

    def test_only_the_page_behind_the_website_is_out_of_sync(self):
        self.assertEqual(self.page(GUIDE).status, "Out of sync")
        self.assertEqual(self.page(HOME).status, "Synced")

    def test_a_failed_read_then_a_good_one_is_out_of_sync_again(self):
        self.site.add(GUIDE, "", status=500)
        self.assertEqual(self.crawl()[GUIDE].status, "Failed")
        self.site.page(GUIDE, NEW_TEXT, "Guide")
        self.assertEqual(self.crawl()[GUIDE].status, "Out of sync")

    def test_deleting_the_article_makes_the_page_synced(self):
        self.article.delete()
        page = self.page(GUIDE)
        self.assertEqual((page.status, page.article), ("Synced", None))

    def test_the_patch_marks_pages_that_were_only_listed_as_out_of_sync(self):
        name = self.page(GUIDE).name
        frappe.db.set_value("HD Article Import Page", name, "status", "Synced")
        mark_out_of_sync_import_pages.execute()
        mark_out_of_sync_import_pages.execute()
        self.assertEqual(self.page(GUIDE).status, "Out of sync")
        self.assertEqual(self.page(HOME).status, "Synced")


class TestDeletingAPage(ArticleImportTestCase):
    def test_deleting_a_page_deletes_its_untouched_draft(self):
        article = self.import_guide()
        self.page(GUIDE).delete()
        self.article_import.reload()
        self.assertFalse(frappe.db.exists("HD Article", article))
        self.assertEqual(self.article_import.pages_crawled, 1)

    def test_deleting_a_page_keeps_an_article_someone_published(self):
        article = self.import_guide()
        frappe.db.set_value("HD Article", article, "status", "Published")
        self.page(GUIDE).delete()
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_deleting_a_page_deletes_a_draft_that_has_feedback(self):
        article = self.import_guide()
        make_article_feedback(article, 1)
        self.page(GUIDE).delete()
        self.assertFalse(frappe.db.exists("HD Article", article))

    def test_a_page_is_not_deleted_during_a_sync(self):
        self.import_guide()
        self.article_import.start_sync()
        self.assertRaises(frappe.ValidationError, self.page(GUIDE).delete)

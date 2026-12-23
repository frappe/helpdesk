import frappe

from helpdesk.docs_import.tests.source_test_case import GUIDE, DocsImportTestCase


class TestDeletingAPage(DocsImportTestCase):
    def test_deleting_a_page_deletes_its_untouched_draft(self):
        article = self.import_guide()
        self.page(GUIDE).delete()
        self.source.reload()
        self.assertFalse(frappe.db.exists("HD Article", article))
        self.assertEqual(self.source.pages_crawled, 1)

    def test_deleting_a_page_keeps_an_article_someone_published(self):
        article = self.import_guide()
        frappe.db.set_value("HD Article", article, "status", "Published")
        self.page(GUIDE).delete()
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_deleting_a_page_deletes_a_draft_that_has_feedback(self):
        article = self.import_guide()
        frappe.get_doc(
            {"doctype": "HD Article Feedback", "article": article, "feedback": 1}
        ).insert(ignore_permissions=True)
        self.page(GUIDE).delete()
        self.assertFalse(frappe.db.exists("HD Article", article))

    def test_a_page_is_not_deleted_during_a_sync(self):
        self.import_guide()
        self.source.start_crawl()
        self.assertRaises(frappe.ValidationError, self.page(GUIDE).delete)

import frappe

from helpdesk.api.knowledge_source import retry_page
from helpdesk.knowledge_source.tests.source_test_case import (
    GUIDE,
    HOME,
    KnowledgeSourceTestCase,
)


class TestRetryPage(KnowledgeSourceTestCase):
    def setUp(self):
        super().setUp()
        self.site.add(GUIDE, "", status=404)
        self.crawl()

    def test_a_page_that_answers_again_is_drafted(self):
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.assertIsNone(self.retry())
        page = self.page(GUIDE)
        self.assertEqual((page.change_status, page.error), ("New", None))
        self.assertEqual(
            frappe.db.get_value(
                "HD Article", page.article, ["title", "category", "status"]
            ),
            ("Guide", self.category, "Draft"),
        )

    def test_only_the_page_is_read(self):
        self.site.requested.clear()
        self.retry()
        self.assertNotIn(f"{HOME}/", self.site.requested)

    def test_a_page_that_still_fails_says_why(self):
        self.assertEqual(self.retry(), "not_found")
        page = self.page(GUIDE)
        self.assertEqual((page.change_status, page.article), ("Failed", None))

    def test_an_earlier_article_is_not_drafted_twice(self):
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        article = self.import_guide()
        self.site.add(GUIDE, "", status=500)
        self.crawl()
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.assertIsNone(self.retry())
        page = self.page(GUIDE)
        self.assertEqual((page.change_status, page.article), ("Unchanged", article))

    def test_no_page_is_retried_during_a_crawl(self):
        self.source.start_crawl()
        with self.assertRaises(frappe.ValidationError):
            self.retry()

    def retry(self) -> str | None:
        return retry_page(self.page(GUIDE).name)

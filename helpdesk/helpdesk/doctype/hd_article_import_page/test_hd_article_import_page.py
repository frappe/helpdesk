import frappe

from helpdesk.api import article_import as api
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
    ArticleImportTestCase,
)
from helpdesk.test_utils import make_article_feedback

GONE = f"{HOME}/gone"


class TestPageList(ArticleImportTestCase):
    """The part of an import's pages that its list asks for."""

    def setUp(self):
        super().setUp()
        links = '<a href="/guide">Guide</a><a href="/gone">Gone</a>'
        self.site.page(f"{HOME}/", links, "Home")
        self.crawl()

    def listed(self, **asked) -> list[str]:
        pages = api.get_pages(self.article_import.name, **asked)
        return [page.url.rstrip("/") for page in pages]

    def test_unread_pages_come_first(self):
        self.assertEqual(self.listed(), [GONE, HOME, GUIDE])

    def test_the_list_comes_a_part_at_a_time(self):
        self.assertEqual(self.listed(page_length=2), [GONE, HOME])

    def test_a_search_finds_pages_by_title_or_address(self):
        self.assertEqual(self.listed(search="Guide"), [GUIDE])
        self.assertEqual(self.listed(search="gone"), [GONE])

    def test_a_page_is_listed_under_the_status_it_shows(self):
        self.edit_guide_article()
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        self.crawl()
        self.assertEqual(self.listed(status="Out of sync"), [GUIDE])
        self.assertEqual(self.listed(status="Synced"), [HOME])
        self.assertEqual(self.listed(status="Failed"), [GONE])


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

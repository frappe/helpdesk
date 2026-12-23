from helpdesk.api.article_import import skip_page
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    ArticleImportTestCase,
)


class TestSkipPage(ArticleImportTestCase):
    def setUp(self):
        super().setUp()
        self.site.add(GUIDE, "", status=404)
        self.crawl()
        skip_page(self.page(GUIDE).name)
        self.article_import.reload()

    def test_the_page_no_longer_counts_as_failed(self):
        self.assertIsNone(self.page(GUIDE))
        self.assertEqual(self.article_import.pages_failed, 0)

    def test_its_address_joins_the_skip_paths(self):
        self.assertEqual(self.article_import.exclude_paths, "docs.example.com/guide$")

    def test_a_later_sync_does_not_read_it(self):
        self.site.requested.clear()
        pages = self.crawl()
        self.assertNotIn(GUIDE, self.site.requested)
        self.assertNotIn(GUIDE, pages)

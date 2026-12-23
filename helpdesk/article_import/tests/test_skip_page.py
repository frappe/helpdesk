from helpdesk.api.article_import import skip_page
from helpdesk.article_import.scope import SkipRules
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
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

    def test_a_skipped_page_takes_no_other_page_along(self):
        rules = SkipRules(("docs.example.com/$", "docs.example.com/guide$"))
        same_pages = (f"{HOME}/", GUIDE, f"{GUIDE}/", f"{GUIDE}.html")
        other_pages = (f"{GUIDE}book", f"{GUIDE}/setup", f"{HOME}/about")
        self.assertTrue(all(rules.skips(url) for url in same_pages))
        self.assertFalse(any(rules.skips(url) for url in other_pages))

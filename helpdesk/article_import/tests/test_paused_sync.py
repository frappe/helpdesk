from unittest.mock import PropertyMock, patch

import frappe

from helpdesk.article_import.import_crawl import ImportCrawl
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
    ArticleImportTestCase,
)
from helpdesk.article_import.tests.test_discovery import XML, urlset
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    HDArticleImport,
)

SITEMAP = f"{HOME}/sitemap.xml"
LISTED = f"{HOME}/listed"
NEW = f"{HOME}/new"


class TestPausedSync(ArticleImportTestCase):
    """A sync stopped by hand after its first page, on a site whose sitemap lists one more."""

    def setUp(self):
        super().setUp()
        self.site.add(SITEMAP, urlset(LISTED), XML)
        self.site.page(LISTED, "<p>Listed.</p>", "Listed")
        self.stop_after(pages=1)

    def test_a_stopped_sync_makes_no_drafts(self):
        self.assertEqual(
            (
                self.article_import.status,
                self.article_import.stopped_reason,
                self.article_import.pages_crawled,
            ),
            ("Stopped", "cancelled", 1),
        )
        self.assertEqual(self.drafts(), 0)

    def test_continuing_to_the_end_drafts_every_page(self):
        pages = self.read_on()
        self.assertEqual(set(pages), {HOME, LISTED})
        self.assertEqual((self.article_import.drafts_created, self.drafts()), (2, 2))

    def test_continuing_does_not_ask_for_the_page_list_again(self):
        self.site.requested.clear()
        self.read_on()
        self.assertNotIn(SITEMAP, self.site.requested)
        self.assertIn(LISTED, self.site.requested)

    def test_a_page_the_site_does_not_list_is_not_read(self):
        self.read_on()
        self.assertNotIn(GUIDE, self.site.requested)
        self.assertEqual(self.article_import.pages_crawled, 2)

    def test_a_page_read_by_hand_waits_for_its_draft(self):
        ImportCrawl(self.article_import).retry_page(GUIDE)
        self.assertIsNone(self.page(GUIDE).article)

    def test_cancelling_a_first_import_removes_it(self):
        self.article_import.discard_unfinished_sync()
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )
        self.assertFalse(
            frappe.db.exists(
                "HD Article Import Page", {"article_import": self.article_import.name}
            )
        )

    def test_cancelling_a_later_sync_keeps_the_drafts_made_before(self):
        self.read_on()
        self.site.add(SITEMAP, urlset(NEW, LISTED), XML)
        self.site.page(NEW, "<p>New.</p>", "New")
        self.article_import.start_crawl()
        self.stop_after(pages=2)
        self.assertIsNotNone(self.page(NEW))
        self.article_import.discard_unfinished_sync()
        self.article_import.reload()
        self.assertEqual((self.article_import.status, self.drafts()), ("Completed", 2))
        self.assertIsNone(self.page(NEW))

    def test_an_import_that_is_not_stopped_cannot_be_cancelled(self):
        self.read_on()
        self.assertRaises(
            frappe.ValidationError, self.article_import.discard_unfinished_sync
        )

    def stop_after(self, pages: int):
        is_cancelled = PropertyMock(side_effect=[False] * (pages + 1) + [True])
        with (
            self.site.settings(concurrent_requests=1),
            patch.object(HDArticleImport, "is_cancel_requested", is_cancelled),
        ):
            self.crawl()

    def read_on(self) -> dict:
        self.article_import.start_crawl(resume=True)
        return self.crawl(resume=True)

    def drafts(self) -> int:
        return frappe.db.count(
            "HD Article Import Page",
            {"article_import": self.article_import.name, "article": ("is", "set")},
        )

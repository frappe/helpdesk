from unittest.mock import PropertyMock, patch

import frappe

from helpdesk.article_import.sync import ArticleImportSync
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
    ArticleImportTestCase,
)
from helpdesk.article_import.tests.fake_site import XML, urlset
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    HDArticleImport,
)

SITEMAP = f"{HOME}/sitemap.xml"
LISTED = f"{HOME}/listed"
NEW = f"{HOME}/new"


class TestPausedSync(ArticleImportTestCase):
    """A sync paused by hand after its first page, on a site whose sitemap lists one more."""

    def setUp(self):
        super().setUp()
        self.site.add(SITEMAP, urlset(LISTED), XML)
        self.site.page(LISTED, "<p>Listed.</p>", "Listed")
        self.pause_after(pages=1)

    def test_a_paused_sync_makes_no_drafts(self):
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
        ArticleImportSync(self.article_import).retry_page(GUIDE)
        self.assertIsNone(self.page(GUIDE).article)

    def test_discarding_a_first_import_removes_it(self):
        self.article_import.discard_unfinished_sync()
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )
        self.assertFalse(
            frappe.db.exists(
                "HD Article Import Page", {"article_import": self.article_import.name}
            )
        )

    def test_discarding_a_later_sync_keeps_the_drafts_made_before(self):
        self.read_on()
        self.site.add(SITEMAP, urlset(NEW, LISTED), XML)
        self.site.page(NEW, "<p>New.</p>", "New")
        self.article_import.start_sync()
        self.pause_after(pages=2)
        self.assertIsNotNone(self.page(NEW))
        self.article_import.discard_unfinished_sync()
        self.article_import.reload()
        self.assertEqual((self.article_import.status, self.drafts()), ("Completed", 2))
        self.assertIsNone(self.page(NEW))

    def test_a_sync_that_is_not_paused_cannot_be_discarded(self):
        self.read_on()
        self.assertRaises(
            frappe.ValidationError, self.article_import.discard_unfinished_sync
        )

    def pause_after(self, pages: int):
        is_pause_requested = PropertyMock(side_effect=[False] * (pages + 1) + [True])
        with patch.object(HDArticleImport, "is_pause_requested", is_pause_requested):
            self.crawl()

    def drafts(self) -> int:
        return frappe.db.count(
            "HD Article Import Page",
            {"article_import": self.article_import.name, "article": ("is", "set")},
        )

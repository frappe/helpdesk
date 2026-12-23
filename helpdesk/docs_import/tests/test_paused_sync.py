from unittest.mock import PropertyMock, patch

import frappe

from helpdesk.docs_import.source_crawl import SourceCrawl
from helpdesk.docs_import.tests.source_test_case import GUIDE, HOME, DocsImportTestCase
from helpdesk.docs_import.tests.test_discovery import XML, urlset
from helpdesk.helpdesk.doctype.hd_docs_import.hd_docs_import import HDDocsImport

SITEMAP = f"{HOME}/sitemap.xml"
LISTED = f"{HOME}/listed"


class TestPausedSync(DocsImportTestCase):
    """A sync stopped by hand after its first page, on a site whose sitemap lists one more."""

    def setUp(self):
        super().setUp()
        self.site.add(SITEMAP, urlset(LISTED), XML)
        self.site.page(LISTED, "<p>Listed.</p>", "Listed")
        self.stop_after_the_first_page()

    def test_a_stopped_sync_makes_no_drafts(self):
        self.assertEqual(
            (self.source.status, self.source.stopped_reason, self.source.pages_crawled),
            ("Stopped", "cancelled", 1),
        )
        self.assertEqual(self.drafts(), 0)

    def test_continuing_to_the_end_drafts_every_page(self):
        pages = self.read_on()
        self.assertEqual(set(pages), {HOME, LISTED})
        self.assertEqual((self.source.drafts_created, self.drafts()), (2, 2))

    def test_continuing_does_not_ask_for_the_page_list_again(self):
        self.site.requested.clear()
        self.read_on()
        self.assertNotIn(SITEMAP, self.site.requested)
        self.assertIn(LISTED, self.site.requested)

    def test_a_page_the_site_does_not_list_is_not_read(self):
        self.read_on()
        self.assertNotIn(GUIDE, self.site.requested)
        self.assertEqual(self.source.pages_crawled, 2)

    def test_a_page_read_by_hand_waits_for_its_draft(self):
        SourceCrawl(self.source).retry_page(GUIDE)
        self.assertIsNone(self.page(GUIDE).article)

    def stop_after_the_first_page(self):
        is_cancelled = PropertyMock(side_effect=[False, False, True])
        with (
            self.site.settings(concurrent_requests=1),
            patch.object(HDDocsImport, "is_cancel_requested", is_cancelled),
        ):
            self.crawl()

    def read_on(self) -> dict:
        self.source.start_crawl(resume=True)
        return self.crawl(resume=True)

    def drafts(self) -> int:
        return frappe.db.count(
            "HD Imported Page",
            {"source": self.source.name, "article": ("is", "set")},
        )

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api import knowledge_source as api
from helpdesk.helpdesk.doctype.hd_crawled_page.hd_crawled_page import HDCrawledPage
from helpdesk.helpdesk.doctype.hd_knowledge_source import hd_knowledge_source
from helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source import run_crawl
from helpdesk.knowledge_source.tests.fake_site import FakeSite
from helpdesk.notifications import notify_sync_failed as notify
from helpdesk.test_utils import make_article_category, make_knowledge_source

HOME = "https://docs.example.com"
GUIDE = "https://docs.example.com/guide"


class KnowledgeSourceTestCase(IntegrationTestCase):
    """A source whose fake site has a home page and a guide."""

    def setUp(self):
        # a website is imported once, so each test starts without the last one's
        self.addCleanup(frappe.db.rollback)
        self.site = FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the job commits per page; the test's rollback must still undo it
        self.enterContext(patch.object(frappe.db, "commit"))
        self.notify = self.enterContext(
            patch(f"{hd_knowledge_source.__name__}.notify_sync_failed", wraps=notify)
        )
        self.site.page(f"{HOME}/", '<a href="/guide">Guide</a>', "Home")
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.category = make_article_category("Imported").name
        self.source = make_knowledge_source(self.category)

    def crawl(self, resume: bool = False) -> dict:
        run_crawl(self.source.name, resume)
        self.source.reload()
        pages = frappe.get_all(
            "HD Crawled Page", filters={"source": self.source.name}, pluck="name"
        )
        return {
            # the home page answers at HOME with a slash
            page.url.rstrip("/"): page
            for page in (frappe.get_doc("HD Crawled Page", name) for name in pages)
        }

    def import_guide(self) -> str:
        self.crawl()
        return self.page(GUIDE).article

    def needs_review(self, url: str) -> bool:
        return next(
            page.needs_review
            for page in api.get_pages(self.source.name)
            if page.url == url
        )

    def page(self, url: str):
        return HDCrawledPage.at(self.source.name, url)

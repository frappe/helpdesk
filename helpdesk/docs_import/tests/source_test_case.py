from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api import docs_import as api
from helpdesk.docs_import.tests.fake_site import FakeSite
from helpdesk.helpdesk.doctype.hd_docs_import.hd_docs_import import run_crawl
from helpdesk.helpdesk.doctype.hd_imported_page.hd_imported_page import HDImportedPage
from helpdesk.test_utils import make_article_category, make_docs_import

HOME = "https://docs.example.com"
GUIDE = "https://docs.example.com/guide"


class DocsImportTestCase(IntegrationTestCase):
    """A source whose fake site has a home page and a guide."""

    def setUp(self):
        # a website is imported once, so each test starts without the last one's
        self.addCleanup(frappe.db.rollback)
        self.site = FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the job commits per page; the test's rollback must still undo it
        self.enterContext(patch.object(frappe.db, "commit"))
        self.site.page(f"{HOME}/", '<a href="/guide">Guide</a>', "Home")
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.category = make_article_category("Imported").name
        self.source = make_docs_import(self.category)

    def crawl(self, resume: bool = False) -> dict:
        run_crawl(self.source.name, resume)
        self.source.reload()
        pages = frappe.get_all(
            "HD Imported Page", filters={"source": self.source.name}, pluck="name"
        )
        return {
            # the home page answers at HOME with a slash
            page.url.rstrip("/"): page
            for page in (frappe.get_doc("HD Imported Page", name) for name in pages)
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
        return HDImportedPage.at(self.source.name, url)

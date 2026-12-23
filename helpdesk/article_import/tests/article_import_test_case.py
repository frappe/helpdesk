from unittest.mock import patch

import frappe
from frappe.model.document import Document
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date

from helpdesk.api import article_import as api
from helpdesk.article_import.tests.fake_site import FakeSite
from helpdesk.helpdesk.doctype.hd_article_import import hd_article_import
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    HDArticleImportPage,
)
from helpdesk.test_utils import make_article_category, make_article_import

HOME = "https://docs.example.com"
GUIDE = "https://docs.example.com/guide"


class ArticleImportTestCase(IntegrationTestCase):
    """An import whose fake site has a home page and a guide."""

    def setUp(self):
        self.site = FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the job commits per page; the test's rollback must still undo it
        self.enterContext(patch.object(frappe.db, "commit"))
        self.site.page(f"{HOME}/", '<a href="/guide">Guide</a>', "Home")
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.category = make_article_category("Imported").name
        self.article_import = make_article_import(self.category)

    def crawl(self, resume: bool = False) -> dict:
        hd_article_import.run_sync(self.article_import.name, resume)
        self.article_import.reload()
        pages = frappe.get_all(
            "HD Article Import Page",
            filters={"article_import": self.article_import.name},
            pluck="name",
        )
        return {
            # the home page answers at HOME with a slash
            page.url.rstrip("/"): page
            for page in (
                frappe.get_doc("HD Article Import Page", name) for name in pages
            )
        }

    def read_on(self) -> dict:
        self.article_import.start_sync(resume=True)
        return self.crawl(resume=True)

    def import_guide(self) -> str:
        self.crawl()
        return self.page(GUIDE).article

    def edit_guide_article(self) -> Document:
        article = frappe.get_doc("HD Article", self.page(GUIDE).article)
        article.content = "<p>Our own words.</p>"
        article.save()
        return article

    def lose_the_job(self):
        """The import's job left the queue without finishing, as when its worker dies."""
        frappe.db.set_value(
            "HD Article Import",
            self.article_import.name,
            "modified",
            add_to_date(None, minutes=-2),
            update_modified=False,
        )
        self.enterContext(
            patch.object(hd_article_import, "is_job_enqueued", return_value=False)
        )

    def needs_review(self, url: str) -> bool:
        return next(
            page.needs_review
            for page in api.get_pages(self.article_import.name)
            if page.url == url
        )

    def page(self, url: str):
        return HDArticleImportPage.find_by_url(self.article_import.name, url)

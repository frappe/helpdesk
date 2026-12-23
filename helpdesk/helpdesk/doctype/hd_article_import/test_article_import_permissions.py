from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api import article_import as api
from helpdesk.article_import.tests.fake_site import FakeSite
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import run_crawl
from helpdesk.test_utils import create_agent, make_article_category, make_article_import


class TestArticleImportAPI(IntegrationTestCase):
    def setUp(self):
        # a website is imported once, so each test starts without the last one's
        self.addCleanup(frappe.db.rollback)
        site = FakeSite(self)
        site.page("https://docs.example.com/", "<p>Welcome.</p>", "Home")
        self.enterContext(patch("frappe.enqueue"))
        # the job commits per page; the test's rollback must still undo it
        self.enterContext(patch.object(frappe.db, "commit"))
        self.manager = create_agent("kb_import_manager@test.com").name
        frappe.get_doc("User", self.manager).add_roles("Agent Manager")
        self.agent = create_agent("kb_import_agent@test.com").name
        category = make_article_category("Imported").name
        self.article_import = make_article_import(category).name
        self.addCleanup(frappe.set_user, "Administrator")

    def test_a_manager_creates_and_crawls_a_import(self):
        frappe.set_user(self.manager)
        name = api.create_import("https://docs.example.com/docs", "Imported")
        self.assertEqual(
            frappe.db.get_value("HD Article Import", name, "status"), "Queued"
        )

    def test_a_sync_writes_its_pages_as_the_manager_who_started_it(self):
        frappe.set_user(self.manager)
        run_crawl(self.article_import)
        page = frappe.get_doc(
            "HD Article Import Page", {"article_import": self.article_import}
        )
        self.assertEqual(
            frappe.db.get_value("HD Article", page.article, "owner"), self.manager
        )

    def test_an_agent_can_read_but_not_crawl(self):
        frappe.set_user(self.agent)
        self.assertEqual(
            api.get_import(self.article_import)["name"], self.article_import
        )
        self.assertEqual(api.get_pages(self.article_import), [])
        for call in (
            lambda: api.create_import("https://docs.example.com", "Imported"),
            lambda: api.find_import("https://docs.example.com"),
            lambda: api.has_markdown("https://docs.example.com"),
            lambda: api.start_crawl(self.article_import),
            lambda: api.cancel_crawl(self.article_import),
            lambda: api.retry_page("any page"),
        ):
            self.assertRaises(frappe.PermissionError, call)

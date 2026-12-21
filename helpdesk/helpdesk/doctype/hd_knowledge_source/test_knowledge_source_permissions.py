from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api import knowledge_source as api
from helpdesk.knowledge_source.tests.fake_site import FakeSite
from helpdesk.test_utils import (
    create_agent,
    make_article_category,
    make_knowledge_source,
)

MANAGER = "kb_import_manager@test.com"
AGENT = "kb_import_agent@test.com"


class TestKnowledgeSourceAPI(IntegrationTestCase):
    def setUp(self):
        # a website is imported once, so each test starts without the last one's
        self.addCleanup(frappe.db.rollback)
        FakeSite(self)
        self.enterContext(patch("frappe.enqueue"))
        create_agent(MANAGER)
        frappe.get_doc("User", MANAGER).add_roles("Agent Manager")
        create_agent(AGENT)
        category = make_article_category("Imported").name
        self.source = make_knowledge_source(category).name
        self.addCleanup(frappe.set_user, "Administrator")

    def test_a_manager_creates_and_crawls_a_source(self):
        frappe.set_user(MANAGER)
        name = api.create_source("https://docs.example.com/docs", "Imported")
        self.assertEqual(
            frappe.db.get_value("HD Knowledge Source", name, "status"), "Queued"
        )

    def test_an_agent_can_read_but_not_crawl(self):
        frappe.set_user(AGENT)
        self.assertEqual(api.get_source(self.source)["counts"], {})
        self.assertEqual(api.get_pages(self.source), [])
        for call in (
            lambda: api.create_source("https://docs.example.com", "Imported"),
            lambda: api.find_source("https://docs.example.com"),
            lambda: api.has_markdown("https://docs.example.com"),
            lambda: api.start_crawl(self.source),
            lambda: api.cancel_crawl(self.source),
        ):
            self.assertRaises(frappe.PermissionError, call)

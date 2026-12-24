import frappe

from helpdesk.api import article_import as api
from helpdesk.article_import.tests.article_import_test_case import (
    HOME,
    ArticleImportTestCase,
)
from helpdesk.test_utils import create_agent, make_agent_manager


class TestArticleImportPermissions(ArticleImportTestCase):
    def setUp(self):
        super().setUp()
        self.manager = make_agent_manager()
        self.agent = create_agent("kb_import_agent@test.com").name

    def test_a_manager_creates_and_syncs_an_import(self):
        with self.set_user(self.manager):
            name = api.create_import(f"{HOME}/docs", "Imported")
        self.assertEqual(
            frappe.db.get_value("HD Article Import", name, "status"), "Queued"
        )

    def test_a_sync_writes_its_pages_as_the_manager_who_started_it(self):
        with self.set_user(self.manager):
            article = self.import_guide()
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "owner"), self.manager
        )

    def test_an_agent_can_read_but_not_sync(self):
        name = self.article_import.name
        with self.set_user(self.agent):
            self.assertEqual(api.get_import(name)["name"], name)
            pages = frappe.get_list(
                "HD Article Import Page", filters={"article_import": name}
            )
            self.assertEqual(pages, [])
            for call in (
                lambda: api.create_import(HOME, "Imported"),
                lambda: api.find_import(HOME),
                lambda: api.has_markdown(HOME),
                lambda: api.start_sync(name),
                lambda: api.pause_sync(name),
                lambda: api.discard_unfinished_sync(name),
                lambda: api.retry_page("any page"),
                lambda: api.skip_page("any page"),
                lambda: api.update_article("any page"),
            ):
                self.assertRaises(frappe.PermissionError, call)

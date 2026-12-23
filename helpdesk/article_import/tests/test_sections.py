import frappe

from helpdesk.api import article_import as api
from helpdesk.article_import.scope import Scope, SkipRules
from helpdesk.article_import.sections import section_choice
from helpdesk.article_import.tests.article_import_test_case import (
    HOME,
    ArticleImportTestCase,
)
from helpdesk.test_utils import make_article_category

RAVEN = f"{HOME}/raven"
SITEMAP = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{0}</urlset>"""


class TestSections(ArticleImportTestCase):
    """An import that files each section of a website in a subcategory."""

    def setUp(self):
        super().setUp()
        self.pages = [
            f"{RAVEN}",
            f"{RAVEN}/install",
            f"{RAVEN}/channels",
            f"{HOME}/drive/upload",
            f"{HOME}/about",
        ]
        for url in self.pages:
            self.site.page(url, "<p>Words.</p>", url.rsplit("/", 1)[-1].title())
        self.list_pages()

    def category_of(self, url: str) -> frappe._dict:
        category = frappe.db.get_value("HD Article", self.page(url).article, "category")
        return frappe.db.get_value(
            "HD Article Category",
            category,
            ["name", "category_name", "parent_article_category"],
            as_dict=True,
        )

    def test_each_section_gets_a_subcategory(self):
        self.crawl()
        raven = self.category_of(f"{RAVEN}/install")
        self.assertEqual(
            (raven.category_name, raven.parent_article_category),
            ("Raven", self.category),
        )
        self.assertEqual(self.category_of(RAVEN).name, raven.name)
        self.assertEqual(
            self.category_of(f"{HOME}/drive/upload").category_name, "Drive"
        )

    def test_a_page_outside_a_section_stays_in_the_category(self):
        self.crawl()
        self.assertEqual(self.category_of(f"{HOME}/about").name, self.category)

    def test_an_import_that_is_not_sorted_keeps_one_category(self):
        self.article_import.db_set("group_by_section", 0)
        self.crawl()
        self.assertEqual(self.category_of(f"{RAVEN}/install").name, self.category)

    def test_a_new_page_follows_a_renamed_subcategory(self):
        self.crawl()
        raven = self.category_of(f"{RAVEN}/install").name
        frappe.db.set_value("HD Article Category", raven, "category_name", "Chat")
        self.add_page(f"{RAVEN}/threads")
        self.crawl()
        self.assertEqual(self.category_of(f"{RAVEN}/threads").name, raven)

    def test_a_new_page_follows_articles_moved_elsewhere(self):
        self.crawl()
        moved_to = make_article_category("Team chat").name
        for url in self.pages[:3]:
            frappe.db.set_value(
                "HD Article", self.page(url).article, "category", moved_to
            )
        self.add_page(f"{RAVEN}/threads")
        self.crawl()
        self.assertEqual(self.category_of(f"{RAVEN}/threads").name, moved_to)

    def test_a_subcategory_of_the_same_name_is_used(self):
        existing = frappe.get_doc(
            {
                "doctype": "HD Article Category",
                "category_name": "Raven",
                "parent_article_category": self.category,
            }
        ).insert()
        self.crawl()
        self.assertEqual(self.category_of(f"{RAVEN}/install").name, existing.name)

    def test_a_folder_named_general_stays_in_the_category(self):
        self.add_page(f"{HOME}/general/faq")
        self.crawl()
        self.assertEqual(self.category_of(f"{HOME}/general/faq").name, self.category)

    def test_sections_are_listed_before_the_import(self):
        found = api.check_site(HOME)
        raven, drive = found["sections"]
        self.assertEqual(
            raven,
            {
                "name": "Raven",
                "folder": "raven",
                "pages": 3,
                "skip_path": "docs.example.com/raven/",
            },
        )
        self.assertEqual((drive["name"], drive["pages"]), ("Drive", 1))
        self.assertEqual((found["other_pages"], found["max_pages"]), (1, 200))
        self.assertFalse(found["has_markdown"])

    def test_the_site_is_asked_once_before_the_import(self):
        api.check_site(HOME)
        for index_file in ("robots.txt", "llms.txt"):
            self.assertEqual(self.site.requested.count(f"{HOME}/{index_file}"), 1)

    def test_a_section_whose_folder_the_address_encodes_is_left_out(self):
        self.add_page(f"{HOME}/日本語/setup")
        self.add_page(f"{HOME}/getting started/setup")
        self.add_page(f"{HOME}/getting-help/faq")
        sections = api.check_site(HOME)["sections"]
        skipped = [
            section["skip_path"]
            for section in sections
            if section["folder"] in ("日本語", "getting started")
        ]
        self.article_import.db_set("exclude_paths", "\n".join(skipped))
        pages = self.crawl()
        self.assertEqual(len(skipped), 2)
        self.assertFalse([url for url in pages if url.endswith("/setup")])
        self.assertIn(f"{HOME}/getting-help/faq", pages)

    def test_a_section_of_a_site_on_its_own_port_is_left_out(self):
        scope = Scope("https://docs.example.com:8443/docs")
        rules = SkipRules((section_choice(scope, "api", 1)["skip_path"],))
        self.assertTrue(rules.skips("https://docs.example.com:8443/docs/api/users"))

    def test_a_skipped_section_is_left_out_with_its_first_page(self):
        self.article_import.db_set("exclude_paths", "docs.example.com/raven/")
        pages = self.crawl()
        self.assertFalse([url for url in pages if "/raven" in url])
        self.assertIn(f"{HOME}/drive/upload", pages)

    def test_a_skip_path_does_not_match_a_longer_folder_name(self):
        rules = SkipRules(("docs.example.com/hr/",))
        self.assertTrue(rules.skips(f"{HOME}/hr"))
        self.assertTrue(rules.skips(f"{HOME}/hr?page=2"))
        self.assertFalse(rules.skips(f"{HOME}/hrms/setup"))

    def add_page(self, url: str):
        self.site.page(url, "<p>Words.</p>", url.rsplit("/", 1)[-1].title())
        self.pages.append(url)
        self.list_pages()

    def list_pages(self):
        locations = "".join(f"<url><loc>{url}</loc></url>" for url in self.pages)
        self.site.add(
            f"{HOME}/sitemap.xml", SITEMAP.format(locations), "application/xml"
        )

import frappe

from helpdesk.api import article_import as api
from helpdesk.article_import.tests.article_import_test_case import (
    HOME,
    ArticleImportTestCase,
)


class TestBadInput(ArticleImportTestCase):
    """What a careless form, script or API call sends."""

    def test_a_crawl_limit_cannot_exceed_its_ceiling(self):
        settings = frappe.get_doc("HD Settings")
        settings.crawl_concurrency = 500
        self.assertRaises(frappe.ValidationError, settings.save)

    def test_the_largest_page_has_no_ceiling(self):
        settings = frappe.get_doc("HD Settings")
        settings.crawl_max_page_size = 500
        settings.save()
        settings.crawl_max_page_size = 0
        self.assertRaises(frappe.ValidationError, settings.save)

    def test_an_import_needs_a_category_name(self):
        for blank in ("", "   ", "<script></script>"):
            with self.subTest(category_name=blank):
                self.assertRaises(
                    frappe.ValidationError,
                    api.create_import,
                    "https://new.example.com",
                    blank,
                )

    def test_a_category_name_is_trimmed(self):
        api.create_import("https://new.example.com", " Imported ")
        self.assertEqual(
            frappe.db.count("HD Article Category", {"category_name": "Imported"}), 1
        )

    def test_an_address_with_a_password_is_refused(self):
        self.assertRaises(
            frappe.ValidationError,
            api.create_import,
            "https://admin:secret@new.example.com",
            "New",
        )

    def test_a_website_is_imported_once_whatever_follows_its_path(self):
        self.import_guide()
        for same in (f"{HOME}?utm=1#top", "https://docs.example.com:443/"):
            with self.subTest(url=same):
                self.assertEqual(
                    api.find_import(same)["name"], self.article_import.name
                )

    def test_only_the_failed_pages_can_be_asked_for(self):
        self.site.add(f"{HOME}/guide", "", status=500)
        self.crawl()
        failed = api.get_pages(self.article_import.name, status="Failed")
        self.assertEqual([page.url for page in failed], [f"{HOME}/guide"])

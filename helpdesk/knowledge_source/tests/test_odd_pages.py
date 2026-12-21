import frappe

from helpdesk.knowledge_source.tests.source_test_case import (
    GUIDE,
    HOME,
    KnowledgeSourceTestCase,
)


class TestOddPages(KnowledgeSourceTestCase):
    def test_a_page_with_an_odd_title_is_still_imported(self):
        for title in ("Guide " * 40, "&lt;b&gt;Guide " * 40):
            with self.subTest(title=title):
                self.site.page(GUIDE, "<p>Install it.</p>", title)
                self.assertTrue(self.crawl()[GUIDE].title)

    def test_a_page_with_odd_front_matter_is_still_imported(self):
        for front_matter in ("date: 2024-25-12", r'title: "\ud83d Guide"'):
            with self.subTest(front_matter=front_matter):
                markdown = f"---\n{front_matter}\n---\n# Guide\n\nInstall it."
                self.site.add(GUIDE, markdown, "text/markdown")
                self.assertEqual(self.crawl()[GUIDE].title.strip(), "Guide")

    def test_a_page_without_a_title_is_drafted_under_its_address(self):
        url = f"{HOME}/{'a' * 200}"
        self.site.page(f"{HOME}/", f'<a href="{url}">Guide</a>', "Home")
        self.site.page(url, "<p>Install it.</p>")
        article = self.crawl()[url].article
        self.assertTrue(
            url.startswith(frappe.db.get_value("HD Article", article, "title"))
        )

    def test_a_redirect_to_an_address_too_long_to_keep_fails_only_that_page(self):
        self.site.redirect(GUIDE, f"{HOME}/{'a' * 600}")
        self.site.page(f"{HOME}/{'a' * 600}", "<p>Install it.</p>")
        pages = self.crawl()
        self.assertEqual(
            (pages[GUIDE].error, pages[GUIDE].final_url), ("off_scope", None)
        )
        self.assertTrue(pages[HOME].article)

    def test_favicon_comes_from_the_page_or_the_site_root(self):
        self.crawl()
        self.assertEqual(self.source.favicon, f"{HOME}/favicon.ico")
        self.source.db_set("favicon", None)
        self.site.page(
            f"{HOME}/", "<p>Home</p>", head='<link rel="icon" href="/i.png">'
        )
        self.crawl()
        self.assertEqual(self.source.favicon, f"{HOME}/i.png")

    def test_a_favicon_that_is_no_short_web_address_is_not_kept(self):
        for icon in (f"/{'i' * 600}", "data:image/svg+xml,icon"):
            with self.subTest(icon=icon):
                head = f'<link rel="icon" href="{icon}">'
                self.site.page(f"{HOME}/", "<p>Home</p>", head=head)
                self.source.db_set("favicon", None)
                self.crawl()
                self.assertEqual(self.source.favicon, f"{HOME}/favicon.ico")

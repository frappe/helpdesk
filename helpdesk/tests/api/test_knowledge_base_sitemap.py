from unittest.mock import patch
from xml.etree import ElementTree

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.utils import change_settings
from frappe.utils import get_url, set_request
from frappe.website.serve import get_response
from frappe.website.utils import cleanup_page_name

from helpdesk.api.knowledge_base_sitemap import get_public_articles
from helpdesk.helpdesk.doctype.hd_article.hd_article import CUSTOMERS, PRIVATE
from helpdesk.test_utils import (
    make_agent,
    make_article,
    make_article_category,
    unique_email,
    unique_name,
)

LLMS_TEXT_QUERIES = 4
SITEMAP_NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class TestKnowledgeBaseCrawlers(IntegrationTestCase):
    def setUp(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=1))
        self.category = make_article_category(unique_name("Fixture Crawlers"))
        self.public = self.make_article("Fixture public")
        get_public_articles.clear_cache()

    def make_article(self, title: str, status="Published", **values) -> str:
        return make_article(title, status, category=self.category.name, **values)

    def get_page(self, path: str):
        set_request(method="GET", path=path)
        return get_response()

    def get_llms_text(self, user: str = "Guest") -> str:
        with self.set_user(user):
            response = self.get_page("/llms.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/markdown")
        return response.get_data(as_text=True)

    def article_link(self, title: str, name: str) -> str:
        slug = cleanup_page_name(title)
        return f"- [{title}]({get_url()}/help/articles/{name}-{slug}.md)"

    def test_llms_text_lists_public_articles_under_their_category(self) -> None:
        text = self.get_llms_text()

        self.assertTrue(text.startswith("# "))
        self.assertIn("\n> ", text)
        self.assertIn(
            f"## {self.category.category_name}\n\n"
            + self.article_link("Fixture public", self.public),
            text,
        )

    def test_signed_in_readers_get_the_guest_list(self) -> None:
        customers_only = self.make_article("Fixture customers", visibility=CUSTOMERS)
        private = self.make_article("Fixture private", visibility=PRIVATE)

        text = self.get_llms_text(make_agent(unique_email("agent")))

        self.assertIn(self.public, text)
        self.assertNotIn(customers_only, text)
        self.assertNotIn(private, text)

    def test_drafts_and_archived_articles_never_appear(self) -> None:
        draft = self.make_article("Fixture draft", "Draft")
        archived = self.make_article("Fixture archived", "Archived")

        text = self.get_llms_text()

        self.assertNotIn(draft, text)
        self.assertNotIn(archived, text)

    def test_hiding_an_article_shows_on_the_next_request(self) -> None:
        self.get_llms_text()

        article = frappe.get_doc("HD Article", self.public)
        article.visibility = PRIVATE
        article.save()

        self.assertNotIn(self.public, self.get_llms_text())

    def test_a_knowledge_base_made_private_leaves_the_sitemap_at_once(self) -> None:
        self.get_sitemap_urls()

        self.enterContext(change_settings("HD Settings", public_knowledge_base=0))

        self.assertFalse(
            [url for url in self.get_sitemap_urls() if "/help/articles/" in url]
        )

    def test_an_ampersand_in_a_title_is_not_html_escaped(self) -> None:
        self.make_article("Fixture retries & signatures")

        self.assertIn("- [Fixture retries & signatures](", self.get_llms_text())

    def test_a_line_break_in_a_title_stays_on_one_line(self) -> None:
        article = self.make_article("Fixture line\n## Fake heading")

        text = self.get_llms_text()

        self.assertIn(f"- [Fixture line ## Fake heading]({get_url()}", text)
        self.assertNotIn("\n## Fake heading", text)
        self.assertIn(article, text)

    def test_a_private_knowledge_base_lists_nothing_for_guests(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=0))

        text = self.get_llms_text()

        self.assertTrue(text.startswith("# "))
        self.assertIn("Sign in", text)
        self.assertNotIn("](", text)

    def test_the_query_count_does_not_grow_with_the_articles(self) -> None:
        self.get_page("/llms.txt")
        for label in ("Fixture more", "Fixture extra"):
            category = make_article_category(unique_name(label)).name
            make_article(unique_name(label), category=category)
        get_public_articles.clear_cache()

        with self.assertQueryCount(LLMS_TEXT_QUERIES):
            self.get_page("/llms.txt")

    def test_the_pages_may_be_cached_by_browsers_and_cdns(self) -> None:
        for path in ("/llms.txt", "/sitemap.xml", "/robots.txt"):
            with self.subTest(path), self.set_user("Guest"):
                response = self.get_page(path)

                self.assertEqual(
                    response.headers["Cache-Control"], "public, max-age=300"
                )

    def get_sitemap_urls(self, user: str = "Guest") -> dict[str, str]:
        with self.set_user(user):
            response = self.get_page("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/xml")
        root = ElementTree.fromstring(response.get_data())
        return {
            url.findtext(f"{SITEMAP_NAMESPACE}loc"): url.findtext(
                f"{SITEMAP_NAMESPACE}lastmod"
            )
            for url in root.iter(f"{SITEMAP_NAMESPACE}url")
        }

    def test_the_sitemap_lists_readable_articles_with_portal_urls(self) -> None:
        customers_only = self.make_article("Fixture customers", visibility=CUSTOMERS)
        draft = self.make_article("Fixture draft", "Draft")
        modified = frappe.db.get_value("HD Article", self.public, "modified")

        urls = self.get_sitemap_urls()

        public_url = f"{get_url()}/help/articles/{self.public}-fixture-public"
        self.assertEqual(urls[public_url], f"{modified:%Y-%m-%d}")
        self.assertFalse([url for url in urls if customers_only in url or draft in url])

    def test_the_sitemap_lists_no_articles_on_a_private_knowledge_base(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=0))
        get_public_articles.clear_cache()

        self.assertFalse(
            [url for url in self.get_sitemap_urls() if "/help/articles/" in url]
        )

    def test_the_sitemap_keeps_the_links_of_the_site(self) -> None:
        website_link = {"loc": f"{get_url()}/about", "lastmod": "2026-01-01"}
        with patch(
            "helpdesk.api.knowledge_base_sitemap.get_website_links",
            return_value=[website_link],
        ):
            urls = self.get_sitemap_urls()

        self.assertEqual(urls[website_link["loc"]], "2026-01-01")

    def get_robots_text(self) -> str:
        with self.set_user("Guest"):
            response = self.get_page("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/plain")
        return response.get_data(as_text=True)

    def test_an_empty_robots_text_gets_a_default(self) -> None:
        self.enterContext(change_settings("Website Settings", robots_txt=""))

        text = self.get_robots_text()

        self.assertIn("Allow: /helpdesk/kb-public\nDisallow: /helpdesk/\n", text)
        self.assertIn(f"Sitemap: {get_url()}/sitemap.xml\n", text)
        self.assertIn(f"{get_url()}/llms.txt", text)

    def test_robots_text_an_admin_wrote_is_served_unchanged(self) -> None:
        written = "User-agent: *\nDisallow: /help/ & <private>\n"
        self.enterContext(change_settings("Website Settings", robots_txt=written))

        self.assertEqual(self.get_robots_text(), written)

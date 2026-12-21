from xml.etree import ElementTree

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.utils import change_settings
from frappe.utils import get_url, set_request
from frappe.website.serve import get_response
from werkzeug.wrappers import Response

from helpdesk.api.knowledge_base_index import add_llms_text_link
from helpdesk.helpdesk.doctype.hd_article.hd_article import CUSTOMERS, PRIVATE
from helpdesk.test_utils import (
    make_agent,
    make_article,
    make_article_category,
    make_contact,
    unique_email,
    unique_name,
)

LLMS_TEXT_QUERIES = 4
SITEMAP_NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class TestKnowledgeBaseIndex(IntegrationTestCase):
    def setUp(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=1))
        self.category = make_article_category(unique_name("Fixture Index"))
        self.public = self.make_article("Fixture public")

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
        return f"- [{title}]({get_url()}/help/articles/{name}.md)"

    def test_llms_text_lists_public_articles_under_their_category(self) -> None:
        text = self.get_llms_text()

        self.assertTrue(text.startswith("# "))
        self.assertIn("\n> ", text)
        self.assertIn(
            f"## {self.category.category_name}\n\n"
            + self.article_link("Fixture public", self.public),
            text,
        )

    def test_customers_also_read_customer_articles(self) -> None:
        customers_only = self.make_article("Fixture customers", visibility=CUSTOMERS)
        customer = make_contact()["user"]

        self.assertNotIn(customers_only, self.get_llms_text())
        self.assertIn(customers_only, self.get_llms_text(customer))

    def test_agents_read_every_published_article(self) -> None:
        private = self.make_article("Fixture private", visibility=PRIVATE)
        agent = make_agent(unique_email("agent"))

        self.assertNotIn(private, self.get_llms_text(make_contact()["user"]))
        self.assertIn(private, self.get_llms_text(agent))

    def test_drafts_and_archived_articles_never_appear(self) -> None:
        draft = self.make_article("Fixture draft", "Draft")
        archived = self.make_article("Fixture archived", "Archived")
        agent = make_agent(unique_email("agent"))

        text = self.get_llms_text(agent)

        self.assertNotIn(draft, text)
        self.assertNotIn(archived, text)

    def test_publishing_and_unpublishing_show_on_the_next_request(self) -> None:
        article = frappe.get_doc("HD Article", self.public)
        self.get_llms_text()

        article.db_set("status", "Draft")
        self.assertNotIn(self.public, self.get_llms_text())
        article.db_set("status", "Published")
        self.assertIn(self.public, self.get_llms_text())

    def test_a_private_knowledge_base_lists_nothing_for_guests(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=0))

        text = self.get_llms_text()

        self.assertTrue(text.startswith("# "))
        self.assertIn("Sign in", text)
        self.assertNotIn("](", text)

    def test_the_query_count_does_not_grow_with_the_articles(self) -> None:
        self.enterContext(self.set_user(make_agent(unique_email("agent"))))
        self.get_page("/llms.txt")
        with self.assertQueryCount(LLMS_TEXT_QUERIES):
            self.get_page("/llms.txt")
        for label in ("Fixture more", "Fixture extra"):
            category = make_article_category(unique_name(label)).name
            make_article(unique_name(label), category=category)
            make_article(unique_name(label))

        with self.assertQueryCount(LLMS_TEXT_QUERIES):
            self.get_page("/llms.txt")

    def get_sitemap_urls(self, user: str = "Guest") -> dict[str, str]:
        with self.set_user(user):
            response = self.get_page("/help/sitemap.xml")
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

    def test_the_sitemap_is_empty_on_a_private_knowledge_base(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=0))

        self.assertEqual(self.get_sitemap_urls(), {})

    def get_robots_text(self) -> str:
        with self.set_user("Guest"):
            response = self.get_page("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/plain")
        return response.get_data(as_text=True)

    def test_an_empty_robots_text_gets_a_default(self) -> None:
        self.enterContext(change_settings("Website Settings", robots_txt=""))

        text = self.get_robots_text()

        self.assertIn("User-agent: *\nAllow: /\nDisallow: /helpdesk/\n", text)
        self.assertIn(f"Sitemap: {get_url()}/help/sitemap.xml\n", text)
        self.assertIn(f"{get_url()}/llms.txt", text)

    def test_portal_pages_link_to_llms_text(self) -> None:
        response = Response()

        add_llms_text_link(response, frappe._dict(path="/help/articles/x.md"))

        self.assertIn(
            f'<{get_url()}/llms.txt>; rel="describedby"; type="text/markdown"',
            response.headers["Link"],
        )

    def test_other_paths_get_no_llms_text_link(self) -> None:
        response = Response()

        add_llms_text_link(response, frappe._dict(path="/helpdesk"))

        self.assertNotIn("Link", response.headers)

    def test_robots_text_an_admin_wrote_is_served_unchanged(self) -> None:
        written = "User-agent: *\nDisallow: /help/ & <private>\n"
        self.enterContext(change_settings("Website Settings", robots_txt=written))

        self.assertEqual(self.get_robots_text(), written)

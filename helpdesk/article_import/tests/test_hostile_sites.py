from frappe.tests import IntegrationTestCase

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.limits import MEGABYTE
from helpdesk.article_import.tests.fake_site import FakeSite

HOME = "https://example.com"
ROBOTS = f"{HOME}/robots.txt"


class TestHostileSites(IntegrationTestCase):
    """Sites that answer with what a careless or unfriendly server sends."""

    def setUp(self):
        self.site = FakeSite(self)

    def crawl(self, **options) -> list:
        return list(WebCrawler(HOME, **options).crawl())

    def test_a_charset_that_is_not_text_is_read_as_utf8(self):
        page = "<html><body><p>Hello</p></body></html>"
        for charset in ("zlib", "idna", "unicode_escape"):
            with self.subTest(charset=charset):
                self.site.add(f"{HOME}/", page, f"text/html; charset={charset}")
                self.assertTrue(self.crawl()[0].ok)

    def test_robots_txt_with_a_byte_order_mark_is_obeyed(self):
        self.site.page(f"{HOME}/", '<a href="/private/x">X</a>')
        self.site.page(f"{HOME}/private/x", "<p>X</p>")
        self.site.add(ROBOTS, "\ufeffUser-agent: *\nDisallow: /private", "text/plain")
        self.assertEqual([page.url for page in self.crawl()], [HOME])

    def test_robots_txt_that_cannot_be_read_allows_nothing(self):
        self.site.page(f"{HOME}/", "<p>Home</p>")
        self.site.add(ROBOTS, f"User-agent: *\nCrawl-delay: {'9' * 5000}", "text/plain")
        crawler = WebCrawler(HOME)
        self.assertEqual(list(crawler.crawl()), [])
        self.assertEqual(crawler.stopped_reason, "robots_blocked")

    def test_a_redirect_does_not_get_around_the_skip_paths(self):
        self.site.page(f"{HOME}/", '<a href="/go">Go</a>')
        self.site.redirect(f"{HOME}/go", f"{HOME}/blog/post")
        self.site.page(f"{HOME}/blog/post", "<p>Post</p>")
        pages = self.crawl(exclude_paths=("/blog/",))
        self.assertEqual([page.url for page in pages if page.ok], [HOME])

    def test_a_page_that_outgrows_the_size_limit_when_cleaned_fails(self):
        self.site.page(f"{HOME}/", "<" * 1000)
        with self.site.settings(max_page_size=2000 / MEGABYTE):
            self.assertEqual(self.crawl()[0].error, "too_large")

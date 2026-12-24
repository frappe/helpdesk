from frappe.tests import IntegrationTestCase

from helpdesk.article_import.tests.fake_site import FakeSite, crawl

START_URL = "https://example.com"
ROBOTS = f"{START_URL}/robots.txt"


class TestHostileSites(IntegrationTestCase):
    """Sites that answer with what a careless or unfriendly server sends."""

    def setUp(self):
        self.site = FakeSite(self)

    def test_a_charset_that_is_unknown_or_not_text_is_read_as_utf8(self):
        page = "<html><body><p>Café</p></body></html>"
        for charset in ("bogus", "zlib", "idna", "unicode_escape"):
            with self.subTest(charset=charset):
                self.site.add(f"{START_URL}/", page, f"text/html; charset={charset}")
                self.assertEqual(crawl()[0].text, "Café")

    def test_robots_txt_with_a_byte_order_mark_is_obeyed(self):
        self.site.page(f"{START_URL}/", '<a href="/private/x">X</a>')
        self.site.page(f"{START_URL}/private/x", "<p>X</p>")
        self.site.add(ROBOTS, "\ufeffUser-agent: *\nDisallow: /private", "text/plain")
        self.assertEqual([page.url for page in crawl()], [START_URL])

    def test_a_redirect_does_not_get_around_the_skip_paths(self):
        self.site.page(f"{START_URL}/", '<a href="/go">Go</a>')
        self.site.redirect(f"{START_URL}/go", f"{START_URL}/blog/post")
        self.site.page(f"{START_URL}/blog/post", "<p>Post</p>")
        pages = crawl(exclude_paths=("/blog/",))
        self.assertEqual([page.url for page in pages if page.is_ok], [START_URL])

    def test_a_page_that_outgrows_the_size_limit_when_cleaned_fails(self):
        self.site.page(f"{START_URL}/", "<" * 1000)
        self.site.set_limits(max_page_size=2000)
        self.assertEqual(crawl()[0].error, "too_large")

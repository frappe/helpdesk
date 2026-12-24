import time

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.index_files import LLMS_LINK
from helpdesk.article_import.scope import Scope, SkipRules
from helpdesk.article_import.sections import section_choice
from helpdesk.article_import.tests.fake_site import XML, FakeSite, sitemap_index, urlset
from helpdesk.article_import.urls import canonical_host, normalize_url

DOCS = "https://docs.example.com"


class TestScope(UnitTestCase):
    def test_same_host_under_the_start_path(self):
        scope = Scope("https://www.example.com/docs/")
        self.assertTrue(scope.contains("https://example.com/docs"))
        self.assertTrue(scope.contains("https://www.example.com/docs/install"))
        self.assertFalse(scope.contains("https://example.com/docsearch"))
        self.assertFalse(scope.contains("https://example.com/blog"))
        self.assertFalse(scope.contains("https://other.com/docs/install"))
        self.assertFalse(scope.contains("https://example.com/docs/../admin"))
        self.assertFalse(scope.contains("mailto:docs@example.com"))
        self.assertFalse(scope.contains("javascript:void(0)"))

    def test_a_host_is_spelled_the_way_requests_sends_it(self):
        scope = Scope("https://straße.de/docs")
        self.assertTrue(scope.contains("https://xn--strae-oqa.de/docs"))
        self.assertFalse(scope.contains("https://strasse.de/docs"))
        self.assertEqual(
            normalize_url("https://Straße.de:8443/a"), "https://xn--strae-oqa.de:8443/a"
        )

    def test_unicode_and_punycode_hosts_are_one_site(self):
        scope = Scope("https://bücher.de/docs")
        self.assertTrue(scope.contains("https://xn--bcher-kva.de/docs/a"))
        self.assertTrue(
            Scope("https://example.com/guide.md").contains(
                "https://example.com/guide.md"
            )
        )
        self.assertEqual(
            normalize_url("https://Bücher.de/a"),
            normalize_url("https://xn--bcher-kva.de/a"),
        )

    def test_normalizing_lowers_the_host_and_drops_fragment_and_closing_slash(self):
        self.assertEqual(
            normalize_url("HTTPS://Example.com/a/?b=1#c"), "https://example.com/a?b=1"
        )
        self.assertEqual(normalize_url("https://example.com"), "https://example.com/")

    def test_spellings_of_the_same_page_normalize_alike(self):
        for url in (
            "http://www.example.com/docs/",
            "https://example.com/docs/index.html",
            "https://example.com/docs.html",
            "https://example.com/docs.md",
            "https://example.com/docs/index.php?utm_import=mail&fbclid=1",
        ):
            with self.subTest(url=url):
                self.assertEqual(normalize_url(url), "https://example.com/docs")
        self.assertEqual(
            normalize_url("https://example.com/a?b=2&a=1"),
            normalize_url("https://example.com/a?a=1&b=2"),
        )
        self.assertNotEqual(
            normalize_url("https://example.com/a?id=1"),
            normalize_url("https://example.com/a?id=2"),
        )

    def test_files_and_pages_under_a_skip_path_are_skipped(self):
        rules = SkipRules(("/private/", "[unclosed", "/blog/*/draft"))
        for url in (
            "https://example.com/logo.PNG",
            "https://example.com/guide.pdf",
            "https://example.com/private/page",
            "https://example.com/[unclosed",
            "https://example.com/blog/2026/draft-1",
        ):
            with self.subTest(url=url):
                self.assertTrue(rules.skips(url))
        self.assertFalse(rules.skips("https://example.com/guide"))
        self.assertFalse(rules.skips("https://example.com/blog/draft"))

    def test_exclude_paths_are_not_regular_expressions(self):
        rules = SkipRules(("(a+)+$",))
        self.assertFalse(rules.skips("https://example.com/" + "a" * 40 + "!"))
        self.assertTrue(rules.skips("https://example.com/(a+)+$"))

    def test_a_section_of_a_site_on_its_own_port_is_left_out(self):
        scope = Scope("https://docs.example.com:8443/docs")
        rules = SkipRules((section_choice(scope, "api", 1)["skip_path"],))
        self.assertTrue(rules.skips("https://docs.example.com:8443/docs/api/users"))

    def test_a_skip_path_does_not_match_a_longer_folder_name(self):
        rules = SkipRules(("docs.example.com/hr/",))
        self.assertTrue(rules.skips(f"{DOCS}/hr"))
        self.assertTrue(rules.skips(f"{DOCS}/hr?page=2"))
        self.assertFalse(rules.skips(f"{DOCS}/hrms/setup"))

    def test_a_skipped_page_takes_no_other_page_along(self):
        rules = SkipRules(("docs.example.com/$", "docs.example.com/guide$"))
        guide = f"{DOCS}/guide"
        same_pages = (f"{DOCS}/", guide, f"{guide}/", f"{guide}.html")
        other_pages = (f"{guide}book", f"{guide}/setup", f"{DOCS}/about")
        self.assertTrue(all(rules.skips(url) for url in same_pages))
        self.assertFalse(any(rules.skips(url) for url in other_pages))

    def test_hostile_input_is_read_in_linear_time(self):
        started = time.monotonic()
        SkipRules(("*/print/*",)).skips("https://example.com/" + "a/" * 20000)
        LLMS_LINK.findall("\n" * 40000)
        LLMS_LINK.findall("- [a" + "](" * 20000)
        self.assertLess(time.monotonic() - started, 1)

    def test_canonical_host_reads_every_spelling_of_an_address(self):
        for host, expected in (
            ("Bücher.Example.", "xn--bcher-kva.example"),
            ("127.1", "127.0.0.1"),
            ("0:0:0:0:0:0:0:1", "::1"),
            ("::ffff:127.0.0.1", "127.0.0.1"),
        ):
            with self.subTest(host=host):
                self.assertEqual(canonical_host(host), expected)


class TestDiscovery(IntegrationTestCase):
    def setUp(self):
        self.site = FakeSite(self)

    def find(self, url: str, **options) -> list[str]:
        return WebCrawler(url, **options).find_listed_pages()

    def test_sitemap_under_the_path_wins_over_the_root(self):
        self.site.add(
            "https://example.com/docs/sitemap.xml",
            urlset("https://example.com/docs/a"),
            XML,
        )
        self.site.add(
            "https://example.com/sitemap.xml", urlset("https://example.com/docs/b"), XML
        )
        self.assertEqual(
            self.find("https://example.com/docs"), ["https://example.com/docs/a"]
        )

    def test_sitemap_named_in_robots_txt(self):
        self.site.add(
            "https://example.com/robots.txt",
            "Sitemap: https://example.com/hc/map.xml",
            "text/plain",
        )
        self.site.add(
            "https://example.com/hc/map.xml", urlset("https://example.com/a"), XML
        )
        self.assertEqual(self.find("https://example.com"), ["https://example.com/a"])

    def test_sitemap_index_is_followed_one_level_on_the_same_site(self):
        self.site.add(
            "https://example.com/sitemap.xml",
            sitemap_index(
                "https://example.com/pages.xml", "https://other.com/pages.xml"
            ),
            XML,
        )
        self.site.add(
            "https://example.com/pages.xml", urlset("https://example.com/a"), XML
        )
        self.site.add(
            "https://other.com/pages.xml", urlset("https://example.com/b"), XML
        )
        self.assertEqual(self.find("https://example.com"), ["https://example.com/a"])

    def test_cdata_locations_are_read_in_child_sitemaps_too(self):
        self.site.add(
            "https://example.com/sitemap.xml",
            sitemap_index("https://example.com/pages.xml"),
            XML,
        )
        self.site.add(
            "https://example.com/pages.xml",
            "<urlset><url><loc><![CDATA[https://example.com/a?x=1&amp;y=2]]></loc></url></urlset>",
            XML,
        )
        self.assertEqual(
            self.find("https://example.com"), ["https://example.com/a?x=1&y=2"]
        )

    def test_unsafe_or_unrelated_sitemaps_are_ignored(self):
        for body in (
            '<!DOCTYPE x [<!ENTITY a "a">]>' + urlset("https://example.com/a"),
            "<feed><loc>https://example.com/a</loc></feed>",
            "<html><body>Not a sitemap</body></html>",
        ):
            with self.subTest(body=body[:20]):
                self.site.add("https://example.com/sitemap.xml", body, XML)
                self.assertEqual(self.find("https://example.com"), [])

    def test_pasted_sitemap_is_scoped_to_its_folder(self):
        self.site.add(
            "https://example.com/hc/sitemap.xml",
            urlset("https://example.com/hc/a", "https://example.com/blog/b"),
            XML,
        )
        self.assertEqual(
            self.find("https://example.com/hc/sitemap.xml"),
            ["https://example.com/hc/a"],
        )

    def test_a_site_has_markdown_through_llms_txt_or_a_markdown_link(self):
        self.site.page("https://example.com/docs", "<p>Docs</p>", "Docs")
        self.assertFalse(WebCrawler("https://example.com/docs").has_markdown())

        self.site.page(
            "https://example.com/docs",
            "<p>Docs</p>",
            "Docs",
            head='<link rel="alternate" type="text/markdown" href="/docs.md">',
        )
        self.assertTrue(WebCrawler("https://example.com/docs").has_markdown())

        self.site.page("https://example.com/docs", "<p>Docs</p>", "Docs")
        self.site.add(
            "https://example.com/docs/llms.txt",
            "# Docs\n- [Setup](/docs/setup.md)\n",
            "text/plain",
        )
        self.assertTrue(WebCrawler("https://example.com/docs").has_markdown())

    def test_the_markdown_check_does_not_keep_a_web_request_waiting(self):
        self.site.add("https://example.com/llms.txt", status=503)
        self.site.page("https://example.com/", "<p>Home</p>")
        crawler = WebCrawler.for_web_request("https://example.com")
        self.assertFalse(crawler.has_markdown())
        self.assertEqual(self.site.requested.count("https://example.com/llms.txt"), 1)
        self.assertLessEqual(crawler.fetcher.deadline - time.monotonic(), 30)

    def test_the_markdown_check_follows_robots_txt(self):
        self.site.add(
            "https://example.com/robots.txt", "User-agent: *\nDisallow: /", "text/plain"
        )
        self.site.page("https://example.com/", "<p>Home</p>")
        crawler = WebCrawler.for_web_request("https://example.com")
        self.assertRaises(frappe.ValidationError, crawler.validate_is_readable)
        self.assertNotIn("https://example.com/", self.site.requested)

    def test_llms_txt_lists_pages_in_order_and_follows_child_indexes(self):
        self.site.add(
            "https://example.com/docs/llms.txt",
            "# Docs\n- [Setup](/docs/setup.md): how\n* [Install](install)\n- [API](/docs/_llms/api.txt)\n",
            "text/plain",
        )
        self.site.add(
            "https://example.com/docs/_llms/api.txt",
            "- [Auth](/docs/auth.md)",
            "text/plain",
        )
        self.assertEqual(
            self.find("https://example.com/docs"),
            [
                "https://example.com/docs/setup.md",
                "https://example.com/docs/install",
                "https://example.com/docs/auth.md",
            ],
        )

    def test_llms_txt_child_indexes_on_another_site_are_not_read(self):
        self.site.add(
            "https://example.com/llms.txt",
            "- [Other](https://other.com/llms.txt)\n- [A](/a)\n",
            "text/plain",
        )
        self.assertEqual(self.find("https://example.com"), ["https://example.com/a"])
        self.assertNotIn("https://other.com/llms.txt", self.site.requested)

    def test_an_html_page_at_llms_txt_is_not_an_index(self):
        self.site.page(
            "https://example.com/llms.txt", "<p>An HTML page, not an index</p>"
        )
        self.site.add(
            "https://example.com/sitemap.xml", urlset("https://example.com/a"), XML
        )
        self.assertEqual(self.find("https://example.com"), ["https://example.com/a"])

    def test_llms_txt_pages_come_before_sitemap_pages_once_each(self):
        self.site.add(
            "https://example.com/llms.txt", "- [B](/b)\n- [A](/a)", "text/plain"
        )
        self.site.add(
            "https://example.com/sitemap.xml",
            urlset("https://example.com/a/", "https://www.example.com/c"),
            XML,
        )
        self.assertEqual(
            self.find("https://example.com"),
            [
                "https://example.com/b",
                "https://example.com/a",
                "https://www.example.com/c",
            ],
        )

    def test_robots_txt_disallow_is_honoured(self):
        self.site.add(
            "https://example.com/robots.txt",
            "User-agent: *\nDisallow: /private",
            "text/plain",
        )
        self.site.add(
            "https://example.com/sitemap.xml",
            urlset("https://example.com/a", "https://example.com/private/b"),
            XML,
        )
        self.assertEqual(self.find("https://example.com"), ["https://example.com/a"])

    def test_unreachable_robots_txt_allows_nothing_and_a_missing_one_everything(self):
        self.site.add(
            "https://example.com/sitemap.xml", urlset("https://example.com/a"), XML
        )
        for status, expected in (
            (503, []),
            (429, []),
            (410, ["https://example.com/a"]),
        ):
            with self.subTest(status=status):
                self.site.add("https://example.com/robots.txt", status=status)
                self.assertEqual(self.find("https://example.com"), expected)

import gzip
import time
from unittest.mock import MagicMock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.safe_exec import BlockedRequest

from helpdesk.article_import.fetch import Fetcher
from helpdesk.article_import.html_cleanup import MAX_NESTING
from helpdesk.article_import.tests.fake_site import NEUTRAL_LIMITS, FakeSite, read_url

ARTICLE = """
<head><title>Install | Acme</title><link rel="shortcut icon" href="/favicon.png"></head>
<body><nav><a href="/nav-link">Menu</a></nav>
<article><h1>Install</h1><p>Run <a href="/setup">setup</a>.</p><script>track()</script></article>
<footer>Footer text</footer></body>
"""


class TestFetchPage(IntegrationTestCase):
    def setUp(self):
        self.site = FakeSite(self)

    def test_reads_main_content_title_icon_and_links(self):
        self.site.add("https://example.com/install", ARTICLE)
        page = read_url("https://example.com/install")

        self.assertTrue(page.is_ok)
        self.assertEqual((page.http_status, page.title), (200, "Install | Acme"))
        self.assertEqual(page.favicon, "https://example.com/favicon.png")
        self.assertIn('href="https://example.com/setup"', page.html)
        self.assertNotIn("track()", page.html)
        self.assertNotIn("Footer text", page.text)
        self.assertIn("https://example.com/nav-link", page.links)
        self.assertIn("Run", page.html)

    def test_falls_back_to_body_without_a_main_element(self):
        self.site.page(
            "https://example.com/plain",
            "<div><p>Plain content</p></div><footer>x</footer>",
        )
        page = read_url("https://example.com/plain")
        self.assertEqual(page.text, "Plain content")

    def test_listing_page_keeps_all_its_articles(self):
        self.site.page(
            "https://example.com/blog",
            "<main><article>First post</article><article>Second post</article></main>",
        )
        page = read_url("https://example.com/blog")
        self.assertEqual(page.text, "First post\nSecond post")

    def test_title_falls_back_to_the_heading_when_the_title_tag_is_empty(self):
        self.site.page("https://example.com/guide", "<h1>Guide</h1><p>Text</p>")
        self.assertEqual(read_url("https://example.com/guide").title, "Guide")

    def test_redirect_to_another_site_is_followed(self):
        self.site.redirect("https://example.com/", "https://example.org/en/")
        self.site.page("https://example.org/en/", "<p>Moved</p>")
        page = read_url("https://example.com")
        self.assertEqual(
            (page.error, page.final_url, page.text),
            (None, "https://example.org/en/", "Moved"),
        )

    def test_meta_charset_is_used_when_the_header_has_none(self):
        body = '<html><head><meta charset="utf-8"></head><body><p>Café</p></body></html>'.encode()
        self.site.add("https://example.com/cafe", body, content_type="text/html")
        self.assertEqual(read_url("https://example.com/cafe").text, "Café")

    def test_text_has_a_line_per_block_and_keeps_preformatted_spacing(self):
        self.site.page(
            "https://example.com/contact",
            "<main><p>A <a href='/c'>Contact</a>\n is a <b>person</b>.</p><pre>if x:\n    y()</pre></main>",
        )
        self.assertEqual(
            read_url("https://example.com/contact").text,
            "A Contact is a person.\nif x:\n    y()",
        )

    def test_markdown_that_is_slow_to_convert_is_refused_or_shortened(self):
        self.site.add("https://example.com/big.md", "a" * (60 * 1024), "text/markdown")
        self.assertEqual(read_url("https://example.com/big.md").error, "too_large")
        self.site.add(
            "https://example.com/ticks.md",
            "# Ticks\n\n" + "`" * 40000 + "a",
            "text/markdown",
        )
        started = time.monotonic()
        self.assertEqual(read_url("https://example.com/ticks.md").title, "Ticks")
        self.assertLess(time.monotonic() - started, 1)

    def test_markdown_page_reads_its_front_matter_title(self):
        markdown = (
            "---\ntitle: Setup\n---\n# Heading\n\nOpen **settings**.\n\n---\n\nMore."
        )
        self.site.add(
            "https://example.com/setup.md", markdown, content_type="text/markdown"
        )
        page = read_url("https://example.com/setup.md")

        self.assertEqual(page.title, "Setup")
        self.assertIn("<strong>settings</strong>", page.html)
        self.site.add(
            "https://example.com/year.md",
            "---\ntitle: 2024\n---\nText",
            "text/markdown",
        )
        self.assertEqual(read_url("https://example.com/year.md").title, "2024")
        self.assertTrue(page.html.startswith("<h1>Heading</h1>"))
        self.assertIn("More.", page.html)

    def test_html_page_with_a_markdown_version_takes_its_content_from_it(self):
        self.site.page(
            "https://example.com/guide",
            '<main><div><span>Copy page</span></div><p>Guide</p></main><a href="/next">Next</a>',
            title="Guide | Acme",
            head='<link rel="alternate" type="text/markdown" href="/guide.md">',
        )
        self.site.add(
            "https://example.com/guide.md",
            "# Guide\n\nOpen **settings**.",
            "text/markdown",
        )
        page = read_url("https://example.com/guide")

        self.assertEqual((page.url, page.title), ("https://example.com/guide", "Guide"))
        self.assertEqual(page.html, "<p>Open <strong>settings</strong>.</p>\n")
        self.assertIn("https://example.com/next", page.links)
        self.site.add("https://example.com/guide.md", status=500)
        self.assertEqual(read_url("https://example.com/guide").title, "Guide | Acme")

    def test_markdown_page_drops_notes_above_its_title_and_reads_tabbed_code(self):
        self.site.add(
            "https://example.com/api.md",
            "> ## Agent Instructions\n> Send feedback.\n\n# API\n\n> Calls the API.\n\n"
            "```bash Install theme={null}\nnpm i\n```\n",
            "text/markdown",
        )
        page = read_url("https://example.com/api.md")

        self.assertEqual(page.title, "API")
        self.assertEqual(
            page.html, "<p>Calls the API.</p>\n<pre><code>npm i</code></pre>\n"
        )

    def test_markdown_with_windows_line_endings_reads_its_front_matter(self):
        self.site.add(
            "https://example.com/windows.md",
            "---\r\ntitle: Setup\r\n---\r\n# Heading\r\n\r\nOpen settings.\r\n",
            "text/markdown",
        )
        page = read_url("https://example.com/windows.md")
        self.assertEqual((page.title, page.text), ("Setup", "Heading\nOpen settings."))

    def test_a_github_alert_reads_as_a_label(self):
        self.site.add(
            "https://example.com/roles.md",
            "Roles.\n\n> [!NOTE]\r\n> Managers see all.\n",
            "text/markdown",
        )
        self.assertEqual(
            read_url("https://example.com/roles.md").text,
            "Roles.\nNote: Managers see all.",
        )

    def test_html_page_drops_its_title_widgets_icons_and_empty_wrappers(self):
        self.site.page(
            "https://example.com/setup",
            "<article><header><h1>Setup</h1><span>Edit page</span></header>"
            '<div role="tablist"><span>npm</span><span>yarn</span></div>'
            '<div><div></div><img src="/logo.svg" width="16" height="16"></div>'
            '<p>Run it.<button>Copy</button><a href="#run" aria-hidden="true">#</a></p>'
            '<img src="/screen.png" width="800" height="600"></article>',
        )
        page = read_url("https://example.com/setup")

        self.assertEqual(page.text, "Run it.")
        self.assertEqual(
            page.html,
            '<article><p>Run it.</p><img height="600" src="https://example.com/screen.png" width="800"></article>',
        )

    def test_html_page_drops_a_menu_of_short_links_but_keeps_link_lists_with_text(self):
        menu = "".join(f'<a href="/{n}"><p>Page {n}</p></a>' for n in range(6))
        self.site.page(
            "https://example.com/home",
            f"<div><div>{menu}<div>About</div></div><p>Welcome to the home page.</p></div>"
            '<ul><li><a href="/a">A</a> sets up mail for the team.</li><li><a href="/b">B</a></li>'
            '<li><a href="/c">C</a></li><li><a href="/d">D</a></li>'
            '<li><a href="/e">E</a></li><li><a href="/f">F</a></li></ul>',
        )
        page = read_url("https://example.com/home")

        self.assertNotIn("Page 1", page.text)
        self.assertNotIn("About", page.text)
        self.assertIn("Welcome to the home page.", page.text)
        self.assertIn("A sets up mail for the team.", page.text)
        self.assertIn("https://example.com/3", page.links)

    def test_html_card_links_become_a_linked_title_and_its_description(self):
        self.site.page(
            "https://example.com/products",
            '<main><a href="/crm"><div><img src="/crm.png"><div><div>CRM</div>'
            "<div>Track leads</div></div></div></a></main>",
        )
        self.assertEqual(
            read_url("https://example.com/products").html,
            '<p><strong><a href="https://example.com/crm" rel="noopener noreferrer">CRM</a></strong>'
            "<br>Track leads</p>",
        )

    def test_hostile_markdown_front_matter_and_markup_are_harmless(self):
        aliases = ['a0: &a0 ["x", "x", "x"]'] + [
            f"a{n}: &a{n} [*a{n - 1}, *a{n - 1}]" for n in range(1, 4)
        ]
        bomb = (
            "---\n"
            + "\n".join(aliases)
            + "\ntitle: *a3\n---\n# Bomb\n\n<script>alert(1)</script>"
        )
        self.site.add("https://example.com/bomb.md", bomb, "text/markdown")
        deep = "---\nt: " + "[" * 5000 + "]" * 5000 + "\n---\n# Deep\n\nText"
        self.site.add("https://example.com/deep.md", deep, "text/markdown")

        page = read_url("https://example.com/bomb.md")
        self.assertEqual(page.title, "Bomb")
        self.assertNotIn("<script>", page.html)
        self.assertEqual(read_url("https://example.com/deep.md").title, "Deep")
        self.site.add(
            "https://example.com/quotes.md", "> " * 1000 + "Quoted", "text/markdown"
        )
        self.assertEqual(read_url("https://example.com/quotes.md").error, "failed")

    def test_malformed_links_are_dropped_and_links_are_capped(self):
        anchors = '<a href="http://[x">Bad</a>' + "".join(
            f'<a href="/p{n}">P</a>' for n in range(20)
        )
        self.site.page("https://example.com/many", f"<main><p>Many</p>{anchors}</main>")
        self.site.set_limits(max_links=10)
        page = read_url("https://example.com/many")

        self.assertTrue(page.is_ok)
        self.assertEqual(len(page.links), 9)
        self.assertNotIn("[x", page.html)
        self.assertNotIn('href="/p', page.html)

    def test_a_link_within_the_page_points_at_the_website(self):
        self.site.page(
            "https://example.com/guide",
            '<main><p>See <a href="#setup">setup</a>.</p></main>',
        )
        page = read_url("https://example.com/guide")

        self.assertIn('href="https://example.com/guide#setup"', page.html)

    def test_page_html_has_no_styling_ids_or_deep_nesting(self):
        attributes = 'style="position:fixed" class="modal" id="frappe" name="boot" data-x="1" ping="/p" poster="/v"'
        nested = "<div>" * (MAX_NESTING + 50) + "Deep" + "</div>" * (MAX_NESTING + 50)
        self.site.page(
            "https://example.com/odd",
            f'<main><a href="/a" {attributes}>A</a>{nested}</main>',
        )
        page = read_url("https://example.com/odd")

        self.assertIn(
            '<a href="https://example.com/a" rel="noopener noreferrer">A</a>', page.html
        )
        self.assertIn("Deep", page.text)
        self.assertNotIn("Deep", page.html)

    def test_each_kind_of_unreadable_page_gets_its_error_code(self):
        self.site.add("https://example.com/forbidden", status=403)
        self.site.add("https://example.com/broken", status=503)
        self.site.add("https://example.com/unchanged", status=304)
        self.site.add(
            "https://example.com/file", b"%PDF", content_type="application/pdf"
        )
        self.site.page("https://example.com/script-only", "<script>render()</script>")
        expected = {
            "https://example.com/missing": "not_found",
            "https://example.com/forbidden": "blocked",
            "https://example.com/broken": "server_error",
            "https://example.com/unchanged": "failed",
            "https://example.com/file": "not_html",
            "https://example.com/script-only": "empty",
        }
        for url, error in expected.items():
            with self.subTest(url=url):
                page = read_url(url)
                self.assertEqual(page.error, error)
                self.assertFalse(page.is_ok)

    def test_more_redirects_than_the_limit_fail_the_page(self):
        for step in range(7):
            self.site.redirect(
                f"https://example.com/{step}", f"https://example.com/{step + 1}"
            )
        self.assertEqual(read_url("https://example.com/0").error, "too_many_redirects")

    def test_gzip_body_is_decoded(self):
        body = gzip.compress(b"<main><p>Compressed</p></main>")
        self.site.add("https://example.com/gzip", body, **{"Content-Encoding": "gzip"})
        self.assertEqual(read_url("https://example.com/gzip").text, "Compressed")

    def test_internal_and_invalid_addresses_raise(self):
        frappe.clear_messages()
        self.assertRaises(BlockedRequest, read_url, "http://127.0.0.1/")
        self.assertIn("public web address", str(frappe.get_message_log()))
        self.assertRaises(frappe.ValidationError, read_url, "ftp://example.com/")

    def test_retry_after_wait_is_capped(self):
        response = MagicMock()
        response.headers = {"Retry-After": "3600"}
        retry = Fetcher(NEUTRAL_LIMITS, deadline=0).retry_policy().increment()
        self.assertEqual(retry.get_retry_after(response), NEUTRAL_LIMITS.max_wait)

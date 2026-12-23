import threading
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.limits import MEGABYTE, CrawlLimits
from helpdesk.article_import.tests.fake_site import XML, FakeSite, crawl, links, urlset
from helpdesk.article_import.urls import normalize_url


class TestCrawlLimits(IntegrationTestCase):
    def test_limits_come_from_hd_settings_in_seconds_and_bytes(self):
        settings = {
            "crawl_max_pages": 40,
            "crawl_max_depth": 2,
            "crawl_max_minutes": 3,
            "crawl_concurrency": 4,
            "crawl_max_page_size": 2,
        }
        with self.change_settings("HD Settings", settings):
            self.assertEqual(
                CrawlLimits.from_settings(),
                CrawlLimits(40, 2, 3 * 60, 4, 2 * MEGABYTE),
            )
            self.assertEqual(CrawlLimits.from_settings(max_pages=5).max_pages, 5)


class TestCrawl(IntegrationTestCase):
    def setUp(self):
        self.site = FakeSite(self)

    def test_follows_links_breadth_first_within_depth_and_page_limits(self):
        self.site.page(
            "https://example.com/",
            links("/a", "/b", "https://other.com/x", "/logo.png"),
        )
        self.site.page("https://example.com/a", links("/a/deep"))
        self.site.page("https://example.com/b", "<p>B</p>")
        self.site.page("https://example.com/a/deep", "<p>Deep</p>")

        self.site.set_limits(max_depth=1)
        self.assertEqual(
            [page.url for page in crawl()],
            ["https://example.com", "https://example.com/a", "https://example.com/b"],
        )
        self.assertEqual(len(crawl(max_pages=2)), 2)

    def test_start_page_comes_before_sitemap_seeds(self):
        self.site.page("https://example.com/", "<p>Home</p>")
        self.site.page("https://example.com/listed", "<p>Listed</p>")
        self.site.add(
            "https://example.com/sitemap.xml", urlset("https://example.com/listed"), XML
        )

        self.assertEqual(
            [page.url for page in crawl()],
            ["https://example.com", "https://example.com/listed"],
        )

    def test_depth_zero_reads_only_the_start_page(self):
        self.site.page("https://example.com/", links("/a"))
        self.site.add(
            "https://example.com/sitemap.xml", urlset("https://example.com/listed"), XML
        )

        self.site.set_limits(max_depth=0)
        self.assertEqual([page.url for page in crawl()], ["https://example.com"])

    def test_without_sitemap_at_depth_zero_only_the_start_page_is_read(self):
        self.site.page("https://example.com/", links("/a"))
        self.site.set_limits(max_depth=0)
        self.assertEqual([page.url for page in crawl()], ["https://example.com"])

    def test_robots_txt_over_the_size_limit_stops_the_crawl(self):
        self.site.page("https://example.com/", links("/a"))
        self.site.add("https://example.com/robots.txt", "#" * 2048, "text/plain")
        self.site.set_limits(max_robots_size=1024)
        crawler = WebCrawler("https://example.com")
        self.assertEqual(list(crawler.crawl()), [])
        self.assertEqual(crawler.stopped_reason, "robots_too_large")

    def test_redirect_to_a_page_already_read_costs_no_budget(self):
        self.site.page("https://example.com/", links("/old", "/new", "/other"))
        self.site.redirect("https://example.com/old", "https://example.com/")
        self.site.page("https://example.com/new", "<p>New</p>")
        self.site.page("https://example.com/other", "<p>Other</p>")

        urls = [page.url for page in crawl(max_pages=3)]
        self.assertEqual(
            urls,
            [
                "https://example.com",
                "https://example.com/new",
                "https://example.com/other",
            ],
        )

    def test_a_redirect_and_its_page_are_found_once(self):
        self.site.page("https://example.com/", links("/old"))
        self.site.redirect("https://example.com/old", "https://example.com/new")
        self.site.page("https://example.com/new", "<p>New</p>")
        crawler = WebCrawler("https://example.com/")
        pages = list(crawler.crawl())
        self.assertEqual((crawler.frontier.pages_found, len(pages)), (2, 2))

    def test_redirects_to_a_page_already_read_have_a_request_budget(self):
        self.site.page(
            "https://example.com/", links(*(f"/old-{number}" for number in range(20)))
        )
        for number in range(20):
            self.site.redirect(
                f"https://example.com/old-{number}", "https://example.com/"
            )
        self.assertEqual(len(crawl(max_pages=3)), 1)
        redirects_read = [url for url in self.site.requested if "/old-" in url]
        self.assertEqual(len(redirects_read), 2 * 3 - 1)

    def test_pages_are_read_at_the_address_the_link_gives(self):
        self.site.page(
            "https://example.com/",
            links("/view?id=1", "/view?id=2", "/docs/#intro", "/docs/"),
        )
        for url in (
            "https://example.com/view?id=1",
            "https://example.com/view?id=2",
            "https://example.com/docs/",
        ):
            self.site.page(url, f"<p>{url}</p>")

        urls = [page.url for page in crawl()]
        self.assertEqual(
            urls[1:],
            [
                "https://example.com/view?id=1",
                "https://example.com/view?id=2",
                "https://example.com/docs/",
            ],
        )
        self.assertNotIn("https://example.com/docs", self.site.requested)

    def test_spellings_of_a_page_already_queued_are_not_read_again(self):
        self.site.page(
            "https://example.com/",
            links(
                "/a",
                "/a/?utm_import=mail",
                "http://www.example.com/a/index.html",
                "/a.md",
                "/a/index.md",
                "/b?id=1",
                "/b?id=2",
            ),
        )
        for path in ("/a", "/b?id=1", "/b?id=2"):
            self.site.page(f"https://example.com{path}", f"<p>{path}</p>")

        urls = [page.url for page in crawl()]
        self.assertEqual(
            urls[1:],
            [
                "https://example.com/a",
                "https://example.com/b?id=1",
                "https://example.com/b?id=2",
            ],
        )

    def test_redirect_off_the_site_is_out_of_scope(self):
        self.site.page("https://example.com/", links("/away"))
        self.site.redirect("https://example.com/away", "https://other.com/landing")
        self.site.page("https://other.com/landing", "<p>Elsewhere</p>")

        away = crawl()[1]
        self.assertEqual((away.error, away.text), ("off_scope", ""))

    def test_rate_limit_stops_the_crawl(self):
        self.site.page("https://example.com/", links("/a", "/b"))
        self.site.add("https://example.com/a", status=429, **{"Retry-After": "1"})
        crawler = WebCrawler("https://example.com")

        pages = list(crawler.crawl())
        self.assertEqual([page.http_status for page in pages], [200, 429])
        self.assertEqual(crawler.stopped_reason, "rate_limited")
        self.assertEqual(self.site.requested.count("https://example.com/a"), 3)

    def test_a_rate_limit_keeps_the_rest_of_its_batch(self):
        self.site.set_limits(concurrent_requests=3)
        self.site.page("https://example.com/", links("/a", "/b", "/c"))
        self.site.add("https://example.com/a", status=429)
        self.site.page("https://example.com/b", links("/d"))
        self.site.page("https://example.com/c", "<p>C</p>")
        crawler = WebCrawler("https://example.com")

        urls = [page.url for page in crawler.crawl()]
        self.assertEqual(
            urls[1:],
            ["https://example.com/a", "https://example.com/b", "https://example.com/c"],
        )
        self.assertEqual(crawler.stopped_reason, "rate_limited")
        self.assertNotIn("https://example.com/d", self.site.requested)

    def test_reads_a_batch_of_pages_at_the_same_time(self):
        self.site.set_limits(concurrent_requests=3)
        self.site.page("https://example.com/", links("/a", "/b", "/c"))
        together = threading.Barrier(3, timeout=5)
        respond = self.site.respond

        def respond_together(pool, connection, method, path, *args, **kwargs):
            if path in ("/a", "/b", "/c"):
                together.wait()
            return respond(pool, connection, method, path, *args, **kwargs)

        self.site.respond = respond_together
        self.assertEqual(len(crawl()), 4)

    def test_site_with_a_crawl_delay_is_read_one_page_at_a_time(self):
        self.site.set_limits(concurrent_requests=3)
        self.site.add(
            "https://example.com/robots.txt",
            "User-agent: *\nCrawl-delay: 1",
            "text/plain",
        )
        self.site.page("https://example.com/", links("/a", "/b", "/c"))
        with patch("helpdesk.article_import.crawler.time.sleep") as sleep:
            self.assertEqual(len(crawl()), 4)
        self.assertEqual(sleep.call_count, 3)

    def test_crawl_stops_at_the_time_limit(self):
        self.site.page("https://example.com/", links("/a", "/b"))
        self.site.page("https://example.com/a", "<p>A</p>")
        crawler = WebCrawler("https://example.com")
        pages = crawler.crawl()

        self.assertEqual(next(pages).url, "https://example.com")
        crawler.fetcher.deadline = 0.1
        self.assertEqual(list(pages), [])
        self.assertEqual(crawler.stopped_reason, "time_limit")

    def test_waits_between_requests_for_the_longer_of_setting_and_crawl_delay(self):
        self.site.add(
            "https://example.com/robots.txt",
            "User-agent: *\nCrawl-delay: 2",
            "text/plain",
        )
        self.site.page("https://example.com/", links("/a"))
        with patch("helpdesk.article_import.crawler.time.sleep") as sleep:
            crawl()
        self.assertAlmostEqual(sleep.call_args.args[0], 2, delta=0.1)

    def test_forbidding_or_unreadable_robots_txt_stops_the_crawl(self):
        self.site.page("https://example.com/", links("/a"))
        unreadable = f"User-agent: *\nCrawl-delay: {'9' * 5000}"
        for robots in (
            {"body": "User-agent: *\nDisallow: /", "content_type": "text/plain"},
            {"body": unreadable, "content_type": "text/plain"},
            {"status": 503},
        ):
            with self.subTest(robots=robots):
                self.site.add("https://example.com/robots.txt", **robots)
                self.site.requested.clear()
                crawler = WebCrawler("https://example.com")
                self.assertEqual(list(crawler.crawl()), [])
                self.assertEqual(crawler.stopped_reason, "robots_blocked")
                self.assertNotIn("https://example.com/", self.site.requested)

    def test_more_pages_than_the_limit_stops_at_the_page_limit(self):
        self.site.page("https://example.com/", links("/a", "/b"))
        crawler = WebCrawler("https://example.com", max_pages=2)
        self.assertEqual(len(list(crawler.crawl())), 2)
        self.assertEqual(crawler.stopped_reason, "page_limit")

        crawler = WebCrawler("https://example.com", max_pages=3)
        self.assertEqual(len(list(crawler.crawl())), 3)
        self.assertIsNone(crawler.stopped_reason)

    def test_cancel_stops_before_the_next_batch(self):
        self.site.page("https://example.com/", links("/a", "/b"))
        stop = []
        crawler = WebCrawler(
            "https://example.com", is_stop_requested=lambda: bool(stop)
        )
        pages = crawler.crawl()
        self.assertEqual(next(pages).url, "https://example.com")
        stop.append(True)
        self.assertEqual(list(pages), [])
        self.assertEqual(crawler.stopped_reason, "cancelled")

    def test_known_pages_are_followed_without_being_read_or_counted(self):
        self.site.page("https://example.com/", links("/a"))
        self.site.page("https://example.com/a", "<p>A</p>")
        self.site.page("https://example.com/b", "<p>B</p>")
        known = {
            normalize_url("https://example.com"): ["https://example.com/b"],
            normalize_url("https://example.com/a"): [],
        }
        crawler = WebCrawler("https://example.com", max_pages=1, known_pages=known)
        self.assertEqual(
            [page.url for page in crawler.crawl()], ["https://example.com/b"]
        )
        self.assertNotIn("https://example.com/", self.site.requested)
        self.assertNotIn("https://example.com/a", self.site.requested)
        self.assertIsNone(crawler.stopped_reason)

    def test_redirects_to_known_pages_leave_a_resumed_crawl_its_limit(self):
        old = [f"https://example.com/old-{number}" for number in range(3)]
        for url in old:
            self.site.redirect(url, url.replace("old", "new"))
            self.site.page(url.replace("old", "new"), "<p>Read before</p>")
        self.site.page("https://example.com/b", "<p>B</p>")
        known = {normalize_url(url.replace("old", "new")): [] for url in old}
        known[normalize_url("https://example.com")] = [*old, "https://example.com/b"]
        crawler = WebCrawler("https://example.com", max_pages=1, known_pages=known)
        self.assertEqual(
            [page.url for page in crawler.crawl()], ["https://example.com/b"]
        )
        self.assertEqual(crawler.frontier.pages_found, 5)
        self.assertIsNone(crawler.stopped_reason)

    def test_include_paths_limit_the_links_followed(self):
        self.site.page("https://example.com/", links("/guide/a", "/blog/b", "/guide/c"))
        pages = crawl(include_paths=("/guide/",), exclude_paths=("/guide/c",))
        self.assertEqual(
            [page.url for page in pages],
            ["https://example.com", "https://example.com/guide/a"],
        )

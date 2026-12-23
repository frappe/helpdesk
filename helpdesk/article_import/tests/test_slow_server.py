import http.server
import threading
import time
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.tests.fake_site import limits
from helpdesk.article_import.tests.test_fetch import scrape


class TestSlowServer(IntegrationTestCase):
    """A real socket: a body dripped slower than the page timeout must stop at the deadline."""

    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}/drip"
        self.enterContext(patch("frappe.utils.safe_exec.validate_request_url"))
        self.enterContext(patch("frappe.utils.safe_exec.validate_request_address"))
        self.limits = limits(page_timeout=1)
        self.enterContext(
            patch.object(
                CrawlLimits, "from_settings", side_effect=lambda *args: self.limits
            )
        )

    def test_slow_body_stops_at_the_deadline(self):
        started = time.monotonic()
        self.assertEqual(scrape(self.url).error, "timed_out")
        self.assertLess(time.monotonic() - started, 3)

    def test_a_page_the_crawl_has_no_time_left_for_stops_at_its_time_limit(self):
        crawler = WebCrawler(self.url)
        started = time.monotonic()
        crawler.fetcher.deadline = started + 0.3
        self.assertEqual(crawler.fetch(self.url).error, "time_limit")
        self.assertLess(time.monotonic() - started, 1)


class DripHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        try:
            for _ in range(50):
                self.wfile.write(b"<p>x</p>")
                self.wfile.flush()
                time.sleep(0.1)
        except BrokenPipeError:
            pass

    def log_message(self, *args):
        pass

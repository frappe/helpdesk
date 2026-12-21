import http.server
import threading
import time
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from helpdesk.knowledge_source.limits import CrawlLimits
from helpdesk.knowledge_source.tests.fake_site import limits
from helpdesk.knowledge_source.tests.test_fetch import scrape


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

    def test_headers_sent_a_byte_at_a_time_stop_at_the_deadline(self):
        self.limits = limits(page_timeout=1, max_retries=0, max_wait=0)
        started = time.monotonic()
        self.assertEqual(
            scrape(self.url.replace("/drip", "/trickle")).error, "timed_out"
        )
        self.assertLess(time.monotonic() - started, 3)
        self.assertTrue(
            DripHandler.closed.wait(2), "the timed-out request is still running"
        )


class DripHandler(http.server.BaseHTTPRequestHandler):
    closed = threading.Event()

    def do_GET(self):
        if self.path == "/trickle":
            return self.trickle(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n" + b"X: y\r\n" * 50
            )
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

    def trickle(self, data: bytes):
        DripHandler.closed.clear()
        try:
            for byte in data:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError):
            DripHandler.closed.set()

    def log_message(self, *args):
        pass

import time
from dataclasses import dataclass
from email.message import Message
from functools import cached_property
from urllib.parse import urldefrag

import requests
from urllib3.exceptions import HTTPError, ReadTimeoutError
from urllib3.util.retry import Retry

from helpdesk.article_import.limits import CrawlLimits

CHUNK_SIZE = 8 * 1024
RETRY_STATUSES = (429, 500, 502, 503, 504)
STATUS_ERRORS = {
    401: "blocked",
    403: "blocked",
    404: "not_found",
    410: "not_found",
    429: "blocked",
}
TIME_LIMIT = "time_limit"


class FetchError(Exception):
    def __init__(
        self, code: str, status: int | None = None, final_url: str | None = None
    ):
        super().__init__(code, status, final_url)
        self.code = code
        self.status = status
        self.final_url = final_url


@dataclass
class Download:
    url: str
    final_url: str
    status: int
    content_type: str
    charset: str | None
    content: bytes

    @cached_property
    def text(self) -> str:
        return self.content.decode(self.charset or "utf-8", errors="replace")


class Fetcher:
    """GETs URLs through frappe's SSRF-guarded session, which checks every redirect, within the crawl's size and time limits."""

    def __init__(self, limits: CrawlLimits, deadline: float | None = None):
        self.limits = limits
        self.deadline = deadline
        self.session = self.build_session()

    def build_session(self) -> requests.Session:
        from frappe.utils.safe_exec import get_safe_request_session

        session = get_safe_request_session()
        session.max_redirects = self.limits.max_redirects
        session.headers["User-Agent"] = self.limits.user_agent
        retry = self.retry_policy()
        for adapter in set(session.adapters.values()):
            adapter.max_retries = retry
        return session

    def retry_policy(self) -> "CappedRetry":
        return CappedRetry(
            total=self.limits.max_retries,
            backoff_factor=0.5,
            status_forcelist=RETRY_STATUSES,
            raise_on_status=False,
            max_wait=self.limits.max_wait,
        )

    def get(self, url: str, max_bytes: int, timeout: float) -> Download:
        """No request outlasts the crawl's own time: one it cuts short is a `TIME_LIMIT`, not a slow page."""
        if self.time_left <= 0:
            raise FetchError(TIME_LIMIT)
        try:
            return self.download(url, max_bytes, min(timeout, self.time_left))
        except FetchError as e:
            if e.code == "timed_out" and self.time_left <= 0:
                raise FetchError(TIME_LIMIT) from e
            raise

    @property
    def time_left(self) -> float:
        if self.deadline is None:
            return float("inf")
        return self.deadline - time.monotonic()

    def download(self, url: str, max_bytes: int, timeout: float) -> Download:
        deadline = time.monotonic() + timeout
        response = self.send(url, timeout)
        try:
            return self.read(url, response, deadline, max_bytes)
        finally:
            response.close()

    def send(self, url: str, timeout: float) -> requests.Response:
        from frappe.utils.safe_exec import BlockedRequest

        try:
            return self.session.get(url, stream=True, timeout=timeout)
        except BlockedRequest as e:
            raise FetchError("blocked") from e
        except requests.TooManyRedirects as e:
            raise FetchError("too_many_redirects") from e
        except requests.Timeout as e:
            raise FetchError("timed_out") from e
        except (requests.RequestException, HTTPError, ValueError) as e:
            raise FetchError("failed") from e

    def read(
        self, url: str, response: requests.Response, deadline: float, max_bytes: int
    ) -> Download:
        status = response.status_code
        if status >= 300:
            raise FetchError(status_error(status), status, response.url)
        header = Message()
        header["content-type"] = response.headers.get("Content-Type", "")
        content = read_capped(response, deadline, max_bytes)
        charset = known_charset(header.get_content_charset())
        return Download(
            url,
            urldefrag(response.url).url,
            status,
            header.get_content_type(),
            charset,
            content,
        )


class CappedRetry(Retry):
    def __init__(self, *args, max_wait: float = 0, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_wait = max_wait

    def new(self, **kwargs) -> "CappedRetry":
        return super().new(max_wait=self.max_wait, **kwargs)

    def get_retry_after(self, response):
        retry_after = super().get_retry_after(response)
        return None if retry_after is None else min(retry_after, self.max_wait)


def status_error(status: int) -> str:
    if status >= 500:
        return "server_error"
    return STATUS_ERRORS.get(status, "failed")


def read_capped(response: requests.Response, deadline: float, max_bytes: int) -> bytes:
    """The decoded body, one network read at a time, so the deadline is checked between reads."""
    body = bytearray()
    try:
        while chunk := response.raw.read1(CHUNK_SIZE, decode_content=True):
            body += chunk
            if len(body) > max_bytes:
                raise FetchError("too_large", response.status_code, response.url)
            if time.monotonic() > deadline:
                raise FetchError("timed_out", response.status_code, response.url)
    except ReadTimeoutError as e:
        raise FetchError("timed_out", response.status_code, response.url) from e
    except (requests.RequestException, HTTPError) as e:
        raise FetchError("failed", response.status_code, response.url) from e
    return bytes(body)


def known_charset(charset: str | None) -> str | None:
    if not charset:
        return None
    try:
        # some codecs are not text, or decode to what cannot be stored
        b"\\ud83d".decode(charset, errors="replace").encode()
    except LookupError, ValueError:
        return None
    return charset

import ipaddress
import re
import socket
from contextlib import suppress
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import frappe
import idna
from frappe import _
from requests.models import PreparedRequest

MAX_URL_LENGTH = 2048
# What the URL fields of HD Article Import and HD Article Import Page have room for.
MAX_URL_FIELD_LENGTH = 500
WEB_SCHEMES = ("http", "https")
INDEX_FILE = re.compile(r"/index\.(?:html?|php|md)$")
# a site can name one page as page, page.html and page.md
PAGE_SUFFIX = re.compile(r"\.(?:html?|md)$")
DEFAULT_PORT = re.compile(r":(?:80|443)$")
HOST_AND_PORT = re.compile(r"(.*?)(:\d+)?", re.S)
TRACKING_PARAMETERS = re.compile(r"^(?:utm_.*|fbclid|gclid|msclkid|mc_cid|mc_eid)$")


def validate_source_url(url: str) -> str:
    url = (url or "").strip()
    if not frappe.utils.validate_url(url, valid_schemes=WEB_SCHEMES):
        frappe.throw(
            _("Use the full address, starting with https://"),
            title=_("Invalid URL"),
        )
    if urlsplit(url).username:
        # it would be stored and shown to every agent
        frappe.throw(
            _("Remove the user name and password from the address."),
            title=_("Invalid URL"),
        )
    validate_public_url(url)
    return url


def validate_public_url(url: str):
    from frappe.utils.safe_exec import BlockedRequest, validate_request_url

    try:
        validate_request_url(url)
    except BlockedRequest, UnicodeError:
        frappe.throw(
            _(
                "{0} can't be imported. It must be a public web address that this server can reach."
            ).format(url),
            BlockedRequest,
            title=_("URL not allowed"),
        )


def absolute_url(base: str, href: str) -> str | None:
    request = PreparedRequest()
    try:
        request.prepare_url(urljoin(base, href.strip()), None)
    except ValueError:
        return None
    return request.url if len(request.url) <= MAX_URL_LENGTH else None


def display_url(url: str) -> str:
    return url.split("://", 1)[-1].rstrip("/")


def is_storable_url(url: str) -> bool:
    return len(url) <= MAX_URL_FIELD_LENGTH and urlsplit(url).scheme in WEB_SCHEMES


def is_sitemap_url(url: str) -> bool:
    return urlsplit(url).path.endswith(".xml")


def page_address(url: str) -> str:
    """A page's address however a link spells it: no scheme, `www.`, closing slash or `.html`."""
    return normalize_url(url).partition("://")[2]


def website_key(url: str) -> str:
    """What makes two start addresses the same website: a query string does not change what is read."""
    return normalize_url(url).partition("?")[0]


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme.lower() in WEB_SCHEMES else parts.scheme.lower()
    netloc = DEFAULT_PORT.sub("", parts.netloc.rsplit("@", 1)[-1])
    host, port = HOST_AND_PORT.fullmatch(netloc).groups(default="")
    netloc = f"{canonical_host(host).removeprefix('www.')}{port}"
    path = PAGE_SUFFIX.sub("", INDEX_FILE.sub("", parts.path)).rstrip("/") or "/"
    return urlunsplit((scheme, netloc, path, normalize_query(parts.query), ""))


def normalize_query(query: str) -> str:
    parameters = parse_qsl(query, keep_blank_values=True)
    return urlencode(
        sorted(
            (key, value)
            for key, value in parameters
            if not TRACKING_PARAMETERS.match(key)
        )
    )


def bare_host(url: str) -> str:
    return canonical_host(urlsplit(url).hostname or "").removeprefix("www.")


def canonical_host(host: str) -> str:
    """The host as a resolver reads it, e.g. `127.1` is `127.0.0.1`, and a name as requests sends it."""
    host = host.strip(".").lower()
    with suppress(OSError):
        return socket.inet_ntoa(socket.inet_aton(host))
    with suppress(ValueError):
        address = ipaddress.ip_address(host)
        return str(getattr(address, "ipv4_mapped", None) or address)
    if host.isascii():
        return host
    try:
        return idna.encode(host, uts46=True).decode()
    except UnicodeError:
        return host

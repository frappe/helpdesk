import ipaddress
import socket
from contextlib import suppress
from urllib.parse import urljoin

from requests.models import PreparedRequest

MAX_URL_LENGTH = 2048


def absolute_url(base: str, href: str) -> str | None:
    """`href` resolved against `base` as requests sends it. None when malformed or too long."""
    request = PreparedRequest()
    try:
        request.prepare_url(urljoin(base, href.strip()), None)
    except ValueError:
        return None
    return request.url if len(request.url) <= MAX_URL_LENGTH else None


def display_url(url: str) -> str:
    """The address as people write it, without its scheme."""
    return url.split("://", 1)[-1].rstrip("/")


def canonical_host(host: str) -> str:
    """The host as a resolver reads it, e.g. `127.1` is `127.0.0.1`."""
    host = host.strip(".").lower()
    with suppress(OSError):
        return socket.inet_ntoa(socket.inet_aton(host))
    with suppress(ValueError):
        address = ipaddress.ip_address(host)
        return str(getattr(address, "ipv4_mapped", None) or address)
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host

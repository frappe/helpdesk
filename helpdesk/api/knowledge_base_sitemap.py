from collections.abc import Iterable
from html import unescape
from itertools import groupby
from operator import attrgetter
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_url
from frappe.utils.caching import redis_cache
from frappe.website.page_renderers.base_renderer import BaseRenderer
from frappe.website.page_renderers.template_page import TemplatePage
from frappe.website.utils import cleanup_page_name
from frappe.www import robots
from werkzeug.wrappers import Response

from helpdesk.helpdesk.doctype.hd_article.hd_article import make_article_filters
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    get_category_labels,
)
from helpdesk.helpdesk.hooks.studio_app import get_brand_name

ARTICLE_FIELDS = ["name", "title", "category", "modified"]
PUBLIC_CACHE_CONTROL = "public, max-age=300"
SITEMAP_TEMPLATE = "frappe/www/sitemap.xml"
# kb-public stays crawlable: its old article URLs redirect to /help
DEFAULT_ROBOTS_TEXT = """User-agent: *
Allow: /
Allow: /helpdesk/kb-public
Disallow: /helpdesk/

Sitemap: {sitemap_url}
# An index of the knowledge base for LLMs: {llms_text_url}
"""


class CrawlerPage(BaseRenderer):
    """Serves /llms.txt, /sitemap.xml and /robots.txt."""

    def can_render(self) -> bool:
        # without public articles the site's own sitemap page answers, unchanged
        if self.path == "sitemap.xml":
            return bool(get_public_articles())
        return self.path in get_pages()

    def render(self) -> Response:
        get_text, content_type = get_pages()[self.path]
        response = Response(get_text(), content_type=f"{content_type}; charset=utf-8")
        # the same for every reader, so browsers and CDNs may reuse it
        response.headers["Cache-Control"] = PUBLIC_CACHE_CONTROL
        return response


def get_pages() -> dict[str, tuple]:
    return {
        "llms.txt": (get_llms_text, "text/markdown"),
        "sitemap.xml": (get_sitemap, "application/xml"),
        "robots.txt": (get_robots_text, "text/plain"),
    }


def get_llms_text() -> str:
    brand_name = get_brand_name()
    title = f"# {brand_name}\n\n"
    if not is_knowledge_base_public():
        sign_in = _("Sign in at {0} to read the knowledge base.")
        return title + sign_in.format(get_url("/login"))
    summary = _(
        "Help center articles for {0}, built on Frappe Helpdesk. Each link below returns the full article as Markdown."
    ).format(brand_name)
    return f"{title}> {summary}\n" + "".join(get_category_sections())


def get_category_sections() -> list[str]:
    """One block per category, sorted by category then title: `["\\n## Billing\\n\\n- [Invoices](...)\\n", ...]`."""
    articles = get_public_articles()
    set_category_labels(articles)
    articles.sort(key=attrgetter("category_label", "title"))
    return [
        get_category_section(label, group)
        for label, group in groupby(articles, key=attrgetter("category_label"))
    ]


def set_category_labels(articles: list[frappe._dict]) -> None:
    """Adds the category's display name to each article: `article.category_label = "Billing › Refunds"`."""
    labels = get_category_labels(list({article.category for article in articles}))
    for article in articles:
        article.category_label = labels[article.category]


def get_category_section(label: str, articles: Iterable[frappe._dict]) -> str:
    """A heading and its links: `"\\n## Billing\\n\\n- [Invoices](...)\\n- [Refunds](...)\\n"`."""
    items = "".join(f"{get_markdown_list_item(article)}\n" for article in articles)
    return f"\n## {label}\n\n{items}"


def get_markdown_list_item(article: frappe._dict) -> str:
    """One link line, brackets in the title escaped: `- [Invoices \\[2026\\]](<site>/help/articles/<name>-invoices-2026.md)`."""
    # one line: a line break in a title would start a new Markdown block
    # titles are stored HTML-escaped: `&amp;` for `&`
    title = " ".join(unescape(article.title).split())
    title = title.replace("[", "\\[").replace("]", "\\]")
    return f"- [{title}]({get_article_url(article)}.md)"


def get_sitemap() -> str:
    article_links = [
        {"loc": get_article_url(article), "lastmod": f"{article.modified:%Y-%m-%d}"}
        for article in get_public_articles()
    ]
    links = get_website_links() + article_links
    # a fixed template path, and article URLs are quoted
    return frappe.render_template(SITEMAP_TEMPLATE, {"links": links})  # nosemgrep


def get_website_links() -> list[dict]:
    """What /sitemap.xml lists without Helpdesk: Frappe's page, or an app's override of it."""
    page = TemplatePage("sitemap.xml")
    if not page.can_render():
        return []
    page.set_pymodule()
    return frappe.get_module(page.pymodule_name).get_context(frappe._dict())["links"]


def get_article_url(article: frappe._dict) -> str:
    return get_url(
        quote(f"/help/articles/{article.name}-{cleanup_page_name(article.title)}")
    )


def get_robots_text() -> str:
    admin_text = robots.get_context(frappe._dict())["robots_txt"]
    if admin_text:
        return admin_text
    return DEFAULT_ROBOTS_TEXT.format(
        sitemap_url=get_url("/sitemap.xml"),
        llms_text_url=get_url("/llms.txt"),
    )


@redis_cache(ttl=5 * 60)
def get_public_articles() -> list[frappe._dict]:
    """What a guest may read: crawlers never sign in, so one cached list serves everyone."""
    if not is_knowledge_base_public():
        return []
    return frappe.get_all(
        "HD Article",
        filters=make_article_filters("Guest", category=["is", "set"]),
        fields=ARTICLE_FIELDS,
    )


def clear_public_articles(doc=None, method=None) -> None:
    """An article that is unpublished or hidden leaves the crawler pages at once, not when the cache expires."""
    get_public_articles.clear_cache()
    # a request that ran before this commit may have cached the old list again
    frappe.db.after_commit.add(get_public_articles.clear_cache)


def is_knowledge_base_public() -> bool:
    return bool(frappe.db.get_single_value("HD Settings", "public_knowledge_base"))

from itertools import groupby
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_url
from frappe.website.page_renderers.base_renderer import BaseRenderer
from frappe.website.utils import cleanup_page_name
from frappe.www import robots
from werkzeug.wrappers import Response

from helpdesk.helpdesk.doctype.hd_article.hd_article import make_article_filters
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    get_category_labels,
)
from helpdesk.helpdesk.hooks.studio_app import get_brand_name
from helpdesk.utils import can_read_knowledge_base

LLMS_TEXT_PATH = "llms.txt"
SITEMAP_PATH = "help/sitemap.xml"
SITEMAP_ENDPOINT = "help-sitemap"
ROBOTS_PATH = "robots.txt"
SITEMAP_TEMPLATE = "frappe/www/sitemap.xml"
ARTICLE_FIELDS = ["name", "title", "category", "modified"]
DEFAULT_ROBOTS_TEXT = """User-agent: *
Allow: /
Disallow: /helpdesk/

Sitemap: {sitemap_url}
# An index of the knowledge base for LLMs: {llms_text_url}
"""


class LlmsTextPage(BaseRenderer):
    def can_render(self) -> bool:
        return self.path == LLMS_TEXT_PATH

    def render(self) -> Response:
        return Response(get_llms_text(), content_type="text/markdown; charset=utf-8")


class KnowledgeBaseSitemapPage(BaseRenderer):
    def can_render(self) -> bool:
        return self.path == SITEMAP_ENDPOINT

    def render(self) -> Response:
        return Response(get_sitemap(), content_type="application/xml; charset=utf-8")


class RobotsTextPage(BaseRenderer):
    def can_render(self) -> bool:
        return self.path == ROBOTS_PATH

    def render(self) -> Response:
        return Response(get_robots_text(), content_type="text/plain; charset=utf-8")


def add_llms_text_link(response, request) -> None:
    """Lets LLMs find the index from any portal page, whose HTML the Studio renderer owns."""
    if request.path == "/help" or request.path.startswith("/help/"):
        response.headers.add(
            "Link",
            f'<{get_url(f"/{LLMS_TEXT_PATH}")}>; rel="describedby"; type="text/markdown"',
        )


def get_llms_text() -> str:
    title = f"# {get_brand_name()}\n\n"
    if not can_read_knowledge_base():
        return title + _("Sign in at {0} to read the knowledge base.").format(
            get_url("/login")
        )
    summary = _(
        "Help center articles for {0}, built on Frappe Helpdesk. Each link below returns the full article as Markdown."
    )
    return f"{title}> {summary.format(get_brand_name())}\n" + "".join(
        get_category_sections()
    )


def get_category_sections() -> list[str]:
    articles = get_readable_articles()
    if not articles:
        return []
    labels = get_category_labels(
        list({row.category for row in articles if row.category})
    )
    other = _("Other")
    articles.sort(
        key=lambda row: (not row.category, labels.get(row.category, other), row.title)
    )
    return [
        f"\n## {label}\n\n" + "".join(f"{get_article_link(row)}\n" for row in rows)
        for label, rows in groupby(
            articles, key=lambda row: labels.get(row.category, other)
        )
    ]


def get_article_link(article) -> str:
    title = article.title.replace("[", "\\[").replace("]", "\\]")
    return f"- [{title}]({get_url(f'/help/articles/{article.name}.md')})"


def get_sitemap() -> str:
    articles = get_readable_articles() if can_read_knowledge_base() else []
    links = [
        {"loc": get_portal_url(row), "lastmod": f"{row.modified:%Y-%m-%d}"}
        for row in articles
    ]
    return frappe.render_template(SITEMAP_TEMPLATE, {"links": links})  # nosemgrep


def get_portal_url(article) -> str:
    return get_url(
        quote(f"/help/articles/{article.name}-{cleanup_page_name(article.title)}")
    )


def get_robots_text() -> str:
    return robots.get_context(frappe._dict())[
        "robots_txt"
    ] or DEFAULT_ROBOTS_TEXT.format(
        sitemap_url=get_url(f"/{SITEMAP_PATH}"),
        llms_text_url=get_url(f"/{LLMS_TEXT_PATH}"),
    )


def get_readable_articles() -> list[frappe._dict]:
    # make_article_filters limits the rows to what the caller may read
    return frappe.get_all(
        "HD Article", filters=make_article_filters(), fields=ARTICLE_FIELDS
    )

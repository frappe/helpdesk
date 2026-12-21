from collections.abc import Iterable
from itertools import groupby
from operator import attrgetter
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
# a route rule maps SITEMAP_PATH here: matching the path itself does not render
SITEMAP_ENDPOINT = "help-sitemap"
ROBOTS_PATH = "robots.txt"
SITEMAP_TEMPLATE = "frappe/www/sitemap.xml"
ARTICLE_FIELDS = ["name", "title", "category", "modified"]
# kb-public stays crawlable: its old article URLs redirect to /help
DEFAULT_ROBOTS_TEXT = """User-agent: *
Allow: /
Allow: /helpdesk/kb-public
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


def get_llms_text() -> str:
    brand_name = get_brand_name()
    title = f"# {brand_name}\n\n"
    if not can_read_knowledge_base():
        sign_in = _("Sign in at {0} to read the knowledge base.")
        return title + sign_in.format(get_url("/login"))
    summary = _(
        "Help center articles for {0}, built on Frappe Helpdesk. Each link below returns the full article as Markdown."
    ).format(brand_name)
    return f"{title}> {summary}\n" + "".join(get_category_sections())


def get_category_sections() -> list[str]:
    articles = get_readable_articles()
    set_category_labels(articles)
    articles.sort(key=attrgetter("category_label", "title"))
    return [
        get_category_section(label, group)
        for label, group in groupby(articles, key=attrgetter("category_label"))
    ]


def set_category_labels(articles: list[frappe._dict]) -> None:
    labels = get_category_labels(list({article.category for article in articles}))
    for article in articles:
        article.category_label = labels[article.category]


def get_category_section(label: str, articles: Iterable[frappe._dict]) -> str:
    items = "".join(f"{get_markdown_list_item(article)}\n" for article in articles)
    return f"\n## {label}\n\n{items}"


def get_markdown_list_item(article: frappe._dict) -> str:
    title = article.title.replace("[", "\\[").replace("]", "\\]")
    return f"- [{title}]({get_url(f'/help/articles/{article.name}.md')})"


def get_sitemap() -> str:
    links = [
        {"loc": get_article_url(article), "lastmod": f"{article.modified:%Y-%m-%d}"}
        for article in get_readable_articles()
    ]
    return frappe.render_template(
        SITEMAP_TEMPLATE, {"links": links}
    )  # nosemgrep: fixed template path, URLs are quoted


def get_article_url(article: frappe._dict) -> str:
    return get_url(
        quote(f"/help/articles/{article.name}-{cleanup_page_name(article.title)}")
    )


def get_robots_text() -> str:
    admin_text = robots.get_context(frappe._dict())["robots_txt"]
    if admin_text:
        return admin_text
    return DEFAULT_ROBOTS_TEXT.format(
        sitemap_url=get_url(f"/{SITEMAP_PATH}"),
        llms_text_url=get_url(f"/{LLMS_TEXT_PATH}"),
    )


def get_readable_articles() -> list[frappe._dict]:
    if not can_read_knowledge_base():
        return []
    return frappe.get_all(
        "HD Article",
        filters=make_article_filters(category=["is", "set"]),
        fields=ARTICLE_FIELDS,
    )

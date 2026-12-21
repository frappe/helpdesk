import frappe

from helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source import (
    HDKnowledgeSource,
)
from helpdesk.knowledge_source.crawler import WebCrawler
from helpdesk.knowledge_source.source_crawl import SourceCrawl
from helpdesk.utils import agent_manager_only, agent_only

SOURCE = "HD Knowledge Source"
PAGE = "HD Crawled Page"
CATEGORY = "HD Article Category"
PAGE_FIELDS = [
    "name",
    "url",
    "title",
    "change_status",
    "error",
    "article",
    "content_hash",
    "imported_hash",
]


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def create_source(url: str, category_name: str) -> str:
    """Creates a source for a website and starts crawling it. Its articles go to the category of that name, made if new.
    It replaces an earlier import of the site whose articles were all deleted."""
    for earlier in sources_for_url(url):
        if not earlier.is_in_use:
            earlier.delete()
    source = frappe.new_doc(SOURCE, url=url, category=category_named(category_name))
    source.page_limit = source.allowed_pages
    source.insert()
    source.start_crawl()
    return source.name


@frappe.whitelist()
@agent_manager_only
def find_source(url: str) -> dict | None:
    """The import that already has this website's articles, to sync instead of importing them twice."""
    for source in sources_for_url(url):
        if source.is_in_use:
            category_name = frappe.db.get_value(
                CATEGORY, source.category, "category_name"
            )
            return {
                "name": source.name,
                "url": source.url,
                "category_name": category_name,
            }
    return None


@frappe.whitelist()
@agent_manager_only
def has_markdown(url: str) -> bool:
    """Whether the site offers its pages as Markdown, which imports cleaner than HTML."""
    return WebCrawler(url).has_markdown()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def start_crawl(source: str, resume: bool = False):
    """Crawls the site again; changed pages are flagged or update their articles. `resume` reads on past a raised page limit."""
    get_source_doc(source, "write").start_crawl(resume=resume)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def cancel_crawl(source: str):
    get_source_doc(source, "write").cancel_crawl()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def retry_page(page: str) -> str | None:
    """Reads a failed page again and drafts its article. Returns the reason code if it still can't be read."""
    failed = frappe.get_doc(PAGE, page)
    return SourceCrawl(get_source_doc(failed.source, "write")).retry_page(failed.url)


@frappe.whitelist()
@agent_only
def get_source(source: str) -> dict:
    """The source with its status and category name."""
    doc = get_source_doc(source, "read")
    doc.reset_if_stuck()
    return {
        **doc.as_dict(no_default_fields=True),
        "name": doc.name,
        "category_name": frappe.db.get_value(CATEGORY, doc.category, "category_name"),
    }


@frappe.whitelist()
@agent_only
def get_pages(source: str) -> list[dict]:
    """All of the source's crawled pages, each with whether its article is behind the page."""
    get_source_doc(source, "read")
    pages = frappe.get_all(
        PAGE, filters={"source": source}, fields=PAGE_FIELDS, order_by="url asc"
    )
    for page in pages:
        page.needs_review = (
            bool(page.article) and page.imported_hash != page.content_hash
        )
    return pages


def category_named(category_name: str) -> str:
    """The top-level category with this name, so two imports share one instead of making two."""
    existing = frappe.db.get_value(
        CATEGORY,
        {"category_name": category_name, "parent_article_category": ("is", "not set")},
    )
    return existing or new_category(category_name)


def new_category(category_name: str) -> str:
    category = frappe.get_doc(
        {"doctype": CATEGORY, "category_name": category_name, "icon": "lucide-globe"}
    )
    return category.insert().name


def sources_for_url(url: str) -> list[HDKnowledgeSource]:
    return [
        frappe.get_doc(SOURCE, name) for name in HDKnowledgeSource.names_for_url(url)
    ]


def get_source_doc(source: str, permission: str):
    doc = frappe.get_doc(SOURCE, source)
    doc.check_permission(permission)
    return doc

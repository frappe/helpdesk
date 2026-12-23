import frappe
from frappe import _
from frappe.utils import strip_html

from helpdesk.docs_import.crawler import WebCrawler
from helpdesk.docs_import.limits import CrawlLimits
from helpdesk.docs_import.sections import list_sections, new_category
from helpdesk.docs_import.source_crawl import SourceCrawl
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    PROGRESS_FIELDS,
    HDArticleImport,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    get_shown_pages,
)
from helpdesk.utils import agent_manager_only

SOURCE = "HD Article Import"
PAGE = "HD Article Import Page"
CATEGORY = "HD Article Category"
# without the pages the site listed: only the crawler needs them, and there can be thousands
SOURCE_FIELDS = (
    "name",
    "url",
    "category",
    "group_by_section",
    "auto_sync",
    "include_paths",
    "exclude_paths",
    *PROGRESS_FIELDS,
)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def create_source(
    url: str,
    category_name: str,
    auto_sync: str | None = None,
    include_paths: str | None = None,
    exclude_paths: str | None = None,
    group_by_section: bool = True,
) -> str:
    for earlier in sources_for_url(url):
        if not earlier.is_in_use:
            earlier.delete()
    source = frappe.new_doc(SOURCE, url=url, category=category_named(category_name))
    source.auto_sync = auto_sync or source.auto_sync
    source.include_paths = include_paths
    source.exclude_paths = exclude_paths
    source.group_by_section = group_by_section
    source.insert()
    source.start_crawl()
    return source.name


@frappe.whitelist()
@agent_manager_only
def find_source(url: str) -> dict | None:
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


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def has_markdown(url: str) -> bool:
    return WebCrawler(url).has_markdown()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def check_site(url: str) -> dict:
    """What the import dialog asks of a site before it starts, in one visit."""
    crawler = WebCrawler(url)
    return {"has_markdown": crawler.has_markdown(), **list_sections(crawler)}


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def start_crawl(source: str, resume: bool = False):
    get_source_doc(source, "write").start_crawl(resume=resume)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def cancel_crawl(source: str):
    get_source_doc(source, "write").cancel_crawl()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def discard_sync(source: str):
    get_source_doc(source, "write").discard_unfinished_sync()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def retry_page(page: str) -> str | None:
    """Reads a failed page again and drafts its article. Returns the reason code if it still can't be read."""
    failed = frappe.get_doc(PAGE, page)
    return SourceCrawl(get_source_doc(failed.source, "write")).retry_page(failed.url)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def skip_page(page: str):
    """Leaves a page out of later syncs and takes it off the import's pages."""
    skipped = frappe.get_doc(PAGE, page)
    get_source_doc(skipped.source, "write")
    skipped.skip()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def update_article(page: str):
    """Replaces a changed page's article with the text last read from the website."""
    changed = frappe.get_doc(PAGE, page)
    get_source_doc(changed.source, "write")
    changed.update_article()


@frappe.whitelist()
def get_source(source: str) -> dict:
    frappe.has_permission(SOURCE, "read", source, throw=True)
    values = frappe.db.get_value(SOURCE, source, SOURCE_FIELDS, as_dict=True)
    return {
        **values,
        "page_limit": CrawlLimits.from_settings().max_pages,
        "category_name": frappe.db.get_value(
            CATEGORY, values.category, "category_name"
        ),
    }


@frappe.whitelist()
def get_pages(
    source: str,
    status: str | None = None,
    search: str | None = None,
    page_length: int = 50,
) -> list[dict]:
    """The first `page_length` pages, the unread ones first. `status` is the one the list shows."""
    frappe.has_permission(SOURCE, "read", source, throw=True)
    return get_shown_pages(source, status, search, page_length)


def category_named(category_name: str) -> str:
    category_name = strip_html(category_name or "").strip()
    if not category_name:
        frappe.throw(_("Enter a category for the drafts."))
    existing = frappe.db.get_value(
        CATEGORY,
        {"category_name": category_name, "parent_article_category": ("is", "not set")},
    )
    return existing or new_category(category_name)


def sources_for_url(url: str) -> list[HDArticleImport]:
    return [frappe.get_doc(SOURCE, name) for name in HDArticleImport.names_for_url(url)]


def get_source_doc(source: str, permission: str):
    doc = frappe.get_doc(SOURCE, source)
    doc.check_permission(permission)
    return doc

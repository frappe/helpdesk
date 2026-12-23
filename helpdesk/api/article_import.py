import frappe
from frappe import _
from frappe.utils import strip_html

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.import_crawl import ImportCrawl
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.sections import list_sections, new_category
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    PROGRESS_FIELDS,
    HDArticleImport,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    get_shown_pages,
)
from helpdesk.utils import agent_manager_only

ARTICLE_IMPORT = "HD Article Import"
PAGE = "HD Article Import Page"
CATEGORY = "HD Article Category"
# without the pages the site listed: only the crawler needs them, and there can be thousands
ARTICLE_IMPORT_FIELDS = (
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
def create_import(
    url: str,
    category_name: str,
    auto_sync: str | None = None,
    include_paths: str | None = None,
    exclude_paths: str | None = None,
    group_by_section: bool = True,
) -> str:
    for earlier in imports_for_url(url):
        if not earlier.is_in_use:
            earlier.delete()
    article_import = frappe.new_doc(
        ARTICLE_IMPORT, url=url, category=category_named(category_name)
    )
    article_import.auto_sync = auto_sync or article_import.auto_sync
    article_import.include_paths = include_paths
    article_import.exclude_paths = exclude_paths
    article_import.group_by_section = group_by_section
    article_import.insert()
    article_import.start_crawl()
    return article_import.name


@frappe.whitelist()
@agent_manager_only
def find_import(url: str) -> dict | None:
    for article_import in imports_for_url(url):
        if article_import.is_in_use:
            category_name = frappe.db.get_value(
                CATEGORY, article_import.category, "category_name"
            )
            return {
                "name": article_import.name,
                "url": article_import.url,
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
def start_crawl(article_import: str, resume: bool = False):
    get_import_doc(article_import, "write").start_crawl(resume=resume)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def cancel_crawl(article_import: str):
    get_import_doc(article_import, "write").cancel_crawl()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def discard_sync(article_import: str):
    get_import_doc(article_import, "write").discard_unfinished_sync()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def retry_page(page: str) -> str | None:
    """Reads a failed page again and drafts its article. Returns the reason code if it still can't be read."""
    failed = frappe.get_doc(PAGE, page)
    return ImportCrawl(get_import_doc(failed.article_import, "write")).retry_page(
        failed.url
    )


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def skip_page(page: str):
    """Leaves a page out of later syncs and takes it off the import's pages."""
    skipped = frappe.get_doc(PAGE, page)
    get_import_doc(skipped.article_import, "write")
    skipped.skip()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def update_article(page: str):
    """Replaces a changed page's article with the text last read from the website."""
    changed = frappe.get_doc(PAGE, page)
    get_import_doc(changed.article_import, "write")
    changed.update_article()


@frappe.whitelist()
def get_import(article_import: str) -> dict:
    frappe.has_permission(ARTICLE_IMPORT, "read", article_import, throw=True)
    values = frappe.db.get_value(
        ARTICLE_IMPORT, article_import, ARTICLE_IMPORT_FIELDS, as_dict=True
    )
    return {
        **values,
        "page_limit": CrawlLimits.from_settings().max_pages,
        "category_name": frappe.db.get_value(
            CATEGORY, values.category, "category_name"
        ),
    }


@frappe.whitelist()
def get_pages(
    article_import: str,
    status: str | None = None,
    search: str | None = None,
    page_length: int = 50,
) -> list[dict]:
    """The first `page_length` pages, the unread ones first. `status` is the one the list shows."""
    frappe.has_permission(ARTICLE_IMPORT, "read", article_import, throw=True)
    return get_shown_pages(article_import, status, search, page_length)


def category_named(category_name: str) -> str:
    category_name = strip_html(category_name or "").strip()
    if not category_name:
        frappe.throw(_("Enter a category for the drafts."))
    existing = frappe.db.get_value(
        CATEGORY,
        {"category_name": category_name, "parent_article_category": ("is", "not set")},
    )
    return existing or new_category(category_name)


def imports_for_url(url: str) -> list[HDArticleImport]:
    return [
        frappe.get_doc(ARTICLE_IMPORT, name)
        for name in HDArticleImport.names_for_url(url)
    ]


def get_import_doc(article_import: str, permission: str):
    doc = frappe.get_doc(ARTICLE_IMPORT, article_import)
    doc.check_permission(permission)
    return doc

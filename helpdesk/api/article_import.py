import frappe
from frappe import _
from frappe.utils import strip_html

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.limits import CrawlLimits
from helpdesk.article_import.sections import get_or_create_category, list_sections
from helpdesk.article_import.sync import ArticleImportSync
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    PROGRESS_FIELDS,
    HDArticleImport,
)
from helpdesk.helpdesk.doctype.hd_article_import_page.hd_article_import_page import (
    get_shown_pages,
)
from helpdesk.utils import agent_manager_only

# without the pages the site listed: only the sync needs them, and there can be thousands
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
    delete_unused_imports_for(url)
    article_import = frappe.new_doc(
        "HD Article Import",
        url=url,
        category=get_or_create_category(validate_category_name(category_name)),
        include_paths=include_paths,
        exclude_paths=exclude_paths,
        group_by_section=group_by_section,
    )
    if auto_sync:
        article_import.auto_sync = auto_sync
    article_import.insert()
    article_import.start_sync()
    return article_import.name


@frappe.whitelist()
@agent_manager_only
def find_import(url: str) -> dict | None:
    for article_import in imports_for_url(url):
        if article_import.is_in_use:
            category_name = frappe.db.get_value(
                "HD Article Category", article_import.category, "category_name"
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
    return get_readable_crawler(url).has_markdown()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def check_site(url: str) -> dict:
    """What the import dialog asks of a site before it starts, in one visit."""
    crawler = get_readable_crawler(url)
    return {"has_markdown": crawler.has_markdown(), **list_sections(crawler)}


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def start_sync(article_import: str, resume: bool = False):
    frappe.get_doc(
        "HD Article Import", article_import, check_permission="write"
    ).start_sync(resume=resume)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def pause_sync(article_import: str):
    frappe.get_doc(
        "HD Article Import", article_import, check_permission="write"
    ).pause_sync()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def discard_unfinished_sync(article_import: str):
    frappe.get_doc(
        "HD Article Import", article_import, check_permission="write"
    ).discard_unfinished_sync()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def retry_page(page: str) -> str | None:
    """Reads a failed page again and drafts its article. Returns the reason code if it still can't be read."""
    page_doc = frappe.get_doc("HD Article Import Page", page, check_permission="write")
    return ArticleImportSync(page_doc.import_doc).retry_page(page_doc.url)


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def skip_page(page: str):
    """Leaves a page out of later syncs and takes it off the import's pages."""
    frappe.get_doc("HD Article Import Page", page, check_permission="write").skip()


@frappe.whitelist(methods=["POST"])
@agent_manager_only
def update_article(page: str):
    """Replaces a changed page's article with the text last read from the website."""
    page_doc = frappe.get_doc("HD Article Import Page", page, check_permission="write")
    page_doc.update_article()


@frappe.whitelist()
def get_import(article_import: str) -> dict:
    frappe.has_permission("HD Article Import", "read", article_import, throw=True)
    import_values = frappe.db.get_value(
        "HD Article Import", article_import, ARTICLE_IMPORT_FIELDS, as_dict=True
    )
    return {
        **import_values,
        "page_limit": CrawlLimits.from_settings().max_pages,
        "category_name": frappe.db.get_value(
            "HD Article Category", import_values.category, "category_name"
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
    frappe.has_permission("HD Article Import", "read", article_import, throw=True)
    return get_shown_pages(article_import, status, search, page_length)


def delete_unused_imports_for(url: str):
    for earlier in imports_for_url(url):
        if not earlier.is_in_use:
            earlier.delete()


def imports_for_url(url: str) -> list[HDArticleImport]:
    return [
        frappe.get_doc("HD Article Import", name)
        for name in HDArticleImport.names_for_url(url)
    ]


def validate_category_name(category_name: str) -> str:
    category_name = strip_html(category_name or "").strip()
    if not category_name:
        frappe.throw(_("Enter a category for the drafts."))
    return category_name


def get_readable_crawler(url: str) -> WebCrawler:
    crawler = WebCrawler.for_web_request(url)
    crawler.validate_is_readable()
    return crawler

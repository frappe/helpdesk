from collections import Counter, defaultdict
from functools import cached_property

import frappe
from frappe.model.document import Document
from requests.utils import requote_uri

from helpdesk.article_import.crawler import WebCrawler
from helpdesk.article_import.scope import Scope
from helpdesk.consts import DEFAULT_ARTICLE_CATEGORY
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import get_parent


class Sections:
    """Files a page of an import by the first folder of its address, in a subcategory of the import's category."""

    def __init__(self, article_import: Document):
        self.article_import = article_import
        self.scope = Scope(article_import.url)

    def get_or_create_category_for(self, url: str) -> str:
        folder = self.scope.folders(url)[0]
        if folder not in self.section_folders:
            return self.article_import.category
        if folder in self.category_by_section_folder:
            return self.category_by_section_folder[folder]
        return get_or_create_category(section_name(folder), self.parent_category)

    @cached_property
    def section_folders(self) -> set[str]:
        return set(pages_per_section(self.scope, [page.url for page in self.pages]))

    @cached_property
    def category_by_section_folder(self) -> dict[str, str]:
        """Where most articles of each section are now, so a renamed, moved or merged subcategory is followed."""
        categories = self.article_categories
        counts = defaultdict(Counter)
        for page in self.pages:
            if category := categories.get(page.article):
                counts[self.scope.folders(page.url)[0]][category] += 1
        return {folder: count.most_common(1)[0][0] for folder, count in counts.items()}

    @property
    def article_categories(self) -> dict[str, str]:
        articles = [page.article for page in self.pages if page.article]
        return dict(
            frappe.get_all(
                "HD Article",
                filters={"name": ("in", articles)},
                fields=["name", "category"],
                as_list=True,
            )
        )

    @cached_property
    def pages(self) -> list[dict]:
        return frappe.get_all(
            "HD Article Import Page",
            filters={
                "article_import": self.article_import.name,
                "status": ("!=", "Removed"),
            },
            fields=["url", "article"],
        )

    @property
    def parent_category(self) -> str:
        """One level only: beside the import's category when that is a subcategory itself."""
        parent = get_parent(self.article_import.category)
        if parent:
            return parent
        return self.article_import.category


def list_sections(crawler: WebCrawler) -> dict:
    """What the site's index files name: its sections, largest first, and the pages outside them."""
    urls = crawler.find_listed_pages()
    counts = pages_per_section(crawler.scope, urls)
    return {
        "sections": [
            section_choice(crawler.scope, folder, pages)
            for folder, pages in counts.most_common()
        ],
        "other_pages": len(urls) - counts.total(),
        "page_limit": crawler.limits.max_pages,
    }


def section_choice(scope: Scope, folder: str, pages: int) -> dict:
    return {
        "name": section_name(folder),
        "folder": folder,
        "pages": pages,
        # the skip path that leaves the section out, encoded as the addresses it is matched with
        "skip_path": f"{scope.netloc}{scope.path}/{requote_uri(folder)}/",
    }


def pages_per_section(scope: Scope, urls: list[str]) -> Counter:
    """A section is a first folder with a page inside it. A lone /about is no section."""
    segment_lists = [scope.folders(url) for url in urls]
    sections = {
        segments[0]
        for segments in segment_lists
        if len(segments) > 1 and section_name(segments[0]) != DEFAULT_ARTICLE_CATEGORY
    }
    return Counter(segments[0] for segments in segment_lists if segments[0] in sections)


def section_name(folder: str) -> str:
    return frappe.unscrub(folder)[: frappe.db.VARCHAR_LEN]


def get_or_create_category(category_name: str, parent: str | None = None) -> str:
    """The category of that name under `parent`, or at the top level without one."""
    filters = {
        "category_name": category_name,
        "parent_article_category": parent or ("is", "not set"),
    }
    existing = frappe.db.get_value("HD Article Category", filters)
    if existing:
        return existing
    category = frappe.new_doc(
        "HD Article Category",
        category_name=category_name,
        parent_article_category=parent,
        icon="lucide-globe",
    )
    return category.insert().name

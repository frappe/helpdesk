from collections import Counter, defaultdict
from functools import cached_property

import frappe
from frappe.model.document import Document
from requests.utils import requote_uri

from helpdesk.article_import.crawler import WebCrawler, crawl_scope
from helpdesk.article_import.scope import Scope
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import get_parent

CATEGORY = "HD Article Category"
RESERVED_NAME = "General"


class Sections:
    """Files a page of an import by the first folder of its address, in a subcategory of the import's category."""

    def __init__(self, article_import: Document):
        self.article_import = article_import
        self.scope = crawl_scope(article_import.url)

    def category_for(self, url: str) -> str:
        folder = self.scope.folders(url)[0]
        if folder not in self.folders:
            return self.article_import.category
        return self.categories.get(folder) or self.subcategory_named(
            section_name(folder)
        )

    @cached_property
    def folders(self) -> set[str]:
        return set(count_sections(self.scope, [page.url for page in self.pages]))

    @cached_property
    def categories(self) -> dict[str, str]:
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

    def subcategory_named(self, name: str) -> str:
        # one level only: beside the import's category when that is a subcategory itself
        parent = (
            get_parent(self.article_import.category) or self.article_import.category
        )
        filters = {"category_name": name, "parent_article_category": parent}
        return frappe.db.get_value(CATEGORY, filters) or new_category(name, parent)


def list_sections(crawler: WebCrawler) -> dict:
    """What the site's index files name: its sections, largest first, and the pages outside them."""
    urls = crawler.list_pages_now()
    counts = count_sections(crawler.scope, urls)
    return {
        "sections": [
            section_choice(crawler.scope, folder, pages)
            for folder, pages in counts.most_common()
        ],
        "other_pages": len(urls) - counts.total(),
        "max_pages": crawler.limits.max_pages,
    }


def section_choice(scope: Scope, folder: str, pages: int) -> dict:
    return {
        "name": section_name(folder),
        "folder": folder,
        "pages": pages,
        # the skip path that leaves the section out, encoded as the addresses it is matched with
        "skip_path": f"{scope.netloc}{scope.path}/{requote_uri(folder)}/",
    }


def count_sections(scope: Scope, urls: list[str]) -> Counter:
    """Pages per section: a first folder with a page inside it. A lone /about is no section."""
    folders = [scope.folders(url) for url in urls]
    sections = {
        path[0]
        for path in folders
        if len(path) > 1 and section_name(path[0]) != RESERVED_NAME
    }
    return Counter(path[0] for path in folders if path[0] in sections)


def section_name(folder: str) -> str:
    return frappe.unscrub(folder)[: frappe.db.VARCHAR_LEN]


def new_category(category_name: str, parent: str | None = None) -> str:
    category = frappe.get_doc(
        {
            "doctype": CATEGORY,
            "category_name": category_name,
            "parent_article_category": parent,
            "icon": "lucide-globe",
        }
    )
    return category.insert().name

import frappe

from helpdesk.knowledge_source.source_crawl import SourceCrawl
from helpdesk.knowledge_source.tests.source_test_case import (
    GUIDE,
    HOME,
    KnowledgeSourceTestCase,
)

NEW = f"{HOME}/start/guide"
OTHER = f"{HOME}/other"


class TestMovedPages(KnowledgeSourceTestCase):
    def link(self, *urls: str):
        links = "".join(f'<a href="{url}">Read</a>' for url in urls)
        self.site.page(f"{HOME}/", links, "Home")

    def move_guide(self, body: str = "<p>Install it.</p>"):
        self.site.redirect(GUIDE, NEW)
        self.site.page(NEW, body, "Guide")

    def articles(self) -> list[str]:
        return frappe.get_all("HD Article", {"category": self.category}, pluck="name")

    def assert_moved(self, article: str):
        modified = frappe.db.get_value("HD Article", article, "modified")
        drafts = self.articles()
        pages = self.crawl()
        self.assertEqual(set(pages), {HOME, NEW})
        self.assertEqual(
            (pages[NEW].article, pages[NEW].change_status), (article, "Unchanged")
        )
        self.assertCountEqual(self.articles(), drafts)
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "modified"), modified
        )
        # and it stays that way
        self.assertEqual(set(self.crawl()), {HOME, NEW})

    def test_a_page_read_at_its_new_address_first_keeps_its_article(self):
        article = self.import_guide()
        self.move_guide()
        self.link(NEW)
        self.assert_moved(article)

    def test_a_page_read_at_its_old_address_first_keeps_its_article(self):
        article = self.import_guide()
        self.move_guide()
        self.assert_moved(article)

    def test_a_page_imported_through_a_redirect_is_known_when_linked_directly(self):
        self.move_guide()
        article = self.crawl()[NEW].article
        self.assert_moved(article)
        self.link(NEW)
        self.assert_moved(article)

    def test_a_page_stays_at_its_address_when_a_redirect_to_it_leads_elsewhere(self):
        self.move_guide()
        article = self.crawl()[NEW].article
        self.site.redirect(GUIDE, OTHER)
        self.site.page(OTHER, "<p>Welcome.</p>", "Welcome")
        for links in ((GUIDE,), (GUIDE, NEW)):
            with self.subTest(links=links):
                self.link(*links)
                pages = self.crawl()
                self.assertEqual(set(pages), {HOME, NEW, OTHER})
                self.assertEqual(
                    (pages[NEW].article, pages[NEW].change_status),
                    (article, "Unchanged"),
                )
                self.assertEqual(len(self.articles()), 3)

    def test_a_page_keeps_its_address_when_an_older_one_moves_there(self):
        self.site.page(OTHER, "<p>Set it up.</p>", "Setup")
        self.move_guide()
        self.link(OTHER, GUIDE)
        before = self.crawl()
        self.site.redirect(OTHER, NEW)
        pages = self.crawl()
        self.assertEqual(
            {url: page.change_status for url, page in pages.items()},
            {HOME: "Unchanged", NEW: "Unchanged", OTHER: "Removed"},
        )
        for url in (NEW, OTHER):
            self.assertEqual(pages[url].article, before[url].article)
        self.assertEqual(len(self.articles()), 3)

    def test_a_record_kept_under_a_redirecting_address_moves_to_the_real_one(self):
        article = self.import_guide()
        self.page(GUIDE).db_set("final_url", NEW)
        self.move_guide()
        self.link(GUIDE, NEW)
        self.assert_moved(article)

    def test_a_page_that_fails_through_a_redirect_is_the_one_marked(self):
        self.move_guide()
        article = self.crawl()[NEW].article
        for status, change_status in ((503, "Failed"), (404, "Removed")):
            with self.subTest(status=status):
                self.site.add(NEW, status=status)
                pages = self.crawl()
                self.assertEqual(set(pages), {HOME, NEW})
                self.assertEqual(
                    (pages[NEW].change_status, pages[NEW].article),
                    (change_status, article),
                )

    def test_a_resumed_crawl_does_not_count_a_redirect_to_a_page_it_read(self):
        self.move_guide()
        self.site.page(OTHER, "<p>Other</p>", "Other")
        for links in ((GUIDE, OTHER), (GUIDE, NEW, OTHER)):
            with self.subTest(links=links):
                self.link(*links)
                self.source.db_set("page_limit", 2)
                self.crawl()
                self.assertEqual(self.source.stopped_reason, "page_limit")
                self.source.db_set("page_limit", 3)
                self.source.start_crawl(resume=True)
                pages = self.crawl(resume=True)
                self.assertEqual(set(pages), {HOME, NEW, OTHER})
                self.assertEqual(
                    (self.source.status, self.source.pages_crawled), ("Completed", 3)
                )

    def test_a_move_does_not_draft_a_deleted_article_again(self):
        frappe.delete_doc("HD Article", self.import_guide())
        self.move_guide()
        for links in ((GUIDE,), (NEW,)):
            with self.subTest(links=links):
                self.link(*links)
                pages = self.crawl()
                self.assertEqual(set(pages), {HOME, NEW})
                self.assertIsNone(pages[NEW].article)
                self.assertEqual(len(self.articles()), 1)

    def test_a_page_that_moves_to_one_with_a_deleted_article_is_marked_removed(self):
        pages = self.crawl()
        article = pages[GUIDE].article
        frappe.delete_doc("HD Article", pages[HOME].article)
        before = frappe.db.get_value("HD Article", article, ["content", "modified"])
        self.site.redirect(GUIDE, f"{HOME}/")
        for body in ('<a href="/guide">Guide</a>', "<p>Welcome.</p>"):
            with self.subTest(body=body):
                self.site.page(f"{HOME}/", body, "Home")
                pages = self.crawl()
                self.assertEqual(
                    (pages[GUIDE].change_status, pages[GUIDE].article),
                    ("Removed", article),
                )
                self.assertIsNone(pages[HOME].article)
                self.assertEqual(self.articles(), [article])
                self.assertEqual(
                    frappe.db.get_value("HD Article", article, ["content", "modified"]),
                    before,
                )

    def test_a_page_never_read_does_not_bring_back_a_deleted_article(self):
        self.site.add(GUIDE, status=503)
        self.site.page(NEW, "<p>Install it.</p>", "Guide")
        self.link(GUIDE, NEW)
        frappe.delete_doc("HD Article", self.crawl()[NEW].article)
        self.move_guide()
        self.assertIsNone(self.crawl()[NEW].article)

    def test_a_move_keeps_a_stop_that_was_asked_for(self):
        self.import_guide()
        self.move_guide()
        self.source.start_crawl()
        crawl = SourceCrawl(self.source)
        page = crawl.make_crawler().read_page(GUIDE)
        self.source.cancel_crawl()
        crawl.save_page(page, pages_found=1)
        self.assertTrue(self.source.is_cancel_requested)

    def test_a_moved_page_with_new_text_is_flagged_and_its_article_kept(self):
        article = self.import_guide()
        self.move_guide("<p>Install it with one command.</p>")
        self.link(NEW)
        self.crawl()
        self.assertTrue(self.needs_review(NEW))
        self.assertNotIn(
            "one command", frappe.db.get_value("HD Article", article, "content")
        )

    def test_a_page_that_moves_to_another_imported_one_is_marked_removed(self):
        for links in ((GUIDE, NEW), (NEW, GUIDE), (NEW,)):
            with self.subTest(links=links):
                self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
                self.site.page(NEW, "<p>Start here.</p>", "Start")
                self.link(GUIDE, NEW)
                before = self.crawl()
                self.move_guide("<p>Start here.</p>")
                self.link(*links)
                pages = self.crawl()
                self.assertEqual(set(pages), {HOME, GUIDE, NEW})
                self.assertEqual(pages[GUIDE].change_status, "Removed")
                self.assertEqual(pages[NEW].change_status, "Unchanged")
                for url in (GUIDE, NEW):
                    self.assertEqual(pages[url].article, before[url].article)
                self.assertEqual(len(self.articles()), 3)

    def test_two_pages_that_move_to_one_address_make_one_page(self):
        for index, is_new_linked in enumerate((True, False)):
            with self.subTest(is_new_linked=is_new_linked):
                old = [f"{HOME}/old-{index}-{number}" for number in range(2)]
                new = f"{HOME}/new-{index}"
                for url in old:
                    self.site.page(url, "<p>Install it.</p>", "Guide")
                self.link(*old)
                before = self.crawl()
                for url in old:
                    self.site.redirect(url, new)
                self.site.page(new, "<p>Install it.</p>", "Guide")
                self.link(*([new] if is_new_linked else old))
                drafts = self.articles()
                pages = self.crawl()
                removed = [url for url in old if url in pages]
                self.assertEqual(len(removed), 1)
                self.assertEqual(pages[removed[0]].change_status, "Removed")
                [kept] = set(old) - set(removed)
                self.assertEqual(pages[new].article, before[kept].article)
                self.assertCountEqual(self.articles(), drafts)

    def test_pages_that_all_lead_to_the_home_page_are_marked_removed(self):
        self.site.page(OTHER, "<p>Other</p>", "Other")
        self.link(GUIDE, OTHER)
        home = self.crawl()[HOME].article
        for url in (GUIDE, OTHER):
            self.site.redirect(url, f"{HOME}/")
        pages = self.crawl()
        self.assertEqual(
            {url: page.change_status for url, page in pages.items()},
            {HOME: "Unchanged", GUIDE: "Removed", OTHER: "Removed"},
        )
        self.assertEqual(pages[HOME].article, home)
        self.assertEqual(len(self.articles()), 3)

    def test_a_page_whose_redirect_cannot_be_read_fails_at_its_own_address(self):
        article = self.import_guide()
        self.site.redirect(GUIDE, NEW)
        self.site.add(NEW, status=503)
        self.link(NEW)
        pages = self.crawl()
        self.assertEqual(
            (pages[GUIDE].change_status, pages[GUIDE].article), ("Failed", article)
        )

# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from unittest.mock import PropertyMock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk.api import knowledge_source as api
from helpdesk.api.knowledge_base import (
    delete_category,
    get_general_category,
    merge_category,
)
from helpdesk.helpdesk.doctype.hd_knowledge_source import hd_knowledge_source
from helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source import (
    HDKnowledgeSource,
    run_crawl,
)
from helpdesk.knowledge_source.source_crawl import SourceCrawl
from helpdesk.knowledge_source.tests.fake_site import FakeSite
from helpdesk.notifications import notify_sync_failed as notify
from helpdesk.patches import set_default_crawl_limits
from helpdesk.setup.comments import add_notification_types
from helpdesk.test_utils import (
    create_agent,
    make_article_category,
    make_knowledge_source,
)

HOME = "https://docs.example.com"
GUIDE = "https://docs.example.com/guide"


class TestKnowledgeSourceSync(IntegrationTestCase):
    def setUp(self):
        # a website is imported once, so each test starts without the last one's
        self.addCleanup(frappe.db.rollback)
        self.site = FakeSite(self)
        self.enqueue = self.enterContext(patch("frappe.enqueue"))
        # the job commits per page; the test's rollback must still undo it
        self.enterContext(patch.object(frappe.db, "commit"))
        self.notify = self.enterContext(
            patch(f"{hd_knowledge_source.__name__}.notify_sync_failed", wraps=notify)
        )
        self.site.page(f"{HOME}/", '<a href="/guide">Guide</a>', "Home")
        self.site.page(GUIDE, "<p>Install it.</p>", "Guide")
        self.category = make_article_category("Imported").name
        self.source = make_knowledge_source(self.category)

    def crawl(self) -> dict:
        run_crawl(self.source.name)
        self.source.reload()
        pages = frappe.get_all(
            "HD Crawled Page", filters={"source": self.source.name}, pluck="name"
        )
        return {
            page.url: page
            for page in (frappe.get_doc("HD Crawled Page", name) for name in pages)
        }

    def import_guide(self) -> str:
        self.crawl()
        return self.page(GUIDE).article

    def needs_review(self, url: str) -> bool:
        return next(
            page.needs_review
            for page in api.get_pages(self.source.name)
            if page.url == url
        )

    def page(self, url: str):
        return frappe.get_doc(
            "HD Crawled Page", {"source": self.source.name, "url": url}
        )

    def test_first_crawl_finds_new_pages(self):
        pages = self.crawl()
        self.assertEqual(
            {url: page.change_status for url, page in pages.items()},
            {HOME: "New", GUIDE: "New"},
        )
        self.assertEqual(self.source.status, "Completed")
        self.assertEqual(self.source.pages_crawled, 2)
        self.assertTrue(self.source.last_synced_on)
        self.assertIn("Install it.", pages[GUIDE].html)

    def test_a_raised_limit_reads_on_from_the_pages_already_read(self):
        self.source.db_set("page_limit", 1)
        self.crawl()
        self.assertEqual(
            (self.source.stopped_reason, self.source.pages_crawled), ("page_limit", 1)
        )
        self.source.db_set("page_limit", 2)
        self.source.start_crawl(resume=True)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])
        self.site.requested.clear()
        with patch("frappe.publish_realtime") as publish:
            run_crawl(self.source.name, resume=True)
        found = [
            call.args[1]["pages_found"]
            for call in publish.call_args_list
            if "page" in call.args[1]
        ]
        self.assertEqual(found, [2])
        self.source.reload()
        self.assertNotIn(f"{HOME}/", self.site.requested)
        self.assertIn(GUIDE, self.site.requested)
        self.assertEqual(
            (self.source.status, self.source.pages_crawled), ("Completed", 2)
        )

    def test_a_crawl_out_of_time_reads_on_but_rechecks_pages_of_earlier_crawls(self):
        self.crawl()
        # the next crawl ran out of time after the home page
        self.page(HOME).db_set("last_crawled_on", add_days(now_datetime(), 1))
        self.source.db_set(
            {"status": "Stopped", "stopped_reason": "time_limit", "pages_crawled": 1}
        )
        self.source.start_crawl(resume=True)
        self.site.requested.clear()
        run_crawl(self.source.name, resume=True)
        self.source.reload()
        self.assertNotIn(f"{HOME}/", self.site.requested)
        self.assertIn(GUIDE, self.site.requested)
        self.assertEqual(
            (self.source.status, self.source.pages_crawled), ("Completed", 2)
        )

    def test_a_retried_crawl_starts_its_counts_over(self):
        self.source.db_set({"pages_crawled": 40, "pages_failed": 3})
        self.crawl()
        self.assertEqual((self.source.pages_crawled, self.source.pages_failed), (2, 0))

    def test_only_a_raised_page_limit_can_resume(self):
        self.crawl()
        self.assertRaises(frappe.ValidationError, self.source.start_crawl, resume=True)

    def test_a_crawl_drafts_its_new_pages_in_the_category(self):
        article = frappe.get_doc("HD Article", self.import_guide())
        self.assertEqual(
            (article.title, article.status, article.category),
            ("Guide", "Draft", self.category),
        )
        self.assertIn("Install it.", article.content)
        self.assertFalse(self.needs_review(GUIDE))
        self.assertTrue(self.page(HOME).article)

    def test_unchanged_page_leaves_the_article(self):
        article = self.import_guide()
        modified = frappe.db.get_value("HD Article", article, "modified")
        self.assertEqual(self.crawl()[GUIDE].change_status, "Unchanged")
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "modified"), modified
        )

    def test_changed_page_updates_an_untouched_draft(self):
        article = self.import_guide()
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        page = self.crawl()[GUIDE]
        self.assertEqual(page.change_status, "Changed")
        self.assertFalse(self.needs_review(GUIDE))
        self.assertIn(
            "one command", frappe.db.get_value("HD Article", article, "content")
        )

    def test_changed_page_flags_an_edited_article(self):
        article = frappe.get_doc("HD Article", self.import_guide())
        article.content = "<p>Our own words.</p>"
        article.save()
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")

        self.crawl()
        self.assertTrue(self.needs_review(GUIDE))
        self.assertEqual(article.reload().content, "<p>Our own words.</p>")

    def test_a_sync_does_not_bring_back_a_deleted_article(self):
        article = self.import_guide()
        frappe.delete_doc("HD Article", article)
        self.assertFalse(self.page(GUIDE).article)

        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        page = self.crawl()[GUIDE]
        self.assertEqual((page.change_status, page.article), ("Changed", None))

    def test_removed_page_is_flagged_and_its_article_kept(self):
        article = self.import_guide()
        del self.site.responses[GUIDE]
        page = self.crawl()[GUIDE]
        self.assertEqual((page.change_status, page.error), ("Removed", "not_found"))
        self.assertIn("Install it.", page.html)
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_page_removed_along_with_its_link_is_flagged(self):
        self.crawl()
        del self.site.responses[GUIDE]
        self.site.page(f"{HOME}/", "<p>Home</p>", "Home")
        self.assertEqual(self.crawl()[GUIDE].change_status, "Removed")
        self.site.requested.clear()
        self.crawl()
        self.assertNotIn(GUIDE, self.site.requested)

    def test_unlinked_page_still_on_the_site_is_not_removed(self):
        self.crawl()
        self.site.page(f"{HOME}/", "<p>Home</p>", "Home")
        self.assertEqual(self.crawl()[GUIDE].change_status, "Unchanged")

    def test_page_linked_with_another_spelling_stays_one_page(self):
        self.crawl()
        self.site.page(f"{HOME}/", '<a href="/guide/">Guide</a>', "Home")
        self.site.page(f"{GUIDE}/", "<p>Install it.</p>", "Guide")
        pages = self.crawl()
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[GUIDE].change_status, "Unchanged")

    def test_websites_follow_the_articles_of_a_deleted_or_merged_category(self):
        target = make_article_category("Target").name
        merge_category(self.category, target)
        self.assertEqual(self.source.reload().category, target)
        delete_category(target)
        self.assertEqual(self.source.reload().category, get_general_category())

    def test_patch_fills_only_the_empty_crawl_limits(self):
        frappe.db.delete(
            "Singles", {"doctype": "HD Settings", "field": "crawl_max_pages"}
        )
        frappe.db.set_single_value("HD Settings", "crawl_max_minutes", 7)
        set_default_crawl_limits.execute()
        settings = frappe.get_doc("HD Settings")
        self.assertEqual(
            (settings.crawl_max_pages, settings.crawl_max_minutes), (200, 7)
        )

    def test_failed_page_keeps_its_last_good_content(self):
        self.crawl()
        self.site.add(GUIDE, status=503)
        page = self.crawl()[GUIDE]
        self.assertEqual((page.change_status, page.error), ("Failed", "server_error"))
        self.assertIn("Install it.", page.html)
        self.assertEqual(self.source.pages_failed, 1)

    def test_page_limit_stops_the_crawl(self):
        self.source.db_set("page_limit", 1)
        self.crawl()
        self.assertEqual(
            (self.source.status, self.source.stopped_reason), ("Stopped", "page_limit")
        )

    def test_cancel_before_the_job_starts_reads_nothing(self):
        self.source.start_crawl()
        self.source.cancel_crawl()
        self.assertEqual(self.crawl(), {})
        self.assertEqual(
            (self.source.status, self.source.stopped_reason), ("Stopped", "cancelled")
        )

    def test_cancel_leaves_the_source_row_alone(self):
        # The crawl updates the row between batches; a stop written there makes that update fail.
        self.source.start_crawl()
        modified = frappe.db.get_value(
            "HD Knowledge Source", self.source.name, "modified"
        )
        self.source.cancel_crawl()
        self.assertTrue(self.source.is_cancel_requested)
        self.assertEqual(
            frappe.db.get_value("HD Knowledge Source", self.source.name, "modified"),
            modified,
        )

    def test_stopping_an_ended_crawl_does_nothing(self):
        self.source.cancel_crawl()
        self.assertFalse(self.source.is_cancel_requested)

    def test_a_new_crawl_clears_an_old_stop(self):
        self.source.start_crawl()
        self.source.cancel_crawl()
        self.source.update_status("Stopped")
        self.source.start_crawl()
        self.assertFalse(self.source.is_cancel_requested)

    def test_progress_names_each_page(self):
        with patch("frappe.publish_realtime") as publish:
            self.crawl()
        updates = [
            call.args[1]
            for call in publish.call_args_list
            if call.args[0] == "helpdesk:knowledge-source"
        ]
        guide = next(
            update for update in updates if update.get("page", {}).get("url") == GUIDE
        )
        self.assertEqual((guide["page"]["title"], guide["pages_found"]), ("Guide", 2))

    def test_each_draft_is_shown_before_the_import_ends(self):
        shown = []

        def publish(event, message=None, **kwargs):
            if event == "helpdesk:knowledge-source" and "drafts_created" in message:
                shown.append(
                    (
                        message.get("phase") or message["status"],
                        message["drafts_created"],
                    )
                )

        # progress is only sent on commit, so each step needs its own
        with (
            patch("frappe.publish_realtime", side_effect=publish),
            patch.object(
                frappe.db, "commit", side_effect=lambda: shown and shown.append("sent")
            ),
        ):
            self.crawl()
        self.assertEqual(
            shown,
            [
                ("drafting", 0),
                "sent",
                ("drafting", 1),
                "sent",
                ("drafting", 2),
                "sent",
                ("Completed", 2),
            ],
        )

    def test_progress_counts_the_pages_past_the_limit(self):
        self.source.db_set("page_limit", 1)
        with patch("frappe.publish_realtime") as publish:
            self.crawl()
        updates = [
            call.args[1] for call in publish.call_args_list if "page" in call.args[1]
        ]
        self.assertEqual(
            [(update["pages_found"], update["page_limit"]) for update in updates],
            [(2, 1)],
        )

    def test_an_address_that_cannot_be_read_is_refused(self):
        self.assertRaises(frappe.ValidationError, api.has_markdown, f"{HOME}/missing")

    def test_an_import_can_name_a_new_category(self):
        name = api.create_source(GUIDE, category_name="Example")
        category = frappe.db.get_value("HD Knowledge Source", name, "category")
        self.assertEqual(
            frappe.db.get_value("HD Article Category", category, "category_name"),
            "Example",
        )

    def test_a_cap_below_the_default_limit_does_not_refuse_a_new_import(self):
        for cap, page_limit in ((20, 20), (200, 50)):
            with self.subTest(cap=cap), self.site.settings(max_pages=cap):
                name = api.create_source(f"{GUIDE}/{cap}", "Example")
                self.assertEqual(
                    frappe.db.get_value("HD Knowledge Source", name, "page_limit"),
                    page_limit,
                )

    def test_two_imports_share_a_category_of_the_same_name(self):
        name = api.create_source(GUIDE, "Example")
        other = api.create_source("https://two-imports.example.org", "Example")
        categories = [
            frappe.db.get_value("HD Knowledge Source", source, "category")
            for source in (name, other)
        ]
        self.assertEqual(categories[0], categories[1])

    def test_a_blocked_sync_keeps_the_last_one_and_tells_the_importer_once(self):
        add_notification_types()
        importer = create_agent("kb_importer@test.com").name
        self.source.db_set("owner", importer)
        self.crawl()
        self.source.db_set("last_synced_on", "2026-01-01 00:00:00")
        self.site.add(f"{HOME}/robots.txt", "User-agent: *\nDisallow: /", "text/plain")
        with patch("frappe.enqueue", side_effect=run_now):
            self.crawl()
            self.crawl()

        self.assertEqual(
            (self.source.stopped_reason, self.source.pages_crawled),
            ("robots_blocked", 2),
        )
        self.assertEqual(str(self.source.last_synced_on), "2026-01-01 00:00:00")
        self.assertIn("doesn't allow crawlers", self.source.error)
        [notification] = frappe.get_all(
            "Notification Log",
            {"document_name": self.source.name},
            ["for_user", "title"],
        )
        self.assertEqual(notification.for_user, importer)
        self.assertEqual(notification.title, "Couldn't sync docs.example.com")

    def test_a_cancelled_sync_keeps_the_page_count(self):
        self.crawl()
        self.source.start_crawl()
        self.source.cancel_crawl()
        self.crawl()
        self.assertEqual(
            (self.source.stopped_reason, self.source.pages_crawled), ("cancelled", 2)
        )
        self.assertFalse(self.source.error)

    def test_pages_of_a_crawl_that_died_are_drafted_by_the_next_sync(self):
        with (
            patch.object(SourceCrawl, "draft_new_pages", side_effect=RuntimeError),
            patch.object(frappe.db, "rollback"),
        ):
            self.assertRaises(RuntimeError, self.crawl)
        self.source.reload()
        self.assertEqual(self.source.status, "Failed")
        self.assertTrue(self.import_guide())

    def test_a_page_with_an_odd_title_is_still_imported(self):
        for title in ("Guide " * 40, "&lt;b&gt;Guide " * 40):
            with self.subTest(title=title):
                self.site.page(GUIDE, "<p>Install it.</p>", title)
                self.assertTrue(self.crawl()[GUIDE].title)

    def test_a_page_with_odd_front_matter_is_still_imported(self):
        for front_matter in ("date: 2024-25-12", r'title: "\ud83d Guide"'):
            with self.subTest(front_matter=front_matter):
                markdown = f"---\n{front_matter}\n---\n# Guide\n\nInstall it."
                self.site.add(GUIDE, markdown, "text/markdown")
                self.assertEqual(self.crawl()[GUIDE].title.strip(), "Guide")

    def test_a_page_without_a_title_is_drafted_under_its_address(self):
        url = f"{HOME}/{'a' * 200}"
        self.site.page(f"{HOME}/", f'<a href="{url}">Guide</a>', "Home")
        self.site.page(url, "<p>Install it.</p>")
        article = self.crawl()[url].article
        self.assertTrue(
            url.startswith(frappe.db.get_value("HD Article", article, "title"))
        )

    def test_a_redirect_to_an_address_too_long_to_keep_fails_only_that_page(self):
        self.site.redirect(GUIDE, f"{HOME}/{'a' * 600}")
        self.site.page(f"{HOME}/{'a' * 600}", "<p>Install it.</p>")
        pages = self.crawl()
        self.assertEqual(
            (pages[GUIDE].error, pages[GUIDE].final_url), ("off_scope", None)
        )
        self.assertTrue(pages[HOME].article)

    def test_a_lowered_cap_limits_a_sync_instead_of_failing_it(self):
        with self.site.settings(max_pages=1):
            self.source.start_scheduled_sync()
            self.crawl()
        self.assertEqual(
            (self.source.stopped_reason, self.source.pages_crawled), ("page_limit", 1)
        )

    def test_a_website_is_imported_once(self):
        self.import_guide()
        same_site = "http://www.docs.example.com/index.html"
        self.assertEqual(api.find_source(same_site)["name"], self.source.name)
        self.assertIsNone(api.find_source(GUIDE))
        self.assertRaises(
            frappe.ValidationError, api.create_source, same_site, "Imported"
        )
        other = make_knowledge_source(self.category, GUIDE)
        other.url = same_site
        self.assertRaises(frappe.ValidationError, other.save)

    def test_a_website_whose_articles_were_deleted_is_imported_afresh(self):
        self.crawl()
        delete_category(self.category, with_articles=True)
        self.assertIsNone(api.find_source(HOME))
        name = api.create_source(HOME, category_name="Imported again")
        self.assertFalse(frappe.db.exists("HD Knowledge Source", self.source.name))
        self.source = frappe.get_doc("HD Knowledge Source", name)
        self.assertTrue(self.import_guide())

    def test_a_website_being_read_is_not_imported_again(self):
        self.source.start_crawl()
        self.assertEqual(api.find_source(HOME)["name"], self.source.name)
        self.assertRaises(frappe.ValidationError, api.create_source, HOME, "Imported")

    def test_start_crawl_queues_one_job(self):
        self.source.start_crawl()
        self.assertEqual(self.source.status, "Queued")
        self.assertEqual(self.enqueue.call_args.kwargs["source"], self.source.name)
        with patch(
            "helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source.is_job_enqueued",
            return_value=True,
        ):
            self.assertRaises(frappe.ValidationError, self.source.start_crawl)

    def test_overlapping_starts_queue_one_crawl(self):
        second = frappe.get_doc("HD Knowledge Source", self.source.name)
        self.source.start_crawl()
        # the first one's job is not there yet, as its request only just committed
        with patch(
            "helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source.is_job_enqueued",
            return_value=False,
        ):
            self.assertRaises(frappe.ValidationError, second.start_crawl)
            second.start_scheduled_sync()
        self.enqueue.assert_called_once()
        self.notify.assert_not_called()

    def test_a_crawl_whose_job_is_gone_is_marked_failed(self):
        self.source.start_crawl()
        frappe.db.set_value(
            "HD Knowledge Source",
            self.source.name,
            "modified",
            add_to_date(None, minutes=-2),
            update_modified=False,
        )
        with patch(
            "helpdesk.helpdesk.doctype.hd_knowledge_source.hd_knowledge_source.is_job_enqueued",
            return_value=False,
        ):
            self.assertEqual(api.get_source(self.source.name)["status"], "Failed")
        self.notify.assert_called_once()

    def test_a_sync_that_reads_no_page_fails_and_keeps_the_last_one(self):
        article = self.import_guide()
        self.source.db_set("last_synced_on", "2026-01-01 00:00:00")
        off_site = {"status": 301, "Location": "https://elsewhere.example.org/"}
        for response in ({"status": 403}, {"status": 404}, {"status": 503}, off_site):
            with self.subTest(response=response):
                self.notify.reset_mock()
                self.site.add(f"{HOME}/", **response)
                self.site.add(GUIDE, **response)
                self.crawl()
                self.assertEqual(self.source.status, "Failed")
                self.assertIn("Couldn't read any page", self.source.error)
                self.assertEqual(str(self.source.last_synced_on), "2026-01-01 00:00:00")
                self.notify.assert_called_once()
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_a_sync_stopped_before_it_read_a_page_is_neither_failed_nor_synced(self):
        self.site.add(f"{HOME}/", status=403)
        with patch.object(
            HDKnowledgeSource,
            "is_cancel_requested",
            PropertyMock(side_effect=[False, False, True]),
        ):
            self.crawl()
        self.assertEqual(self.source.stopped_reason, "cancelled")
        self.assertIsNone(self.source.error)
        self.assertIsNone(self.source.last_synced_on)

    def test_favicon_comes_from_the_page_or_the_site_root(self):
        self.crawl()
        self.assertEqual(self.source.favicon, f"{HOME}/favicon.ico")
        self.source.db_set("favicon", None)
        self.site.page(
            f"{HOME}/", "<p>Home</p>", head='<link rel="icon" href="/i.png">'
        )
        self.crawl()
        self.assertEqual(self.source.favicon, f"{HOME}/i.png")

    def test_a_favicon_that_is_no_short_web_address_is_not_kept(self):
        for icon in (f"/{'i' * 600}", "data:image/svg+xml,icon"):
            with self.subTest(icon=icon):
                head = f'<link rel="icon" href="{icon}">'
                self.site.page(f"{HOME}/", "<p>Home</p>", head=head)
                self.source.db_set("favicon", None)
                self.crawl()
                self.assertEqual(self.source.favicon, f"{HOME}/favicon.ico")

    def test_page_limit_over_the_settings_cap_is_refused(self):
        self.source.page_limit = 500
        self.assertRaises(frappe.ValidationError, self.source.save)

    def test_internal_address_is_refused(self):
        self.assertRaises(
            frappe.ValidationError,
            make_knowledge_source,
            self.category,
            url="http://127.0.0.1",
        )

    def test_deleting_a_source_deletes_its_pages_not_its_articles(self):
        article = self.import_guide()
        self.source.delete()
        self.assertFalse(
            frappe.db.exists("HD Crawled Page", {"source": self.source.name})
        )
        self.assertTrue(frappe.db.exists("HD Article", article))


def run_now(method, **kwargs):
    if "notification_log" in method:
        frappe.get_attr(method)(doc=kwargs["doc"], users=kwargs["users"])

# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from unittest.mock import PropertyMock, patch

import frappe
from frappe.utils import add_days, add_to_date, now_datetime

from helpdesk.api import article_import as api
from helpdesk.api.knowledge_base import (
    delete_category,
    get_general_category,
    merge_category,
)
from helpdesk.article_import.import_crawl import ImportCrawl
from helpdesk.article_import.tests.article_import_test_case import (
    GUIDE,
    HOME,
    ArticleImportTestCase,
)
from helpdesk.helpdesk.doctype.hd_article.hd_article import HDArticle
from helpdesk.helpdesk.doctype.hd_article_import.hd_article_import import (
    HDArticleImport,
    reset_stuck_imports,
    run_crawl,
)
from helpdesk.patches import set_default_crawl_limits
from helpdesk.test_utils import make_article_category, make_article_import


class TestArticleImportSync(ArticleImportTestCase):
    def test_first_crawl_finds_new_pages(self):
        pages = self.crawl()
        self.assertEqual(
            {url: page.status for url, page in pages.items()},
            {HOME: "Synced", GUIDE: "Synced"},
        )
        self.assertEqual(self.article_import.status, "Completed")
        self.assertEqual(self.article_import.pages_crawled, 2)
        self.assertTrue(self.article_import.last_synced_on)
        self.assertIn("Install it.", pages[GUIDE].html)

    def test_a_raised_limit_reads_on_from_the_pages_already_read(self):
        self.site.set_max_pages(1)
        self.crawl()
        self.assertEqual(
            (self.article_import.stopped_reason, self.article_import.pages_crawled),
            ("page_limit", 1),
        )
        self.site.set_max_pages(2)
        self.article_import.start_crawl(resume=True)
        self.assertTrue(self.enqueue.call_args.kwargs["resume"])
        self.site.requested.clear()
        with patch("frappe.publish_realtime") as publish:
            run_crawl(self.article_import.name, resume=True)
        found = [
            call.args[1]["pages_found"]
            for call in publish.call_args_list
            if "page" in call.args[1]
        ]
        self.assertEqual(found, [2])
        self.article_import.reload()
        self.assertNotIn(f"{HOME}/", self.site.requested)
        self.assertIn(GUIDE, self.site.requested)
        self.assertEqual(
            (self.article_import.status, self.article_import.pages_crawled),
            ("Completed", 2),
        )

    def test_a_crawl_out_of_time_reads_on_but_rechecks_pages_of_earlier_crawls(self):
        self.crawl()
        # the next crawl ran out of time after the home page
        self.page(HOME).db_set("last_crawled_on", add_days(now_datetime(), 1))
        self.article_import.db_set(
            {
                "status": "Stopped",
                "stopped_reason": "time_limit",
                "pages_crawled": 1,
                "started_on": now_datetime(),
            }
        )
        self.article_import.start_crawl(resume=True)
        self.site.requested.clear()
        run_crawl(self.article_import.name, resume=True)
        self.article_import.reload()
        self.assertNotIn(f"{HOME}/", self.site.requested)
        self.assertIn(GUIDE, self.site.requested)
        self.assertEqual(
            (self.article_import.status, self.article_import.pages_crawled),
            ("Completed", 2),
        )

    def test_a_crawl_stopped_by_hand_reads_on_from_the_pages_already_read(self):
        self.site.set_max_pages(1)
        self.crawl()
        # stopped after the home page, with a limit that leaves more to read
        self.article_import.db_set("stopped_reason", "cancelled")
        self.site.set_max_pages(2)
        self.article_import.start_crawl(resume=True)
        self.site.requested.clear()
        run_crawl(self.article_import.name, resume=True)
        self.article_import.reload()
        self.assertNotIn(f"{HOME}/", self.site.requested)
        self.assertIn(GUIDE, self.site.requested)
        self.assertEqual(
            (self.article_import.status, self.article_import.pages_crawled),
            ("Completed", 2),
        )

    def test_a_retried_crawl_starts_its_counts_over(self):
        self.article_import.db_set({"pages_crawled": 40, "pages_failed": 3})
        self.crawl()
        self.assertEqual(
            (self.article_import.pages_crawled, self.article_import.pages_failed),
            (2, 0),
        )

    def test_only_a_raised_page_limit_can_resume(self):
        self.crawl()
        self.assertRaises(
            frappe.ValidationError, self.article_import.start_crawl, resume=True
        )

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
        self.assertEqual(self.crawl()[GUIDE].status, "Synced")
        self.assertEqual(
            frappe.db.get_value("HD Article", article, "modified"), modified
        )

    def test_changed_page_updates_an_untouched_draft(self):
        article = self.import_guide()
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        page = self.crawl()[GUIDE]
        self.assertEqual(page.status, "Synced")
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

    def test_updating_a_flagged_article_takes_the_website_text(self):
        article = frappe.get_doc("HD Article", self.import_guide())
        article.content = "<p>Our own words.</p>"
        article.save()
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        self.crawl()

        api.update_article(self.page(GUIDE).name)

        self.assertFalse(self.needs_review(GUIDE))
        self.assertIn("one command", article.reload().content)

    def test_a_changed_page_whose_article_row_is_gone_still_syncs(self):
        frappe.db.delete("HD Article", self.import_guide())
        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")

        self.crawl()
        self.assertEqual(
            (self.article_import.status, self.page(GUIDE).status),
            ("Completed", "Synced"),
        )

    def test_a_sync_does_not_bring_back_a_deleted_article(self):
        article = self.import_guide()
        frappe.delete_doc("HD Article", article)
        self.assertFalse(self.page(GUIDE).article)

        self.site.page(GUIDE, "<p>Install it with one command.</p>", "Guide")
        page = self.crawl()[GUIDE]
        self.assertEqual((page.status, page.article), ("Synced", None))

    def test_removed_page_is_flagged_and_its_article_kept(self):
        article = self.import_guide()
        del self.site.responses[GUIDE]
        page = self.crawl()[GUIDE]
        self.assertEqual((page.status, page.error), ("Removed", "not_found"))
        self.assertIn("Install it.", page.html)
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_page_removed_along_with_its_link_is_flagged(self):
        self.crawl()
        del self.site.responses[GUIDE]
        self.site.page(f"{HOME}/", "<p>Home</p>", "Home")
        self.assertEqual(self.crawl()[GUIDE].status, "Removed")
        self.site.requested.clear()
        self.crawl()
        self.assertNotIn(GUIDE, self.site.requested)

    def test_unlinked_page_still_on_the_site_is_not_removed(self):
        self.crawl()
        self.site.page(f"{HOME}/", "<p>Home</p>", "Home")
        self.assertEqual(self.crawl()[GUIDE].status, "Synced")

    def test_page_linked_with_another_spelling_stays_one_page(self):
        self.crawl()
        self.site.page(f"{HOME}/", '<a href="/guide/">Guide</a>', "Home")
        self.site.page(f"{GUIDE}/", "<p>Install it.</p>", "Guide")
        pages = self.crawl()
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[GUIDE].status, "Synced")

    def test_websites_follow_the_articles_of_a_deleted_or_merged_category(self):
        target = make_article_category("Target").name
        merge_category(self.category, target)
        self.assertEqual(self.article_import.reload().category, target)
        delete_category(target)
        self.assertEqual(self.article_import.reload().category, get_general_category())

    def test_a_website_goes_with_its_category_deleted_with_its_articles(self):
        self.import_guide()
        delete_category(self.category, with_articles=True)
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )

    def test_patch_fills_only_the_empty_crawl_limits(self):
        frappe.db.delete(
            "Singles", {"doctype": "HD Settings", "field": "crawl_max_pages"}
        )
        frappe.db.set_single_value("HD Settings", "crawl_max_minutes", 7)
        set_default_crawl_limits.execute()
        settings = frappe.get_doc("HD Settings")
        self.assertEqual(
            (settings.crawl_max_pages, settings.crawl_max_minutes), (1000, 7)
        )

    def test_a_crawl_limit_cannot_be_set_below_one(self):
        settings = frappe.get_doc("HD Settings")
        settings.crawl_max_minutes = 0
        self.assertRaises(frappe.ValidationError, settings.save)

    def test_failed_page_keeps_its_last_good_content(self):
        self.crawl()
        self.site.add(GUIDE, status=503)
        page = self.crawl()[GUIDE]
        self.assertEqual((page.status, page.error), ("Failed", "server_error"))
        self.assertIn("Install it.", page.html)
        self.assertEqual(self.article_import.pages_failed, 1)

    def test_page_limit_stops_the_crawl(self):
        self.site.set_max_pages(1)
        self.crawl()
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Stopped", "page_limit"),
        )

    def test_cancel_before_the_job_starts_reads_nothing(self):
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.assertEqual(self.crawl(), {})
        self.assertEqual(
            (self.article_import.status, self.article_import.stopped_reason),
            ("Stopped", "cancelled"),
        )

    def test_cancel_leaves_the_import_row_alone(self):
        # The crawl updates the row between batches; a stop written there makes that update fail.
        self.article_import.update_status("Syncing")
        modified = frappe.db.get_value(
            "HD Article Import", self.article_import.name, "modified"
        )
        self.article_import.cancel_crawl()
        self.assertTrue(self.article_import.is_cancel_requested)
        self.assertEqual(
            frappe.db.get_value(
                "HD Article Import", self.article_import.name, "modified"
            ),
            modified,
        )

    def test_stopping_an_ended_crawl_does_nothing(self):
        self.article_import.cancel_crawl()
        self.assertFalse(self.article_import.is_cancel_requested)

    def test_a_new_crawl_clears_an_old_stop(self):
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.article_import.update_status("Stopped")
        self.article_import.start_crawl()
        self.assertFalse(self.article_import.is_cancel_requested)

    def test_progress_names_each_page(self):
        with patch("frappe.publish_realtime") as publish:
            self.crawl()
        updates = [
            call.args[1]
            for call in publish.call_args_list
            if call.args[0] == "helpdesk:article-import"
        ]
        guide = next(
            update for update in updates if update.get("page", {}).get("url") == GUIDE
        )
        self.assertEqual((guide["page"]["title"], guide["pages_found"]), ("Guide", 2))

    def test_each_draft_is_shown_before_the_import_ends(self):
        shown = []

        def publish(event, message=None, **kwargs):
            if message.get("phase") or message.get("status") == "Completed":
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

    def test_a_import_tells_how_many_drafts_its_last_import_made(self):
        self.site.set_max_pages(1)
        self.crawl()
        self.assertEqual(api.get_import(self.article_import.name)["drafts_created"], 1)

        # reading on makes more drafts, and adds them
        self.site.set_max_pages(10)
        self.site.page(f"{HOME}/more", "<p>More.</p>", "More")
        self.site.page(GUIDE, '<a href="/more">More</a>', "Guide")
        self.article_import.start_crawl(resume=True)
        self.assertEqual(self.article_import.drafts_created, 1)
        run_crawl(self.article_import.name, resume=True)
        self.assertEqual(self.article_import.reload().drafts_created, 3)

        self.crawl()
        self.assertEqual(self.article_import.drafts_created, 0)

    def test_progress_counts_the_pages_past_the_limit(self):
        self.site.set_max_pages(1)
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
        name = api.create_import(GUIDE, category_name="Example")
        category = frappe.db.get_value("HD Article Import", name, "category")
        self.assertEqual(
            frappe.db.get_value("HD Article Category", category, "category_name"),
            "Example",
        )

    def test_a_new_import_takes_its_settings(self):
        name = api.create_import(
            GUIDE,
            "Example",
            auto_sync="Off",
            include_paths="/guide/",
            exclude_paths="/blog/",
        )
        self.assertEqual(
            frappe.db.get_value(
                "HD Article Import",
                name,
                ["auto_sync", "include_paths", "exclude_paths"],
            ),
            ("Off", "/guide/", "/blog/"),
        )

    def test_two_imports_share_a_category_of_the_same_name(self):
        name = api.create_import(GUIDE, "Example")
        other = api.create_import("https://two-imports.example.org", "Example")
        categories = [
            frappe.db.get_value("HD Article Import", article_import, "category")
            for article_import in (name, other)
        ]
        self.assertEqual(categories[0], categories[1])

    def test_a_blocked_sync_keeps_the_last_one(self):
        self.crawl()
        self.article_import.db_set("last_synced_on", "2026-01-01 00:00:00")
        self.site.add(f"{HOME}/robots.txt", "User-agent: *\nDisallow: /", "text/plain")
        self.crawl()
        self.assertEqual(
            (self.article_import.stopped_reason, self.article_import.pages_crawled),
            ("robots_blocked", 2),
        )
        self.assertEqual(str(self.article_import.last_synced_on), "2026-01-01 00:00:00")
        self.assertIn("doesn't allow automated readers", self.article_import.error)

    def test_a_sync_stopped_before_it_starts_has_read_no_page(self):
        self.crawl()
        self.article_import.start_crawl()
        self.article_import.cancel_crawl()
        self.crawl()
        self.assertEqual(
            (self.article_import.stopped_reason, self.article_import.pages_crawled),
            ("cancelled", 0),
        )
        self.assertFalse(self.article_import.error)

    def test_pages_of_a_crawl_that_died_are_drafted_by_the_next_sync(self):
        with (
            patch.object(ImportCrawl, "draft_new_pages", side_effect=RuntimeError),
            patch.object(frappe.db, "rollback"),
        ):
            self.assertRaises(RuntimeError, self.crawl)
        self.article_import.reload()
        self.assertEqual(self.article_import.status, "Failed")
        self.assertTrue(self.import_guide())

    def test_a_lowered_cap_limits_a_sync_instead_of_failing_it(self):
        with self.site.settings(max_pages=1):
            self.article_import.start_crawl()
            self.crawl()
        self.assertEqual(
            (self.article_import.stopped_reason, self.article_import.pages_crawled),
            ("page_limit", 1),
        )

    def test_a_website_is_imported_once(self):
        self.import_guide()
        same_site = "http://www.docs.example.com/index.html"
        self.assertEqual(api.find_import(same_site)["name"], self.article_import.name)
        self.assertIsNone(api.find_import(GUIDE))
        self.assertRaises(
            frappe.ValidationError, api.create_import, same_site, "Imported"
        )

    def test_the_website_of_an_import_cannot_be_changed(self):
        self.article_import.url = "https://other.example.com"
        self.assertRaises(frappe.CannotChangeConstantError, self.article_import.save)

    def test_a_website_whose_articles_were_deleted_is_imported_afresh(self):
        self.crawl()
        delete_category(self.category, with_articles=True)
        self.assertIsNone(api.find_import(HOME))
        name = api.create_import(HOME, category_name="Imported again")
        self.assertFalse(
            frappe.db.exists("HD Article Import", self.article_import.name)
        )
        self.article_import = frappe.get_doc("HD Article Import", name)
        self.assertTrue(self.import_guide())

    def test_a_website_being_read_is_not_imported_again(self):
        self.article_import.start_crawl()
        self.assertEqual(api.find_import(HOME)["name"], self.article_import.name)
        self.assertRaises(frappe.ValidationError, api.create_import, HOME, "Imported")

    def test_start_crawl_queues_one_job(self):
        self.article_import.start_crawl()
        self.assertEqual(self.article_import.status, "Queued")
        self.assertEqual(
            self.enqueue.call_args.kwargs["article_import"], self.article_import.name
        )
        with patch(
            "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.is_job_enqueued",
            return_value=True,
        ):
            self.assertRaises(frappe.ValidationError, self.article_import.start_crawl)

    def test_overlapping_starts_queue_one_crawl(self):
        second = frappe.get_doc("HD Article Import", self.article_import.name)
        self.article_import.start_crawl()
        # the first one's job is not there yet, as its request only just committed
        with patch(
            "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.is_job_enqueued",
            return_value=False,
        ):
            self.assertRaises(frappe.ValidationError, second.start_crawl)
        self.enqueue.assert_called_once()

    def test_a_crawl_whose_job_is_gone_is_marked_failed_by_the_scheduler(self):
        self.article_import.start_crawl()
        frappe.db.set_value(
            "HD Article Import",
            self.article_import.name,
            "modified",
            add_to_date(None, minutes=-2),
            update_modified=False,
        )
        with patch(
            "helpdesk.helpdesk.doctype.hd_article_import.hd_article_import.is_job_enqueued",
            return_value=False,
        ):
            # looking at it changes nothing
            self.assertEqual(
                api.get_import(self.article_import.name)["status"], "Queued"
            )
            reset_stuck_imports()
        self.assertEqual(api.get_import(self.article_import.name)["status"], "Failed")

    def test_a_sync_that_reads_no_page_fails_and_keeps_the_last_one(self):
        article = self.import_guide()
        self.article_import.db_set("last_synced_on", "2026-01-01 00:00:00")
        off_site = {"status": 301, "Location": "https://elsewhere.example.org/"}
        for response in ({"status": 403}, {"status": 404}, {"status": 503}, off_site):
            with self.subTest(response=response):
                self.site.add(f"{HOME}/", **response)
                self.site.add(GUIDE, **response)
                self.crawl()
                self.assertEqual(self.article_import.status, "Failed")
                self.assertEqual(
                    self.article_import.error,
                    "Couldn't read any page of docs.example.com. No articles were changed.",
                )
                self.assertEqual(
                    str(self.article_import.last_synced_on), "2026-01-01 00:00:00"
                )
        self.assertTrue(frappe.db.exists("HD Article", article))

    def test_a_sync_stopped_before_it_read_a_page_is_neither_failed_nor_synced(self):
        self.site.add(f"{HOME}/", status=403)
        with patch.object(
            HDArticleImport,
            "is_cancel_requested",
            PropertyMock(side_effect=[False, False, True]),
        ):
            self.crawl()
        self.assertEqual(self.article_import.stopped_reason, "cancelled")
        self.assertIsNone(self.article_import.error)
        self.assertIsNone(self.article_import.last_synced_on)

    def test_a_resumed_job_run_again_at_its_limit_reads_nothing_more(self):
        self.site.set_max_pages(1)
        self.crawl()
        pages = self.crawl(resume=True)
        self.assertEqual((len(pages), self.article_import.pages_crawled), (1, 1))

    def test_a_page_that_cannot_be_drafted_does_not_stop_the_others(self):
        self.site.page(f"{HOME}/bad", "<p>Bad</p>", "Bad")
        self.site.page(f"{HOME}/", '<a href="/bad">Bad</a><a href="/guide">Guide</a>')
        with patch.object(HDArticle, "validate", refuse_bad_article):
            pages = self.crawl()
        bad = pages[f"{HOME}/bad"]
        self.assertEqual(
            (bad.status, bad.error, bad.article), ("Failed", "not_drafted", None)
        )
        self.assertTrue(pages[GUIDE].article)
        self.assertEqual(
            (self.article_import.status, self.article_import.drafts_created),
            ("Completed", 2),
        )
        self.assertTrue(self.crawl()[f"{HOME}/bad"].article)

    def test_internal_address_is_refused(self):
        self.assertRaises(
            frappe.ValidationError,
            make_article_import,
            self.category,
            url="http://127.0.0.1",
        )

    def test_deleting_a_import_deletes_its_pages_not_its_articles(self):
        article = self.import_guide()
        self.article_import.delete()
        self.assertFalse(
            frappe.db.exists(
                "HD Article Import Page", {"article_import": self.article_import.name}
            )
        )
        self.assertTrue(frappe.db.exists("HD Article", article))


def refuse_bad_article(article):
    if article.title == "Bad":
        raise frappe.ValidationError

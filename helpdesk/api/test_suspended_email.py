from unittest.mock import patch

import frappe
from frappe.email.receive import EmailServer
from frappe.tests import IntegrationTestCase

from helpdesk.api.suspended_email import (
    delete_suspended_emails,
    get_suspended_email,
    get_suspended_emails,
)
from helpdesk.patches.add_unhandled_email_fields import (
    execute as backfill_unhandled_email_fields,
)
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    create_customer,
    create_user,
    get_suspended_email_names,
    make_email_account,
    make_unhandled_email,
    unique_email,
    unique_name,
)

ALERT_WITH_FILES = """\
From: =?utf-8?b?2YHYp9i32YXYqQ==?= <fatima@example.com>
To: "Doe, Jane" <jane@example.com>, support@example.com
Subject: =?utf-8?q?Caf=C3=A9_order?=
Content-Type: multipart/mixed; boundary="m"

--m
Content-Type: multipart/related; boundary="r"

--r
Content-Type: text/html; charset=utf-8
Content-Transfer-Encoding: 8bit

<p onclick="steal()">مرحبا</p><script>alert(1)</script>
<img src="cid:shot@x" onerror="steal()">
--r
Content-Type: image/png
Content-ID: <shot@x>
Content-Disposition: inline; filename="shot.png"
Content-Transfer-Encoding: base64

iVBORw0KGgo=
--r--
--m
Content-Type: application/pdf
Content-Disposition: attachment; filename="options.pdf"
Content-Transfer-Encoding: base64

JVBERi0xLjQ=
--m--
"""


class TestSuspendedEmail(IntegrationTestCase):
    def setUp(self):
        frappe.db.delete("Unhandled Email")

    def test_list_shows_held_machine_mail_newest_first(self):
        with self.freeze_time("2026-12-01 10:00:00"):
            alert = make_unhandled_email()
        with self.freeze_time("2026-12-02 10:00:00"):
            bounce = make_unhandled_email(
                reason="null return-path",
                sender="Mail Delivery Subsystem <MAILER-DAEMON@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        make_unhandled_email(reason="Traceback (most recent call last): ...")

        emails = get_suspended_emails()

        self.assertEqual([row.name for row in emails["data"]], [bounce, alert])
        self.assertEqual(emails["total_count"], 2)
        newest = emails["data"][0]
        self.assertEqual(newest.sender, "mailer-daemon@example.com")
        self.assertEqual(newest.sender_full_name, "Mail Delivery Subsystem")
        self.assertEqual(newest.subject, "Undelivered Mail Returned to Sender")
        self.assertEqual(str(newest.creation), "2026-12-02 10:00:00")
        self.assertNotIn("raw", newest)

    def test_filters_search_all_held_mail_and_the_list_pages(self):
        with self.freeze_time("2026-12-07 09:00:00"):
            alert = make_unhandled_email()
        with self.freeze_time("2026-12-03 09:00:00"):
            bounce = make_unhandled_email(
                reason="delivery status notification",
                sender="Mail System <mailer-daemon@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        with self.freeze_time("2026-11-20 09:00:00"):
            invoice = make_unhandled_email(
                reason="X-Auto-Generated",
                sender="billing@paylane.example.com",
                subject="Your invoice is ready",
            )

        with self.freeze_time("2026-12-07 12:00:00"):
            self.assertEqual(get_suspended_email_names(sender="mail sys"), [bounce])
            self.assertEqual(get_suspended_email_names(sender="paylane"), [invoice])
            self.assertEqual(get_suspended_email_names(subject="invoice"), [invoice])
            self.assertEqual(
                get_suspended_email_names(held_as="automated"), [alert, invoice]
            )
            self.assertEqual(get_suspended_email_names(held_as="bounce"), [bounce])
            self.assertEqual(get_suspended_email_names(received="today"), [alert])
            self.assertEqual(
                get_suspended_email_names(received="week"), [alert, bounce]
            )
            self.assertEqual(
                get_suspended_email_names(received="month"), [alert, bounce, invoice]
            )
            self.assertEqual(
                get_suspended_email_names(held_as="automated", sender="bill"), [invoice]
            )
            self.assertEqual(get_suspended_email_names(subject="nothing like this"), [])

            first_page = get_suspended_emails(page_length=2)
            self.assertEqual(
                get_suspended_email_names(name=invoice, subject="invoice"), [invoice]
            )
            self.assertEqual(get_suspended_email_names(name=invoice, sender="mail"), [])
        self.assertEqual([row.name for row in first_page["data"]], [alert, bounce])
        self.assertEqual(first_page["total_count"], 3)

    def test_mail_held_before_the_upgrade_is_listed_after_migrate(self):
        name = make_unhandled_email(
            sender="Mail System <MAILER-DAEMON@example.com>",
            subject="Undelivered Mail",
        )
        blank = {"sender": "", "sender_full_name": "", "subject": ""}
        frappe.db.set_value("Unhandled Email", name, blank)

        backfill_unhandled_email_fields()

        row = get_suspended_emails()["data"][0]
        self.assertEqual(row.name, name)
        self.assertEqual(row.sender, "mailer-daemon@example.com")
        self.assertEqual(row.sender_full_name, "Mail System")
        self.assertEqual(row.subject, "Undelivered Mail")

    def test_the_sender_is_read_from_from_only(self):
        raw = (
            "From: Alerts <alerts@example.com>\n"
            "X-Original-From: Someone Else <ceo@example.com>\n"
            "Subject: Disk almost full\n\nbody\n"
        )
        make_unhandled_email(raw=raw)

        row = get_suspended_emails()["data"][0]
        self.assertEqual(row.sender, "alerts@example.com")
        self.assertEqual(row.sender_full_name, "Alerts")

    def test_opening_a_mail_returns_its_safe_content_and_files(self):
        with self.freeze_time("2026-12-02 10:00:00"):
            name = make_unhandled_email(raw=ALERT_WITH_FILES)

        email = get_suspended_email(name)

        self.assertEqual(email["subject"], "Café order")
        self.assertEqual(email["sender"], "fatima@example.com")
        self.assertEqual(email["sender_full_name"], "فاطمة")
        self.assertEqual(
            email["to"],
            [
                {"name": "Doe, Jane", "email": "jane@example.com"},
                {"name": "", "email": "support@example.com"},
            ],
        )
        self.assertEqual(str(email["creation"]), "2026-12-02 10:00:00")
        self.assertEqual(email["hold_title"], "Held as automated mail")
        self.assertIn("<p>مرحبا</p>", email["content"])
        for unsafe in ("<script", "onerror", "onclick", "steal()", "alert(1)"):
            self.assertNotIn(unsafe, email["content"])
        self.assertIn('src="data:image/png;base64,iVBORw0KGgo="', email["content"])
        self.assertEqual(
            email["attachments"], [{"file_name": "options.pdf", "file_size": 8}]
        )
        self.assertIsNone(email["customer"])

    def test_a_plain_text_bounce_shows_all_its_text_unrendered(self):
        name = make_unhandled_email(
            reason="null return-path",
            raw="Subject: Failed\n\n<b>550</b> rejected\n\n> On Monday we wrote",
        )

        email = get_suspended_email(name)

        self.assertEqual(email["hold_title"], "Held as a delivery failure")
        self.assertIn("&lt;b&gt;550&lt;/b&gt; rejected", email["content"])
        self.assertIn("On Monday we wrote", email["content"])
        self.assertEqual(email["sender"], "")

    def test_a_mail_with_an_unknown_charset_still_opens(self):
        name = make_unhandled_email(
            raw="Content-Type: text/plain; charset=bogus\n\nstill readable"
        )

        self.assertIn("still readable", get_suspended_email(name)["content"])

    def test_a_known_contact_shows_their_customer(self):
        address = unique_email("held")
        contact = create_contact(unique_name("Held"), address, user=False)
        customer = create_customer(
            unique_name("Brightfield"),
            contacts=[{"contact_name": contact["contact"]}],
        )
        name = make_unhandled_email(sender=f"Jonas <{address.upper()}>")

        self.assertEqual(get_suspended_email(name)["customer"], customer.customer_name)

    def test_a_parse_failure_cannot_be_opened(self):
        name = make_unhandled_email(reason="Traceback (most recent call last): ...")

        with self.assertRaises(frappe.DoesNotExistError):
            get_suspended_email(name)

    def test_agent_deletes_one_or_several_and_gone_names_are_skipped(self):
        agent = create_agent(unique_email("agent")).name
        first, second, third, kept = (make_unhandled_email() for _ in range(4))

        with self.set_user(agent):
            delete_suspended_emails([first])
            delete_suspended_emails([first, second, third, "no-such-email"])

            self.assertEqual(get_suspended_email_names(), [kept])
            self.assertEqual(get_suspended_email(kept)["name"], kept)
        for name in (first, second, third):
            self.assertFalse(frappe.db.exists("Unhandled Email", name))

    def test_a_parse_failure_cannot_be_deleted(self):
        held = make_unhandled_email()
        failure = make_unhandled_email(reason="Traceback (most recent call last): ...")

        with self.assertRaises(frappe.PermissionError):
            delete_suspended_emails([held, failure])

        self.assertTrue(frappe.db.exists("Unhandled Email", held))
        self.assertTrue(frappe.db.exists("Unhandled Email", failure))

    def test_non_agent_cannot_list_open_or_delete(self):
        user = create_user(unique_email("customer")).name
        name = make_unhandled_email()

        with self.set_user(user):
            for call in (
                get_suspended_emails,
                lambda: get_suspended_email(name),
                lambda: delete_suspended_emails([name]),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()
        self.assertTrue(frappe.db.exists("Unhandled Email", name))

    def test_deleted_mail_does_not_return_when_the_server_sends_it_again(self):
        """IMAP "ALL" sync fetches held mail on every pull, until newer mail arrives."""
        with patch.object(EmailServer, "connect", return_value=True):
            account = frappe.get_doc(
                "Email Account", make_email_account(email_sync_option="ALL")
            )
        name = make_unhandled_email(email_account=account.name)
        message_id = frappe.db.get_value("Unhandled Email", name, "message_id")

        delete_suspended_emails([name])
        delete_suspended_emails([name])

        self.assertTrue(account.is_parked(message_id))
        self.assertEqual(get_suspended_email_names(), [])
        self.assertFalse(
            frappe.db.get_value("Unhandled Email", name, "raw"), "the content is gone"
        )

    def test_utf8_mail_is_held_without_losing_its_text(self):
        account = frappe.get_last_doc("Email Account")
        raw = (
            "Subject: تعذر\nContent-Type: text/plain; charset=utf-8\n"
            "Content-Transfer-Encoding: 8bit\n\nمرحبا\n"
        )

        # handle_bad_emails commits; keep the class rollback able to undo it
        with patch.object(frappe.db, "commit"):
            account.handle_bad_emails(None, raw.encode(), "X-Auto-Generated")

        email = get_suspended_email(get_suspended_email_names()[0])
        self.assertEqual(email["subject"], "تعذر")
        self.assertIn("مرحبا", email["content"])

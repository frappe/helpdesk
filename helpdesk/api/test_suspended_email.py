from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api.doc import get_filterable_fields, get_grouped_list, sort_options
from helpdesk.api.suspended_email import (
    block_senders,
    delete_suspended_emails,
    get_suspended_email,
    recover_suspended_email,
    recover_suspended_emails,
)
from helpdesk.patches.add_unhandled_email_fields import (
    execute as backfill_unhandled_email_fields,
)
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    create_customer,
    create_user,
    get_latest_ticket_communication,
    get_suspended_email_list,
    get_suspended_email_names,
    make_agent_manager,
    make_blocked_sender,
    make_inbox,
    make_ticket,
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
        agent = create_agent(unique_email("agent")).name
        with self.freeze_time("2026-12-01 10:00:00"):
            alert = make_unhandled_email()
        with self.freeze_time("2026-12-02 10:00:00"):
            bounce = make_unhandled_email(
                reason="null return-path",
                sender="Mail Delivery Subsystem <MAILER-DAEMON@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        make_unhandled_email(reason="Traceback (most recent call last): ...")

        # an admin may read the whole doctype, yet the list leaves parse failures out
        for user in ("Administrator", agent):
            with self.set_user(user):
                emails = get_suspended_email_list()
                self.assertEqual([row.name for row in emails["data"]], [bounce, alert])
                self.assertEqual(emails["total_count"], 2)

        self.assertEqual(
            [column["label"] for column in emails["columns"]],
            ["Sender", "Subject", "Received"],
        )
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

        def found(*conditions):
            return get_suspended_email_names(filters=list(conditions))

        automated = ["held_as", "=", "Automated mail"]
        with self.freeze_time("2026-12-07 12:00:00"):
            self.assertEqual(found(["sender_full_name", "LIKE", "%mail sys%"]), [bounce])
            self.assertEqual(found(["sender", "LIKE", "%paylane%"]), [invoice])
            self.assertEqual(found(["subject", "LIKE", "%invoice%"]), [invoice])
            self.assertEqual(found(automated), [alert, invoice])
            self.assertEqual(found(["held_as", "=", "Delivery failure"]), [bounce])
            self.assertEqual(
                found(["creation", "timespan", "last 7 days"]), [alert, bounce]
            )
            self.assertEqual(found(automated, ["sender", "LIKE", "%bill%"]), [invoice])
            self.assertEqual(found(["subject", "LIKE", "%nothing like this%"]), [])

        first_page = get_suspended_email_list(page_length=2)
        self.assertEqual([row.name for row in first_page["data"]], [alert, bounce])
        self.assertEqual(first_page["total_count"], 3)

    def test_grouping_counts_held_mail_only(self):
        make_unhandled_email()
        make_unhandled_email(reason="null return-path")
        make_unhandled_email(reason="Traceback (most recent call last): ...")

        groups = get_grouped_list(
            "Unhandled Email", fields=["held_as"], group_by="held_as"
        )

        self.assertCountEqual(
            [group.held_as for group in groups],
            ["Automated mail", "Delivery failure"],
        )

    def test_the_list_offers_only_the_mail_headers(self):
        offered = ["sender_full_name", "sender", "subject", "held_as", "creation"]

        self.assertEqual(
            [field["fieldname"] for field in get_filterable_fields("Unhandled Email")],
            offered,
        )
        self.assertEqual(
            [field["value"] for field in sort_options("Unhandled Email")], offered
        )
        self.assertEqual(
            [field["value"] for field in get_suspended_email_list()["fields"]], offered
        )

    def test_an_agent_reads_held_mail_and_nothing_else_of_the_doctype(self):
        agent = create_agent(unique_email("agent")).name
        held = make_unhandled_email()
        failure = make_unhandled_email(reason="Traceback (most recent call last): ...")

        with self.set_user(agent):
            self.assertEqual(frappe.get_list("Unhandled Email", pluck="name"), [held])
            self.assertTrue(frappe.has_permission("Unhandled Email", doc=held))
            self.assertFalse(frappe.has_permission("Unhandled Email", doc=failure))
            self.assertFalse(frappe.has_permission("Unhandled Email", "write", doc=held))

    def test_mail_held_before_the_upgrade_is_listed_after_migrate(self):
        name = make_unhandled_email(
            sender="Mail System <MAILER-DAEMON@example.com>",
            subject="Undelivered Mail",
        )
        blank = {"sender": "", "sender_full_name": "", "subject": "", "held_as": ""}
        frappe.db.set_value("Unhandled Email", name, blank)

        backfill_unhandled_email_fields()

        row = get_suspended_email_list()["data"][0]
        self.assertEqual(row.name, name)
        self.assertEqual(row.sender, "mailer-daemon@example.com")
        self.assertEqual(row.sender_full_name, "Mail System")
        self.assertEqual(row.subject, "Undelivered Mail")

    def test_migrate_sets_each_held_kind_from_the_reason(self):
        reasons = {
            "X-Auto-Generated": "Automated mail",
            "Auto-Submitted: auto-replied": "Automated mail",
            "delivery status notification": "Delivery failure",
            "null return-path": "Delivery failure",
            "blocked sender": "Blocked sender",
            "Traceback (most recent call last): ...": "",
        }
        names = {
            make_unhandled_email(reason=reason): kind
            for reason, kind in reasons.items()
        }
        frappe.db.set_value(
            "Unhandled Email", {"name": ["in", list(names)]}, "held_as", ""
        )

        backfill_unhandled_email_fields()

        for name, kind in names.items():
            held_as = frappe.db.get_value("Unhandled Email", name, "held_as") or ""
            self.assertEqual(held_as, kind)

    def test_the_sender_is_read_from_from_only(self):
        raw = (
            "From: Alerts <alerts@example.com>\n"
            "X-Original-From: Someone Else <ceo@example.com>\n"
            "Subject: Disk almost full\n\nbody\n"
        )
        make_unhandled_email(raw=raw)

        row = get_suspended_email_list()["data"][0]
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

    def test_opening_a_mail_loads_nothing_from_the_sender(self):
        raw = (
            "From: Promo <promo@example.com>\nSubject: Deals\n"
            "Content-Type: text/html; charset=utf-8\n\n"
            '<p>Hi</p><img src="https://track.example.net/o.gif?id=1" alt="logo">'
            '<img src="//track.example.net/p.gif">'
            '<img srcset="http://track.example.net/s.gif 2x">'
            '<div style="background-image: url(https://track.example.net/b.gif)">x</div>'
            '<video poster="https://track.example.net/v.gif"></video>\n'
        )
        name = make_unhandled_email(raw=raw)

        content = get_suspended_email(name)["content"]

        self.assertIn("<p>Hi</p>", content)
        self.assertNotIn("track.example.net", content)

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

    def test_non_agent_cannot_list_open_delete_or_recover(self):
        user = create_user(unique_email("customer")).name
        name = make_unhandled_email()

        with self.set_user(user):
            for call in (
                get_suspended_email_list,
                lambda: get_suspended_email(name),
                lambda: delete_suspended_emails([name]),
                lambda: recover_suspended_email(name),
                lambda: recover_suspended_emails([name]),
                lambda: block_senders([name]),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()
        self.assertTrue(frappe.db.exists("Unhandled Email", name))

    def test_deleted_mail_does_not_return_when_the_server_sends_it_again(self):
        """IMAP "ALL" sync fetches held mail on every pull, until newer mail arrives."""
        account = frappe.get_doc("Email Account", make_inbox(email_sync_option="ALL"))
        name = make_unhandled_email(email_account=account.name)
        message_id = frappe.db.get_value("Unhandled Email", name, "message_id")

        delete_suspended_emails([name])
        delete_suspended_emails([name])

        self.assertTrue(account.is_parked(message_id))
        self.assertEqual(get_suspended_email_names(), [])
        self.assertFalse(
            frappe.db.get_value("Unhandled Email", name, "raw"), "the content is gone"
        )

    def test_agent_recovers_a_mail_as_a_ticket_without_acknowledging_it(self):
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        agent = create_agent(unique_email("agent")).name
        sender, other = unique_email("jonas"), unique_email("other")
        name = make_unhandled_email(
            sender=f"Jonas <{sender}>",
            subject="Checkout is broken",
            email_account=make_inbox(),
        )

        with patch("frappe.sendmail") as sendmail:
            with self.set_user(agent):
                ticket = frappe.get_doc("HD Ticket", recover_suspended_email(name))
            # mail that was never held is still acknowledged
            make_ticket(raised_by=other)

        mailed = [r for c in sendmail.call_args_list for r in c.kwargs["recipients"]]
        self.assertNotIn(sender, mailed)
        self.assertIn(other, mailed)
        self.assertEqual(ticket.subject, "Checkout is broken")
        self.assertEqual(ticket.raised_by, sender)
        self.assertEqual(ticket.source, "Email")
        self.assertEqual(get_suspended_email_names(), [])
        self.assertFalse(frappe.db.exists("Unhandled Email", name))

    def test_a_recovered_ticket_keeps_the_text_and_files(self):
        # saving a file reads a PDF, and this one is only a header
        raw = ALERT_WITH_FILES.replace("pdf", "csv")
        name = make_unhandled_email(raw=raw, email_account=make_inbox())

        ticket = recover_suspended_email(name)

        communication = get_latest_ticket_communication(ticket)
        self.assertIn("مرحبا", communication.content)
        self.assertNotIn("<script", communication.content)
        files = frappe.get_all(
            "File", {"attached_to_name": communication.name}, pluck="file_name"
        )
        self.assertIn("options.csv", files)

    def test_a_recovered_reply_joins_its_ticket(self):
        account = make_inbox()
        original = recover_suspended_email(make_unhandled_email(email_account=account))
        message_id = get_latest_ticket_communication(original).message_id
        reply = make_unhandled_email(
            email_account=account,
            raw=(
                f"From: alerts@example.com\nIn-Reply-To: <{message_id}>\n"
                "Subject: Re: Disk almost full\n\nNow 99% full.\n"
            ),
        )

        self.assertEqual(recover_suspended_email(reply), original)
        self.assertIn("99% full", get_latest_ticket_communication(original).content)

    def test_recovered_mail_does_not_return_when_the_server_sends_it_again(self):
        account = make_inbox(email_sync_option="ALL")
        name = make_unhandled_email(email_account=account)
        message_id = frappe.db.get_value("Unhandled Email", name, "message_id")

        recover_suspended_email(name)

        self.assertTrue(frappe.get_doc("Email Account", account).is_parked(message_id))
        self.assertEqual(get_suspended_email_names(), [])
        with self.assertRaises(frappe.DoesNotExistError):
            recover_suspended_email(name)

    def test_mail_that_cannot_become_a_ticket_stays_held(self):
        account = make_inbox()
        inbox_address = frappe.db.get_value("Email Account", account, "email_id")
        stuck = [
            make_unhandled_email(),  # its email account is gone
            make_unhandled_email(sender=inbox_address, email_account=account),
            make_unhandled_email(raw="Subject: no sender\n\nhi", email_account=account),
        ]

        for name in stuck:
            with self.assertRaises(frappe.ValidationError):
                recover_suspended_email(name)

        self.assertCountEqual(get_suspended_email_names(), stuck)

    def test_agent_recovers_several_and_the_rest_stay_held(self):
        agent = create_agent(unique_email("agent")).name
        account = make_inbox()
        # distinct subjects, as intake threads same subject and sender into one ticket
        first, second = (
            make_unhandled_email(subject=subject, email_account=account)
            for subject in ("Disk almost full", "Backup failed")
        )
        stuck = make_unhandled_email()  # its email account is gone

        with self.set_user(agent):
            tickets = recover_suspended_emails([first, stuck, second, "no-such-email"])

        self.assertCountEqual(tickets, [first, second])
        self.assertEqual(len(set(tickets.values())), 2)
        self.assertEqual(get_suspended_email_names(), [stuck])

    def test_agent_blocks_the_senders_of_held_mail(self):
        agent = create_agent(unique_email("agent")).name
        sender, other = unique_email("spam"), unique_email("other")
        first = make_unhandled_email(sender=f"Spam <{sender.upper()}>")
        second = make_unhandled_email(sender=sender)
        untouched = make_unhandled_email(sender=other)
        self.assertFalse(get_suspended_email(first)["blocked"])

        with self.set_user(agent):
            self.assertEqual(block_senders([first, second]), [sender])
            self.assertEqual(block_senders([first]), [sender])

        self.assertTrue(get_suspended_email(second)["blocked"])
        self.assertFalse(get_suspended_email(untouched)["blocked"])
        self.assertCountEqual(get_suspended_email_names(), [first, second, untouched])

    def test_mail_with_no_sender_has_nothing_to_block(self):
        name = make_unhandled_email(raw="Subject: no sender\n\nhi")

        with self.assertRaises(frappe.ValidationError):
            block_senders([name])

    def test_a_blocked_entry_is_an_address_or_a_domain(self):
        self.assertEqual(
            make_blocked_sender("  Spam@Example.ORG "), "spam@example.org"
        )
        self.assertEqual(make_blocked_sender("@Example.net"), "@example.net")
        for entry in ("example.com", "a@b@c.com", "two words@example.com", "@"):
            with self.assertRaises(frappe.ValidationError):
                make_blocked_sender(entry)

    def test_only_admins_can_edit_the_blocked_list(self):
        agent = create_agent(unique_email("agent")).name
        manager = make_agent_manager()

        for ptype in ("read", "create", "delete"):
            self.assertFalse(
                frappe.has_permission("HD Blocked Sender", ptype, user=agent)
            )
            self.assertTrue(
                frappe.has_permission("HD Blocked Sender", ptype, user=manager)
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

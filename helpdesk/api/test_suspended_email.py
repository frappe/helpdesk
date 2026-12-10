from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api.doc import get_filterable_fields, get_quick_filters, sort_options
from helpdesk.api.suspended_email import (
    block_senders,
    delete_suspended_emails,
    get_suspended_email,
    recover_suspended_email,
    recover_suspended_emails,
    unblock_sender,
)
from helpdesk.helpdesk.doctype.hd_suspended_email.hd_suspended_email import DELETED
from helpdesk.patches.move_held_mail_to_suspended_email import execute as move_held_mail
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
    make_suspended_email,
    make_ticket,
    pull_mail,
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


def make_deleted_placeholder() -> str:
    """What deleting leaves behind for a server that sends the mail again."""
    name = make_suspended_email()
    frappe.db.set_value("HD Suspended Email", name, "status", DELETED)
    return name


def make_unhandled_email(reason: str, raw: str) -> str:
    """A mail parked by the framework, as Helpdesk did before suspended emails."""
    email = frappe.get_doc(
        {
            "doctype": "Unhandled Email",
            "reason": reason,
            "raw": raw,
            "message_id": f"<{frappe.generate_hash(length=12)}@example.com>",
        }
    )
    return email.insert(ignore_permissions=True).name


class TestSuspendedEmail(IntegrationTestCase):
    def setUp(self):
        frappe.db.delete("HD Suspended Email")
        frappe.db.delete("Unhandled Email")

    def test_list_shows_held_machine_mail_newest_first(self):
        agent = create_agent(unique_email("agent")).name
        with self.freeze_time("2026-12-01 10:00:00"):
            alert = make_suspended_email()
        with self.freeze_time("2026-12-02 10:00:00"):
            bounce = make_suspended_email(
                reason="null return-path",
                sender="Mail Delivery Subsystem <MAILER-DAEMON@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        make_deleted_placeholder()

        # an admin may read the whole doctype, yet the list leaves placeholders out
        for user in ("Administrator", agent):
            with self.set_user(user):
                emails = get_suspended_email_list()
                self.assertEqual([row.name for row in emails["data"]], [bounce, alert])
                self.assertEqual(emails["total_count"], 2)

        self.assertEqual(
            [column["label"] for column in emails["columns"]],
            ["Sender", "Subject", "Held As", "Received"],
        )
        newest = emails["data"][0]
        self.assertEqual(newest.sender, "mailer-daemon@example.com")
        self.assertEqual(newest.sender_full_name, "Mail Delivery Subsystem")
        self.assertEqual(newest.subject, "Undelivered Mail Returned to Sender")
        self.assertEqual(str(newest.creation), "2026-12-02 10:00:00")
        self.assertNotIn("raw_email", newest)

    def test_filters_search_all_held_mail_and_the_list_pages(self):
        with self.freeze_time("2026-12-07 09:00:00"):
            alert = make_suspended_email()
        with self.freeze_time("2026-12-03 09:00:00"):
            bounce = make_suspended_email(
                reason="delivery status notification",
                sender="Mail System <mailer-daemon@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        with self.freeze_time("2026-11-20 09:00:00"):
            invoice = make_suspended_email(
                reason="X-Auto-Generated",
                sender="billing@paylane.example.com",
                subject="Your invoice is ready",
            )

        def found(*conditions):
            return get_suspended_email_names(filters=list(conditions))

        automated = ["held_as", "=", "Automated mail"]
        with self.freeze_time("2026-12-07 12:00:00"):
            self.assertEqual(
                found(["sender_full_name", "LIKE", "%mail sys%"]), [bounce]
            )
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

    def test_the_list_offers_only_the_mail_headers(self):
        offered = ["sender_full_name", "sender", "subject", "held_as", "creation"]

        self.assertEqual(
            [
                field["fieldname"]
                for field in get_filterable_fields("HD Suspended Email")
            ],
            offered,
        )
        self.assertEqual(
            [field["value"] for field in sort_options("HD Suspended Email")], offered
        )

    def test_agents_read_held_mail_and_customers_none(self):
        agent = create_agent(unique_email("agent")).name
        customer = create_user(unique_email("customer")).name
        held = make_suspended_email()
        make_deleted_placeholder()

        with self.set_user(agent):
            self.assertEqual(
                frappe.get_list("HD Suspended Email", pluck="name"), [held]
            )
            self.assertFalse(
                frappe.has_permission("HD Suspended Email", "write", doc=held)
            )
        self.assertFalse(frappe.has_permission("HD Suspended Email", user=customer))

    def test_held_mail_is_kept_past_the_log_cleanup(self):
        self.assertNotIn(
            "HD Suspended Email", frappe.get_hooks("default_log_clearing_doctypes")
        )

    def test_mail_parked_before_the_upgrade_moves_to_suspended_emails(self):
        with self.freeze_time("2026-12-01 10:00:00"):
            bounce = make_unhandled_email(
                "null return-path",
                "From: Mail System <MAILER-DAEMON@example.com>\n"
                "Subject: Undelivered Mail\n\nreturned\n",
            )
        reasons = ("X-Auto-Generated", "Auto-Submitted: auto-replied")
        for reason in reasons:
            make_unhandled_email(reason, "From: a@example.com\n\nhi\n")
        failure = make_unhandled_email("Traceback (most recent call last): ...", "?")
        message_id = frappe.db.get_value("Unhandled Email", bounce, "message_id")

        move_held_mail()

        self.assertEqual(frappe.get_all("Unhandled Email", pluck="name"), [failure])
        newest_last = get_suspended_email_list()["data"][::-1]
        self.assertEqual(len(newest_last), 3)
        moved = newest_last[0]
        self.assertEqual(moved.sender, "mailer-daemon@example.com")
        self.assertEqual(moved.subject, "Undelivered Mail")
        self.assertEqual(str(moved.creation), "2026-12-01 10:00:00")
        self.assertIn("returned", get_suspended_email(moved.name)["content"])
        held_for = frappe.db.get_value("HD Suspended Email", moved.name, "message_id")
        self.assertEqual(held_for, message_id)
        self.assertEqual(
            frappe.get_all(
                "HD Suspended Email",
                {"held_as": "Automated mail"},
                pluck="reason",
                order_by="reason",
            ),
            sorted(reasons),
        )

    def test_the_sender_is_read_from_from_only(self):
        raw = (
            "From: Alerts <alerts@example.com>\n"
            "X-Original-From: Someone Else <ceo@example.com>\n"
            "Subject: Disk almost full\n\nbody\n"
        )
        make_suspended_email(raw=raw)

        row = get_suspended_email_list()["data"][0]
        self.assertEqual(row.sender, "alerts@example.com")
        self.assertEqual(row.sender_full_name, "Alerts")

    def test_one_sender_filter_matches_name_or_address(self):
        named = make_suspended_email(
            sender="Paylane Billing <invoices@paylane.example>"
        )
        make_suspended_email(sender="Monitoring <alerts@example.com>")

        for text in ("paylane billing", "invoices@pay"):
            with self.subTest(text=text):
                filters = [["sender_search", "LIKE", f"%{text}%"]]
                self.assertEqual(get_suspended_email_names(filters), [named])
        quick_filters = [f["name"] for f in get_quick_filters("HD Suspended Email")]
        self.assertEqual(quick_filters, ["sender_search", "subject", "held_as"])

    def test_headers_are_stored_as_text_not_html(self):
        name = make_suspended_email(subject="Load <b>high</b> on <db-1>")

        email = frappe.get_doc("HD Suspended Email", name)
        self.assertEqual(email.subject, "Load <b>high</b> on <db-1>")
        self.assertTrue(email.message_id.startswith("<"))

    def test_opening_a_mail_returns_its_safe_content_and_files(self):
        with self.freeze_time("2026-12-02 10:00:00"):
            name = make_suspended_email(raw=ALERT_WITH_FILES)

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
        name = make_suspended_email(raw=raw)

        content = get_suspended_email(name)["content"]

        self.assertIn("<p>Hi</p>", content)
        self.assertNotIn("track.example.net", content)

    def test_a_plain_text_bounce_shows_all_its_text_unrendered(self):
        name = make_suspended_email(
            reason="null return-path",
            raw="Subject: Failed\n\n<b>550</b> rejected\n\n> On Monday we wrote",
        )

        email = get_suspended_email(name)

        self.assertEqual(email["hold_title"], "Held as a delivery failure")
        self.assertIn("&lt;b&gt;550&lt;/b&gt; rejected", email["content"])
        self.assertIn("On Monday we wrote", email["content"])
        self.assertEqual(email["sender"], "")

    def test_a_mail_with_an_unknown_charset_still_opens(self):
        name = make_suspended_email(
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
        name = make_suspended_email(sender=f"Jonas <{address.upper()}>")

        self.assertEqual(get_suspended_email(name)["customer"], customer.customer_name)

    def test_a_deleted_mail_cannot_be_opened(self):
        with self.assertRaises(frappe.DoesNotExistError):
            get_suspended_email(make_deleted_placeholder())

    def test_agent_deletes_one_or_several_and_gone_names_are_skipped(self):
        agent = create_agent(unique_email("agent")).name
        first, second, third, kept = (make_suspended_email() for _ in range(4))

        with self.set_user(agent):
            delete_suspended_emails([first])
            delete_suspended_emails([first, second, third, "no-such-email"])

            self.assertEqual(get_suspended_email_names(), [kept])
            self.assertEqual(get_suspended_email(kept)["name"], kept)
        for name in (first, second, third):
            self.assertFalse(frappe.db.exists("HD Suspended Email", name))

    def test_non_agent_cannot_list_open_delete_or_recover(self):
        user = create_user(unique_email("customer")).name
        name = make_suspended_email()

        with self.set_user(user):
            for call in (
                get_suspended_email_list,
                lambda: get_suspended_email(name),
                lambda: delete_suspended_emails([name]),
                lambda: recover_suspended_email(name),
                lambda: recover_suspended_emails([name]),
                lambda: block_senders([name]),
                lambda: unblock_sender(name),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()
        self.assertTrue(frappe.db.exists("HD Suspended Email", name))

    def test_deleted_mail_does_not_return_when_the_server_sends_it_again(self):
        """IMAP "ALL" sync fetches held mail on every pull, until newer mail arrives."""
        account = frappe.get_doc("Email Account", make_inbox(email_sync_option="ALL"))
        name = make_suspended_email(email_account=account.name)
        message_id = frappe.db.get_value("HD Suspended Email", name, "message_id")

        delete_suspended_emails([name])
        delete_suspended_emails([name])

        self.assertTrue(account.is_parked(message_id))
        self.assertEqual(get_suspended_email_names(), [])
        placeholder = frappe.db.get_value(
            "HD Suspended Email", name, ["status", "sender", "raw_email"], as_dict=True
        )
        self.assertEqual(placeholder.status, DELETED)
        self.assertFalse(placeholder.sender or placeholder.raw_email)
        self.assertFalse(
            frappe.db.exists("File", {"attached_to_name": name}), "the content is gone"
        )

    def test_agent_recovers_a_mail_as_a_ticket_without_acknowledging_it(self):
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        agent = create_agent(unique_email("agent")).name
        sender, other = unique_email("jonas"), unique_email("other")
        name = make_suspended_email(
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
        self.assertFalse(frappe.db.exists("HD Suspended Email", name))

    def test_a_recovered_ticket_keeps_the_text_and_files(self):
        # saving a file reads a PDF, and this one is only a header
        raw = ALERT_WITH_FILES.replace("pdf", "csv")
        name = make_suspended_email(raw=raw, email_account=make_inbox())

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
        original = recover_suspended_email(make_suspended_email(email_account=account))
        message_id = get_latest_ticket_communication(original).message_id
        reply = make_suspended_email(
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
        raw = (
            f"Message-ID: <{frappe.generate_hash(length=12)}@example.com>\n"
            "From: alerts@example.com\nAuto-Submitted: auto-generated\n"
            "Subject: Disk almost full\n\nThe disk is 91% full.\n"
        )
        pull_mail(account, raw)
        name = get_suspended_email_names()[0]

        recover_suspended_email(name)

        self.assertEqual(pull_mail(account, raw), [])
        self.assertEqual(get_suspended_email_names(), [])
        with self.assertRaises(frappe.DoesNotExistError):
            recover_suspended_email(name)

    def test_mail_that_cannot_become_a_ticket_stays_held(self):
        account = make_inbox()
        inbox_address = frappe.db.get_value("Email Account", account, "email_id")
        stuck = [
            make_suspended_email(),  # its email account is gone
            make_suspended_email(sender=inbox_address, email_account=account),
            make_suspended_email(raw="Subject: no sender\n\nhi", email_account=account),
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
            make_suspended_email(subject=subject, email_account=account)
            for subject in ("Disk almost full", "Backup failed")
        )
        stuck = make_suspended_email()  # its email account is gone

        with self.set_user(agent):
            tickets = recover_suspended_emails([first, stuck, second, "no-such-email"])

        self.assertCountEqual(tickets, [first, second])
        self.assertEqual(len(set(tickets.values())), 2)
        self.assertEqual(get_suspended_email_names(), [stuck])

    def test_agent_blocks_the_senders_of_held_mail(self):
        agent = create_agent(unique_email("agent")).name
        sender, other = unique_email("spam"), unique_email("other")
        first = make_suspended_email(sender=f"Spam <{sender.upper()}>")
        second = make_suspended_email(sender=sender)
        untouched = make_suspended_email(sender=other)
        self.assertFalse(get_suspended_email(first)["blocked"])

        with self.set_user(agent):
            self.assertEqual(block_senders([first, second]), [sender])
            self.assertEqual(block_senders([first]), [sender])

        self.assertTrue(get_suspended_email(second)["blocked"])
        self.assertFalse(get_suspended_email(untouched)["blocked"])
        self.assertCountEqual(get_suspended_email_names(), [first, second, untouched])

    def test_agent_unblocks_the_sender_of_held_mail(self):
        agent = create_agent(unique_email("agent")).name
        sender = unique_email("spam")
        other = make_blocked_sender(unique_email("other"))
        name = make_suspended_email(sender=sender)
        make_blocked_sender(sender)

        with self.set_user(agent):
            self.assertEqual(unblock_sender(name), sender)
            # a second agent may have got there first
            self.assertEqual(unblock_sender(name), sender)

        self.assertFalse(get_suspended_email(name)["blocked"])
        self.assertTrue(frappe.db.exists("HD Blocked Sender", other))

    def test_agent_cannot_unblock_a_whole_domain(self):
        agent = create_agent(unique_email("agent")).name
        domain = make_blocked_sender(f"@{unique_name('spam').lower()}.example")
        name = make_suspended_email(sender=f"deals{domain}")

        with self.set_user(agent), self.assertRaises(frappe.ValidationError):
            unblock_sender(name)

        self.assertTrue(frappe.db.exists("HD Blocked Sender", domain))

    def test_mail_with_no_sender_has_nothing_to_block(self):
        name = make_suspended_email(raw="Subject: no sender\n\nhi")

        with self.assertRaises(frappe.ValidationError):
            block_senders([name])

    def test_a_blocked_entry_is_an_address_or_a_domain(self):
        self.assertEqual(make_blocked_sender("  Spam@Example.ORG "), "spam@example.org")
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

    def test_mail_is_held_byte_for_byte(self):
        account = make_inbox()
        # Latin-1, sent 8-bit: no longer valid UTF-8 once decoded and re-encoded
        raw = (
            "From: Ren\xe9e <renee@example.com>\nSubject: Caf\xe9\n"
            "Auto-Submitted: auto-generated\n"
            "Content-Type: text/plain; charset=iso-8859-1\n"
            "Content-Transfer-Encoding: 8bit\n\nUn caf\xe9, s'il vous pla\xeet.\n"
        ).encode("latin-1")

        pull_mail(account, raw)

        name = get_suspended_email_names()[0]
        self.assertEqual(
            frappe.get_doc("HD Suspended Email", name).get_raw_email(), raw
        )
        self.assertIn("Un café", get_suspended_email(name)["content"])
        ticket = recover_suspended_email(name)
        self.assertIn("Un café", get_latest_ticket_communication(ticket).content)

    def test_utf8_mail_is_held_without_losing_its_text(self):
        raw = (
            "Subject: تعذر\nAuto-Submitted: auto-generated\n"
            "Content-Type: text/plain; charset=utf-8\n"
            "Content-Transfer-Encoding: 8bit\n\nمرحبا\n"
        )

        pull_mail(make_inbox(), raw)

        email = get_suspended_email(get_suspended_email_names()[0])
        self.assertEqual(email["subject"], "تعذر")
        self.assertIn("مرحبا", email["content"])

    def test_a_mail_that_cannot_be_held_is_kept_as_unhandled(self):
        raw = "From: alerts@example.com\nAuto-Submitted: auto-generated\n\nhi\n"
        failing = patch(
            "helpdesk.helpdesk.doctype.hd_suspended_email.hd_suspended_email."
            "HDSuspendedEmail.save_raw_email",
            side_effect=OSError("disk full"),
        )

        with failing:
            pull_mail(make_inbox(), raw)

        self.assertFalse(frappe.db.exists("HD Suspended Email", {}))
        self.assertTrue(
            frappe.db.exists("Unhandled Email", {"raw": ["like", "%alerts@%"]})
        )

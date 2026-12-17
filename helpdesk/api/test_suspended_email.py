import base64
import json
import quopri
from unittest.mock import patch

import frappe
from bs4 import BeautifulSoup
from frappe.tests import IntegrationTestCase

from helpdesk.api.contact import get_contact_info
from helpdesk.api.suspended_email import (
    block,
    delete_suspended_emails,
    get_blocked_senders,
    get_suspended_email,
    get_suspended_emails,
    mark_ticket_as_spam,
    recover_as_ticket,
    recover_suspended_emails,
    unblock,
)
from helpdesk.helpdesk.utils.email import get_helpdesk_inboxes
from helpdesk.overrides.email_account import is_blocked
from helpdesk.test_utils import (
    add_message,
    create_agent,
    create_user,
    get_latest_ticket_communication,
    get_suspended_email_names,
    make_agent_manager,
    make_inbox,
    make_raw_mail,
    make_sent_ticket_communication,
    make_suspended_email,
    make_ticket,
    receive_mail,
    unique_email,
)

# the attachment is a CSV: saving a file reads a PDF, and a stub PDF would fail
ALERT_WITH_FILES = """\
From: =?utf-8?q?F=C3=A1tima_Zahra?= <fatima@example.com>
To: "Doe, Jane" <jane@example.com>, support@example.com
Cc: Ops <ops@example.com>
Subject: =?utf-8?q?Caf=C3=A9_order?=
Auto-Submitted: auto-generated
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
Content-Type: text/csv
Content-Disposition: attachment; filename="options.csv"

a,b
--m--
"""


class TestSuspendedEmail(IntegrationTestCase):
    def setUp(self):
        frappe.db.delete("Communication", {"email_status": "Spam"})
        # a block left on the site would change why the mail here is held
        frappe.db.delete("Email Rule")

    def test_agents_and_managers_list_held_mail_newest_first(self):
        agent = create_agent(unique_email("agent")).name
        manager = make_agent_manager()
        with self.freeze_time("2026-12-01 10:00:00"):
            alert = make_suspended_email()
        with self.freeze_time("2026-12-02 10:00:00"):
            bounce = make_suspended_email(
                headers="Return-Path: <>\n",
                sender="Mail Delivery Subsystem <MAILER-DAEMON@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )

        for user in ("Administrator", agent, manager):
            with self.set_user(user):
                emails = get_suspended_emails()
                self.assertEqual([row.name for row in emails["data"]], [bounce, alert])
                self.assertEqual(emails["total_count"], 2)

        newest = emails["data"][0]
        self.assertEqual(newest.sender_full_name, "Mail Delivery Subsystem")
        self.assertEqual(newest.subject, "Undelivered Mail Returned to Sender")
        self.assertEqual(str(newest.creation), "2026-12-02 10:00:00")
        self.assertNotIn("content", newest)

    def test_filters_order_and_pages(self):
        with self.freeze_time("2026-12-07 09:00:00"):
            alert = make_suspended_email()
        with self.freeze_time("2026-12-03 09:00:00"):
            bounce = make_suspended_email(
                headers="Return-Path: <>\n",
                sender="Mail System <mailer-daemon@example.com>",
                subject="Undelivered Mail Returned to Sender",
            )
        with self.freeze_time("2026-11-20 09:00:00"):
            invoice = make_suspended_email(
                sender="Paylane Billing <billing@paylane.example.com>",
                subject="Your invoice is ready",
            )

        def like(field: str, text: str) -> list:
            # as the list's quick filter sends typed text
            return [[field, "LIKE", f"%{text}%"]]

        self.assertEqual(
            get_suspended_email_names(like("sender", "mail sys")), [bounce]
        )
        self.assertEqual(
            get_suspended_email_names(like("sender", "billing@pay")), [invoice]
        )
        self.assertEqual(
            get_suspended_email_names(like("sender", "Paylane")), [invoice]
        )
        self.assertEqual(
            get_suspended_email_names([["sender", "=", "billing@paylane.example.com"]]),
            [invoice],
        )
        self.assertEqual(
            get_suspended_email_names(like("subject", "invoice")), [invoice]
        )
        self.assertEqual(
            get_suspended_email_names(like("subject", "nothing like it")), []
        )
        block("billing@paylane.example.com")
        blocked = get_suspended_email_names([["held_as", "=", "Blocked sender"]])
        automated = get_suspended_email_names([["held_as", "=", "Automated mail"]])
        self.assertIn(invoice, blocked)
        self.assertNotIn(alert, blocked)
        self.assertIn(alert, automated)
        self.assertNotIn(invoice, automated)
        with self.assertRaises(frappe.ValidationError):
            get_suspended_email_names([["held_as", "=", "Anything"]])

        first_page = get_suspended_emails(page_length=2)
        self.assertEqual([row.name for row in first_page["data"]], [alert, bounce])
        self.assertEqual(first_page["total_count"], 3)
        oldest = get_suspended_emails(order_by="creation asc", page_length=1)
        self.assertEqual([row.name for row in oldest["data"]], [invoice])
        by_subject = get_suspended_emails(order_by="subject asc")
        self.assertEqual([row.name for row in by_subject["data"]][0], alert)

    def test_the_list_refuses_other_fields_and_sorts(self):
        make_suspended_email()

        for filters in (
            [["content", "LIKE", "%91%"]],
            [["email_account", "=", "Support"]],
            [["subject", "NOT LIKE", "%x%"]],
        ):
            with self.assertRaises(frappe.ValidationError):
                get_suspended_emails(filters=filters)
        for order_by in ("content desc", "creation; drop table", "subject sideways"):
            with self.assertRaises(frappe.ValidationError):
                get_suspended_emails(order_by=order_by)

    def test_mail_of_other_inboxes_and_people_never_lists(self):
        human = make_raw_mail(unique_email("human"))
        receive_mail(make_inbox(), human)
        other = make_inbox(imap_folder=[{"folder_name": "INBOX", "append_to": "ToDo"}])
        frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Received",
                "email_account": other,
                "email_status": "Spam",
                "subject": "Another app's spam",
            }
        ).insert(ignore_permissions=True)

        self.assertEqual(get_suspended_email_names(), [])

    def test_customers_cannot_reach_held_mail(self):
        customer = create_user(unique_email("customer")).name
        name = make_suspended_email()

        with self.set_user(customer):
            for call in (
                get_suspended_emails,
                lambda: get_suspended_email(name),
                *self.get_actions(name),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()
        self.assertEqual(get_suspended_email_names(), [name])

    def test_agents_read_held_mail_but_cannot_act_on_it(self):
        agent = create_agent(unique_email("agent")).name
        name = make_suspended_email()

        with self.set_user(agent):
            self.assertEqual(get_suspended_email(name)["name"], name)
            for call in self.get_actions(name):
                with self.assertRaises(frappe.PermissionError):
                    call()
        self.assertEqual(get_suspended_email_names(), [name])

    @staticmethod
    def get_actions(name: str) -> tuple:
        return (
            lambda: delete_suspended_emails([name]),
            lambda: recover_suspended_emails([name]),
            lambda: block("spam@example.com"),
            lambda: unblock("spam@example.com"),
            lambda: mark_ticket_as_spam("0001"),
            get_blocked_senders,
        )

    def test_opening_a_mail_returns_its_safe_content_and_file_names(self):
        with self.freeze_time("2026-12-02 10:00:00"):
            name = make_suspended_email(raw=ALERT_WITH_FILES)

        email = get_suspended_email(name)

        self.assertEqual(email["subject"], "Café order")
        self.assertEqual(email["sender"], "fatima@example.com")
        self.assertEqual(email["sender_full_name"], "Fátima Zahra")
        self.assertEqual(
            email["to"],
            [
                "jane@example.com",
                "support@example.com",
            ],
        )
        self.assertEqual(email["cc"], ["ops@example.com"])
        self.assertEqual(str(email["creation"]), "2026-12-02 10:00:00")
        self.assertIn("مرحبا", email["content"])
        for unsafe in ("<script", "onerror", "onclick", "steal()", "alert(1)"):
            self.assertNotIn(unsafe, email["content"])
        # no image loads, not even the mail's own: it is listed with the other files
        self.assertNotIn("src=", email["content"])
        self.assertEqual(
            sorted(file["file_name"] for file in email["attachments"]),
            ["options.csv", "shot.png"],
        )
        self.assertTrue(all(file["file_size"] for file in email["attachments"]))
        self.assertFalse(email["blocked"])
        self.assertEqual(email["hold_title"], "Held as automated mail")

    def test_undisclosed_recipients_show_no_one(self):
        raw = make_raw_mail(
            unique_email("held"),
            "To: undisclosed-recipients:;\nAuto-Submitted: auto-generated\n",
        )

        email = get_suspended_email(make_suspended_email(raw=raw))

        self.assertEqual((email["to"], email["cc"]), ([], []))

    def test_opening_a_mail_loads_nothing_from_the_sender(self):
        raw = (
            "From: Promo <promo@example.com>\nSubject: Deals\n"
            "Auto-Submitted: auto-generated\n"
            "Content-Type: text/html; charset=utf-8\n\n"
            '<p>Hi</p><img src="https://track.example.net/o.gif?id=1" alt="logo">'
            '<img src="//track.example.net/p.gif">'
            '<img srcset="http://track.example.net/s.gif 2x">'
            '<table><td background="https://track.example.net/b.gif">x</td></table>'
            '<video poster="https://track.example.net/v.gif"></video>'
            '<p style="background-image:url(https://track.example.net/u.gif)">y</p>'
            "<p style=\"background-image:image-set('https://track.example.net/i.gif' 1x)\">z</p>\n"
        )
        name = make_suspended_email(raw=raw)

        content = get_suspended_email(name)["content"]

        self.assertIn("<p>Hi</p>", content)
        self.assertNotIn("track.example.net", content)

    def test_a_plain_text_bounce_shows_all_its_text_unrendered(self):
        name = make_suspended_email(
            raw=(
                "From: mailer-daemon@example.com\nReturn-Path: <>\nSubject: Failed\n\n"
                "<b>550</b> rejected\n\n> On Monday we wrote"
            )
        )

        email = get_suspended_email(name)

        self.assertFalse(email["blocked"])
        self.assertEqual(email["hold_title"], "Held as automated mail")
        self.assertIn("&lt;b&gt;550&lt;/b&gt; rejected", email["content"])
        # newlines kept, for the page to show as plain text
        self.assertIn("\n&gt; On Monday we wrote", email["content"])

    def test_a_bounce_shows_its_text_and_the_mail_it_returns(self):
        returned = (
            "DKIM-Signature: v=1; a=rsa-sha256; c=relaxed/relaxed; d=example.com;\n"
            "\th=Date:To:From:Subject; bh=dGhpcyBpcyBhIGxvbmcgZW5vdWdoIGJvZHkgaGFzaA==\n"
            "From: support@example.com\nTo: jane@example.com\nSubject: March invoice\n"
            'Content-Type: multipart/alternative; boundary="=="\n\n'
            "--==\nContent-Type: text/html; charset=utf-8\n\n"
            "<p><b>Please send the invoice</b></p>\n--==--\n"
        ).encode()
        encodings = {
            "7bit": returned,
            "quoted-printable": quopri.encodestring(returned),
            "base64": base64.encodebytes(returned),
        }
        for encoding, attached in encodings.items():
            with self.subTest(encoding):
                raw = (
                    "From: mailer-daemon@example.com\nReturn-Path: <>\nSubject: Delayed\n"
                    'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\n\n'
                    "--b\nContent-Type: text/plain; charset=utf-8\n\n"
                    "Could not deliver to <jane@example.com>\nWill keep trying\n"
                    "--b\nContent-Type: message/rfc822\n"
                    f"Content-Transfer-Encoding: {encoding}\n\n"
                    f"{attached.decode()}\n--b--\n"
                )

                content = get_suspended_email(make_suspended_email(raw=raw))["content"]

                self.assertIn(
                    "Could not deliver to &lt;jane@example.com&gt;<br/>Will keep trying",
                    content,
                )
                self.assertIn("<p>Subject: March invoice</p>", content)
                self.assertIn("<b>Please send the invoice</b>", content)
                self.assertNotIn("DKIM-Signature", content)
                self.assertNotIn("=3D", content)

    def test_wide_mail_shrinks_to_the_panel(self):
        raw = (
            "From: alerts@example.com\nSubject: Wide\n"
            "Auto-Submitted: auto-generated\n"
            "Content-Type: text/html; charset=utf-8\n\n"
            '<table width="600" cellpadding="0"><tr><td style="width:600px">a</td></tr></table>'
            '<div style="width:640px;min-width:640px;max-width:50%">b</div>'
            '<table width="32"><tr><td width="100%">c</td></tr></table>\n'
        )

        content = get_suspended_email(make_suspended_email(raw=raw))["content"]
        soup = BeautifulSoup(content, "html.parser")
        layout, data = soup.find_all("table")

        self.assertEqual(layout["style"], "width:min(100%, 600px);")
        self.assertFalse(layout.has_attr("width"))
        self.assertEqual(layout.td["style"], "width:auto")
        self.assertEqual(layout.tr["style"], "border-width:0;")
        self.assertEqual(
            soup.div["style"], "width:min(100%, 640px);min-width:0;max-width:50%"
        )
        # small and relative widths, and the lines of a data table, stay
        self.assertEqual(data["style"], "width:32px;")
        self.assertEqual(data.td["width"], "100%")
        self.assertFalse(data.tr.has_attr("style"))

    def test_a_mail_attached_in_broken_base64_is_still_held(self):
        raw = (
            "From: mailer-daemon@example.com\nReturn-Path: <>\nSubject: Delayed\n"
            'Content-Type: multipart/mixed; boundary="b"\n\n'
            "--b\nContent-Type: text/plain\n\nCould not deliver\n"
            "--b\nContent-Type: message/rfc822\nContent-Transfer-Encoding: base64\n\n"
            "abcde\n--b--\n"
        )

        content = get_suspended_email(make_suspended_email(raw=raw))["content"]

        self.assertIn("Could not deliver", content)

    def test_styles_stay_when_one_of_them_loads_a_file(self):
        raw = (
            "From: alerts@example.com\nSubject: Styled\n"
            "Auto-Submitted: auto-generated\n"
            "Content-Type: text/html; charset=utf-8\n\n"
            '<p style="padding:8px;color:rgb(1, 2, 3);'
            "background:url('https://track.example.net/a;b.gif');text-align:center\">x</p>\n"
        )

        content = get_suspended_email(make_suspended_email(raw=raw))["content"]

        for kept in ("padding:8px", "rgb(1, 2, 3)", "text-align:center"):
            self.assertIn(kept, content)
        self.assertNotIn("url(", content)
        self.assertNotIn("track.example.net", content)

    def test_latin1_mail_is_held_without_losing_its_text(self):
        # 8-bit Latin-1 is no longer valid UTF-8 once decoded and re-encoded
        raw = (
            "From: Ren\xe9e <renee@example.com>\nSubject: Caf\xe9\n"
            "Auto-Submitted: auto-generated\n"
            "Content-Type: text/plain; charset=iso-8859-1\n"
            "Content-Transfer-Encoding: 8bit\n\nUn caf\xe9, s'il vous pla\xeet.\n"
        ).encode("latin-1")

        name = make_suspended_email(raw=raw)

        self.assertIn("Un café", get_suspended_email(name)["content"])
        ticket = recover_as_ticket(name)
        self.assertIn("Un café", get_latest_ticket_communication(ticket).content)

    def test_manager_deletes_mail_to_trash_and_it_stays_gone(self):
        manager = make_agent_manager()
        account = make_inbox(email_sync_option="ALL")
        raw = make_raw_mail("alerts@example.com", "Auto-Submitted: auto-generated\n")
        (deleted,) = receive_mail(account, raw)
        first, second, kept = (make_suspended_email() for _ in range(3))
        (ticketed,) = receive_mail(account, make_raw_mail(unique_email("lena")))

        with self.set_user(manager):
            delete_suspended_emails([deleted.name])
            delete_suspended_emails(
                [first, second, deleted.name, ticketed.name, "no-such-email"]
            )

            self.assertEqual(get_suspended_email_names(), [kept])
            with self.assertRaises(frappe.DoesNotExistError):
                get_suspended_email(first)
        statuses = frappe.get_all(
            "Communication",
            {"name": ["in", [first, second, deleted.name]]},
            pluck="email_status",
        )
        self.assertEqual(set(statuses), {"Trash"})
        # another manager may have recovered a mail the list still showed
        ticketed.reload()
        self.assertEqual(ticketed.email_status, "Open")
        # the server sending it again finds it already filed
        (again,) = receive_mail(account, raw)
        self.assertEqual(again.name, deleted.name)
        self.assertEqual(get_suspended_email_names(), [kept])

    def test_manager_recovers_a_mail_as_a_ticket_without_acknowledging_it(self):
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        manager = make_agent_manager()
        sender, other = unique_email("jonas"), unique_email("other")
        name = make_suspended_email(
            sender=f"Jonas <{sender}>",
            subject="Checkout is broken",
            to="undisclosed-recipients:;",
        )

        with patch("frappe.sendmail") as sendmail:
            with self.set_user(manager):
                ticket = frappe.get_doc("HD Ticket", recover_as_ticket(name))
            # mail that was never held is still acknowledged
            make_ticket(raised_by=other)

        mailed = [r for c in sendmail.call_args_list for r in c.kwargs["recipients"]]
        self.assertNotIn(sender, mailed)
        self.assertIn(other, mailed)
        self.assertEqual(ticket.subject, "Checkout is broken")
        self.assertEqual(ticket.raised_by, sender)
        self.assertEqual(ticket.source, "Email")
        self.assertEqual(json.loads(ticket._assign), [manager])
        self.assertIn("91% full", ticket.description)
        email = frappe.get_doc("Communication", name)
        self.assertEqual(
            (email.reference_doctype, email.reference_name), ("HD Ticket", ticket.name)
        )
        self.assertEqual(email.email_status, "Open")
        self.assertEqual(get_suspended_email_names(), [])

    def test_a_recovered_ticket_keeps_the_text_and_files(self):
        ticket = recover_as_ticket(make_suspended_email(raw=ALERT_WITH_FILES))

        communication = get_latest_ticket_communication(ticket)
        self.assertIn("مرحبا", communication.content)
        self.assertNotIn("<script", communication.content)
        files = frappe.get_all(
            "File", {"attached_to_name": communication.name}, pluck="file_name"
        )
        self.assertIn("options.csv", files)

    def test_a_recovered_blocked_reply_joins_its_ticket_and_stays_blocked(self):
        spammer = unique_email("spammer")
        ticket = make_ticket(subject="Order", raised_by=spammer)
        message_id = make_sent_ticket_communication(ticket)
        block(spammer)
        (reply,) = receive_mail(
            make_inbox(), make_raw_mail(spammer, f"In-Reply-To: <{message_id}>\n")
        )

        self.assertEqual(recover_as_ticket(reply.name), ticket.name)
        # joining a ticket leaves who works it alone
        self.assertFalse(frappe.db.get_value("HD Ticket", ticket.name, "_assign"))
        self.assertEqual(get_latest_ticket_communication(ticket.name).name, reply.name)
        self.assertTrue(is_blocked(spammer))

    def test_recovered_mail_does_not_return_when_the_server_sends_it_again(self):
        account = make_inbox(email_sync_option="ALL")
        raw = make_raw_mail("alerts@example.com", "Auto-Submitted: auto-generated\n")
        (held,) = receive_mail(account, raw)

        ticket = recover_as_ticket(held.name)

        (again,) = receive_mail(account, raw)
        self.assertEqual(again.reference_name, ticket)
        self.assertEqual(get_suspended_email_names(), [])
        with self.assertRaises(frappe.DoesNotExistError):
            recover_as_ticket(held.name)

    def test_manager_recovers_several_and_the_rest_stay_held(self):
        manager = make_agent_manager()
        first, second = (
            make_suspended_email(subject=subject)
            for subject in ("Disk almost full", "Backup failed")
        )
        stuck = make_suspended_email(
            raw="Auto-Submitted: auto-generated\nSubject: no sender\n\nhi"
        )

        self.assertEqual(
            get_suspended_email_names([["held_as", "=", "Blocked sender"]]), []
        )
        with self.set_user(manager):
            tickets = recover_suspended_emails([first, stuck, second, "no-such-email"])

        self.assertCountEqual(tickets, [first, second])
        self.assertEqual(len(set(tickets.values())), 2)
        self.assertEqual(get_suspended_email_names(), [stuck])

    def test_manager_blocks_and_unblocks_the_sender_of_held_mail(self):
        manager = make_agent_manager()
        sender, other = unique_email("spam"), unique_email("other")
        first = make_suspended_email(sender=f"Spam <{sender}>")
        second = make_suspended_email(sender=sender)
        untouched = make_suspended_email(sender=other)

        with self.set_user(manager):
            self.assertEqual(block(f" {sender.upper()}"), sender)
            self.assertEqual(block(sender), sender)

        self.assertTrue(get_suspended_email(second)["blocked"])
        self.assertFalse(get_suspended_email(untouched)["blocked"])
        self.assertEqual(
            frappe.db.get_value("Email Rule", {"email_id": sender}, "is_spam"), 1
        )
        self.assertCountEqual(get_suspended_email_names(), [first, second, untouched])

        with self.set_user(manager):
            unblock(sender)
            # a second manager may have got there first
            unblock(sender)
        self.assertFalse(is_blocked(sender))

    def test_manager_marks_a_ticket_as_spam_and_its_mail_is_held_again(self):
        manager = make_agent_manager()
        sender = unique_email("lena")
        (email,) = receive_mail(make_inbox(), make_raw_mail(sender))
        ticket = email.reference_name

        with self.set_user(manager):
            mark_ticket_as_spam(ticket)

        self.assertFalse(frappe.db.exists("HD Ticket", ticket))
        self.assertEqual(get_suspended_email_names(), [email.name])
        # spam is not a block: the sender's next mail still opens a ticket
        self.assertFalse(is_blocked(sender))
        self.assertEqual(
            get_suspended_email(email.name)["hold_title"], "Marked as spam"
        )
        self.assert_held_only_as("Marked as spam", email.name)

        # a block outranks the mark
        block(sender)
        self.assert_held_only_as("Blocked sender", email.name)

        recovered = recover_as_ticket(email.name)
        self.assertTrue(frappe.db.exists("HD Ticket", recovered))
        self.assertFalse(
            frappe.db.get_value("Communication", email.name, "delivery_status")
        )

    def assert_held_only_as(self, held_as: str, name: str) -> None:
        for option in ("Blocked sender", "Marked as spam", "Automated mail"):
            names = get_suspended_email_names([["held_as", "=", option]])
            self.assertEqual(names, [name] if option == held_as else [], option)

    def test_marking_a_ticket_as_spam_can_block_its_sender(self):
        sender = unique_email("lena")
        (email,) = receive_mail(make_inbox(), make_raw_mail(sender))

        mark_ticket_as_spam(email.reference_name, block_sender=True)

        self.assertTrue(is_blocked(sender))
        self.assertEqual(get_suspended_email_names(), [email.name])

    def test_a_manager_cannot_mark_a_ticket_they_have_no_access_to(self):
        manager = make_agent_manager()
        (email,) = receive_mail(make_inbox(), make_raw_mail(unique_email("lena")))
        restricted = {
            "restrict_tickets_by_agent_group": 1,
            "do_not_restrict_tickets_without_an_agent_group": 0,
        }

        with self.change_settings("HD Settings", restricted), self.set_user(manager):
            with self.assertRaises(frappe.PermissionError):
                mark_ticket_as_spam(email.reference_name)

        self.assertTrue(frappe.db.exists("HD Ticket", email.reference_name))

    def test_a_ticket_with_a_reply_holds_only_the_mail_it_received(self):
        account, sender = make_inbox(), unique_email("lena")
        (email,) = receive_mail(account, make_raw_mail(sender))
        ticket = frappe.get_doc("HD Ticket", email.reference_name)
        message_id = make_sent_ticket_communication(ticket)

        # frappe's own cleanup is a job that runs later, so it must not be relied on
        with patch("frappe.model.delete_doc.delete_dynamic_links"):
            mark_ticket_as_spam(ticket.name)

        self.assertFalse(frappe.db.exists("HD Ticket", ticket.name))
        self.assertEqual(get_suspended_email_names(), [email.name])
        reply = frappe.db.get_value(
            "Communication",
            {"message_id": message_id},
            ["email_status", "reference_name"],
            as_dict=True,
        )
        self.assertNotEqual(reply.email_status, "Spam")
        self.assertIsNone(reply.reference_name)
        # an answer to that reply opens a ticket, and is not filed out of sight
        answer = make_raw_mail(sender, f"In-Reply-To: <{message_id}>\n")
        (answered,) = receive_mail(account, answer)
        self.assertEqual(answered.reference_doctype, "HD Ticket")

    def test_a_ticket_without_received_mail_cannot_be_marked_as_spam(self):
        sender = unique_email("lena")
        ticket = make_ticket(raised_by=sender).name
        # written on the portal, so no inbox received it
        add_message(ticket, "Received", sender)

        with self.assertRaises(frappe.ValidationError):
            mark_ticket_as_spam(ticket)
        self.assertTrue(frappe.db.exists("HD Ticket", ticket))

    def test_only_inboxes_that_open_tickets_are_read_as_frappe_reads_them(self):
        by_folder = make_inbox()
        by_account = make_inbox(use_imap=0, append_to="HD Ticket", imap_folder=[])
        # Append To is hidden on an IMAP account; only its folders count
        stale = make_inbox(
            append_to="HD Ticket", imap_folder=[{"folder_name": "INBOX"}]
        )

        accounts = get_helpdesk_inboxes()

        self.assertIn(by_folder, accounts)
        self.assertIn(by_account, accounts)
        self.assertNotIn(stale, accounts)

    def test_no_address_has_nothing_to_block(self):
        for address in ("", "   "):
            with self.assertRaises(frappe.ValidationError):
                block(address)

    def test_managers_keep_the_blocked_list_and_agents_cannot(self):
        agent = create_agent(unique_email("agent")).name
        manager = make_agent_manager()
        address = unique_email("spam")

        with self.set_user(manager):
            self.assertEqual(block(f"  {address.upper()} "), address)
            self.assertIn(address, get_blocked_senders())
            with self.assertRaises(frappe.ValidationError):
                block("@example.com")
            unblock(address)
            self.assertNotIn(address, get_blocked_senders())
        with self.set_user(agent):
            for call in (
                get_blocked_senders,
                lambda: block(address),
                lambda: unblock(address),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()

    def test_contact_info_says_whether_the_contact_is_blocked(self):
        address = unique_email("contact")
        contact = frappe.get_doc({"doctype": "Contact", "first_name": "Blocked"})
        contact.append("email_ids", {"email_id": address, "is_primary": 1})
        contact.insert()

        self.assertFalse(get_contact_info(contact.name)["blocked"])
        block(address)
        self.assertTrue(get_contact_info(contact.name)["blocked"])
        unblock(address)
        self.assertFalse(get_contact_info(contact.name)["blocked"])

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api.suspended_email import (
    add_blocked_sender,
    block_senders,
    delete_suspended_emails,
    download_attachment,
    get_blocked_senders,
    get_suspended_email,
    get_suspended_emails,
    recover_suspended_email,
    recover_suspended_emails,
    remove_blocked_sender,
    unblock_sender,
)
from helpdesk.overrides.email_account import is_blocked
from helpdesk.patches.hold_parked_mail_as_spam import execute as hold_parked_mail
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
    make_raw_mail,
    make_sent_ticket_communication,
    make_suspended_email,
    make_ticket,
    receive_mail,
    unique_email,
    unique_name,
)

# the attachment is a CSV: saving a file reads a PDF, and a stub PDF would fail
ALERT_WITH_FILES = """\
From: =?utf-8?q?F=C3=A1tima_Zahra?= <fatima@example.com>
To: "Doe, Jane" <jane@example.com>, support@example.com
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


def make_unhandled_email(reason: str, raw: str, email_account: str) -> str:
    """A mail parked by the framework, as Helpdesk did before suspended emails."""
    email = frappe.get_doc(
        {
            "doctype": "Unhandled Email",
            "reason": reason,
            "raw": raw,
            "email_account": email_account,
        }
    )
    return email.insert(ignore_permissions=True).name


class TestSuspendedEmail(IntegrationTestCase):
    def setUp(self):
        frappe.db.delete("Communication", {"held_as": ["is", "set"]})
        frappe.db.delete("Unhandled Email")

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
                emails = get_suspended_email_list()
                self.assertEqual([row.name for row in emails["data"]], [bounce, alert])
                self.assertEqual(emails["total_count"], 2)

        newest = emails["data"][0]
        self.assertEqual(newest.sender_full_name, "Mail Delivery Subsystem")
        self.assertEqual(newest.subject, "Undelivered Mail Returned to Sender")
        self.assertEqual(newest.held_as, "Delivery failure")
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

        self.assertEqual(get_suspended_email_names({"sender": "mail sys"}), [bounce])
        self.assertEqual(
            get_suspended_email_names({"sender": "billing@pay"}), [invoice]
        )
        self.assertEqual(get_suspended_email_names({"sender": "Paylane"}), [invoice])
        self.assertEqual(get_suspended_email_names({"subject": "invoice"}), [invoice])
        self.assertEqual(
            get_suspended_email_names({"held_as": "Automated mail"}), [alert, invoice]
        )
        self.assertEqual(get_suspended_email_names({"subject": "nothing like it"}), [])
        # wildcards in a filter are typed text, not patterns
        self.assertEqual(get_suspended_email_names({"subject": "%"}), [])
        self.assertEqual(get_suspended_email_names({"sender": "_"}), [])
        first_page = get_suspended_email_list(page_length=2)
        self.assertEqual([row.name for row in first_page["data"]], [alert, bounce])
        self.assertEqual(first_page["total_count"], 3)
        oldest = get_suspended_emails(order="asc", start=1, page_length=1)
        self.assertEqual([row.name for row in oldest["data"]], [bounce])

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
                "held_as": "Automated mail",
                "subject": "Another app's spam",
            }
        ).insert(ignore_permissions=True)

        self.assertEqual(get_suspended_email_names(), [])

    def test_customers_cannot_reach_held_mail(self):
        customer = create_user(unique_email("customer")).name
        name = make_suspended_email()

        with self.set_user(customer):
            for call in (
                get_suspended_email_list,
                lambda: get_suspended_email(name),
                lambda: download_attachment(name, "any-file"),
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
            lambda: recover_suspended_email(name),
            lambda: recover_suspended_emails([name]),
            lambda: block_senders([name]),
            lambda: unblock_sender(name),
            get_blocked_senders,
        )

    def test_opening_a_mail_returns_its_safe_content_and_files(self):
        with self.freeze_time("2026-12-02 10:00:00"):
            name = make_suspended_email(raw=ALERT_WITH_FILES)

        email = get_suspended_email(name)

        self.assertEqual(email["subject"], "Café order")
        self.assertEqual(email["sender"], "fatima@example.com")
        self.assertEqual(email["sender_full_name"], "Fátima Zahra")
        self.assertEqual(
            email["to"],
            [
                {"name": "Doe, Jane", "email": "jane@example.com"},
                {"name": "", "email": "support@example.com"},
            ],
        )
        self.assertEqual(str(email["creation"]), "2026-12-02 10:00:00")
        self.assertEqual(email["hold_title"], "Held as automated mail")
        self.assertIn("مرحبا", email["content"])
        for unsafe in ("<script", "onerror", "onclick", "steal()", "alert(1)"):
            self.assertNotIn(unsafe, email["content"])
        self.assertIn('src="data:image/png;base64,iVBORw0KGgo="', email["content"])
        (file,) = email["attachments"]
        self.assertEqual(file["file_name"], "options.csv")
        self.assertIsNone(email["customer"])
        self.assertFalse(email["blocked"])

    def test_agents_download_a_held_mails_files_and_only_its_files(self):
        agent = create_agent(unique_email("agent")).name
        name = make_suspended_email(raw=ALERT_WITH_FILES)
        other = make_suspended_email(raw=ALERT_WITH_FILES)
        (csv,) = [
            f
            for f in get_suspended_email(name)["attachments"]
            if f["file_name"] == "options.csv"
        ]
        other_csv = get_suspended_email(other)["attachments"][0]["name"]

        with self.set_user(agent):
            download_attachment(name, csv["name"])
            response = frappe.local.response
            self.assertEqual(response.type, "download")
            self.assertEqual(response.filename, "options.csv")
            self.assertEqual(response.filecontent, "a,b")
            with self.assertRaises(frappe.DoesNotExistError):
                download_attachment(name, other_csv)

        delete_suspended_emails([name])
        with self.assertRaises(frappe.DoesNotExistError):
            download_attachment(name, csv["name"])
        customer = create_user(unique_email("customer")).name
        with self.set_user(customer), self.assertRaises(frappe.PermissionError):
            download_attachment(other, other_csv)

    def test_opening_a_mail_loads_nothing_from_the_sender(self):
        raw = (
            "From: Promo <promo@example.com>\nSubject: Deals\n"
            "Auto-Submitted: auto-generated\n"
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
            raw=(
                "From: mailer-daemon@example.com\nReturn-Path: <>\nSubject: Failed\n\n"
                "<b>550</b> rejected\n\n> On Monday we wrote"
            )
        )

        email = get_suspended_email(name)

        self.assertEqual(email["hold_title"], "Held as a delivery failure")
        self.assertIn("&lt;b&gt;550&lt;/b&gt; rejected", email["content"])
        self.assertIn("On Monday we wrote", email["content"])
        self.assertIn("pre-wrap", email["content"])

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
        ticket = recover_suspended_email(name)
        self.assertIn("Un café", get_latest_ticket_communication(ticket).content)

    def test_a_known_contact_shows_their_customer(self):
        address = unique_email("held")
        contact = create_contact(unique_name("Held"), address, user=False)
        customer = create_customer(
            unique_name("Brightfield"),
            contacts=[{"contact_name": contact["contact"]}],
        )
        name = make_suspended_email(sender=f"Jonas <{address}>")

        self.assertEqual(get_suspended_email(name)["customer"], customer.customer_name)

    def test_manager_deletes_mail_to_trash_and_it_stays_gone(self):
        manager = make_agent_manager()
        account = make_inbox(email_sync_option="ALL")
        raw = make_raw_mail("alerts@example.com", "Auto-Submitted: auto-generated\n")
        (deleted,) = receive_mail(account, raw)
        first, second, kept = (make_suspended_email() for _ in range(3))

        with self.set_user(manager):
            delete_suspended_emails([deleted.name])
            delete_suspended_emails([first, second, deleted.name, "no-such-email"])

            self.assertEqual(get_suspended_email_names(), [kept])
            with self.assertRaises(frappe.DoesNotExistError):
                get_suspended_email(first)
        statuses = frappe.get_all(
            "Communication",
            {"name": ["in", [first, second, deleted.name]]},
            pluck="email_status",
        )
        self.assertEqual(set(statuses), {"Trash"})
        # the server sending it again finds it already filed
        (again,) = receive_mail(account, raw)
        self.assertEqual(again.name, deleted.name)
        self.assertEqual(get_suspended_email_names(), [kept])

    def test_manager_recovers_a_mail_as_a_ticket_without_acknowledging_it(self):
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        manager = make_agent_manager()
        sender, other = unique_email("jonas"), unique_email("other")
        name = make_suspended_email(
            sender=f"Jonas <{sender}>", subject="Checkout is broken"
        )

        with patch("frappe.sendmail") as sendmail:
            with self.set_user(manager):
                ticket = frappe.get_doc("HD Ticket", recover_suspended_email(name))
            # mail that was never held is still acknowledged
            make_ticket(raised_by=other)

        mailed = [r for c in sendmail.call_args_list for r in c.kwargs["recipients"]]
        self.assertNotIn(sender, mailed)
        self.assertIn(other, mailed)
        self.assertEqual(ticket.subject, "Checkout is broken")
        self.assertEqual(ticket.raised_by, sender)
        self.assertEqual(ticket.source, "Email")
        self.assertIn("91% full", ticket.description)
        email = frappe.get_doc("Communication", name)
        self.assertEqual(
            (email.reference_doctype, email.reference_name), ("HD Ticket", ticket.name)
        )
        self.assertEqual(email.email_status, "Open")
        self.assertFalse(email.held_as)
        self.assertEqual(get_suspended_email_names(), [])

    def test_a_recovered_ticket_keeps_the_text_and_files(self):
        ticket = recover_suspended_email(make_suspended_email(raw=ALERT_WITH_FILES))

        communication = get_latest_ticket_communication(ticket)
        self.assertIn("مرحبا", communication.content)
        self.assertNotIn("<script", communication.content)
        files = frappe.get_all(
            "File", {"attached_to_name": communication.name}, pluck="file_name"
        )
        self.assertIn("options.csv", files)

    def test_a_recovered_blocked_reply_joins_its_ticket(self):
        spammer = unique_email("spammer")
        ticket = make_ticket(subject="Order", raised_by=spammer)
        message_id = make_sent_ticket_communication(ticket)
        make_blocked_sender(spammer)
        (reply,) = receive_mail(
            make_inbox(), make_raw_mail(spammer, f"In-Reply-To: <{message_id}>\n")
        )

        self.assertEqual(recover_suspended_email(reply.name), ticket.name)
        self.assertEqual(get_latest_ticket_communication(ticket.name).name, reply.name)

    def test_recovered_mail_does_not_return_when_the_server_sends_it_again(self):
        account = make_inbox(email_sync_option="ALL")
        raw = make_raw_mail("alerts@example.com", "Auto-Submitted: auto-generated\n")
        (held,) = receive_mail(account, raw)

        ticket = recover_suspended_email(held.name)

        (again,) = receive_mail(account, raw)
        self.assertEqual(again.reference_name, ticket)
        self.assertEqual(get_suspended_email_names(), [])
        with self.assertRaises(frappe.DoesNotExistError):
            recover_suspended_email(held.name)

    def test_manager_recovers_several_and_the_rest_stay_held(self):
        manager = make_agent_manager()
        first, second = (
            make_suspended_email(subject=subject)
            for subject in ("Disk almost full", "Backup failed")
        )
        stuck = make_suspended_email(
            raw="Auto-Submitted: auto-generated\nSubject: no sender\n\nhi"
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
            self.assertEqual(block_senders([first, second]), [sender])
            self.assertEqual(block_senders([first]), [sender])

        self.assertTrue(get_suspended_email(second)["blocked"])
        self.assertFalse(get_suspended_email(untouched)["blocked"])
        self.assertEqual(
            frappe.db.get_value("Email Rule", {"email_id": sender}, "is_spam"), 1
        )
        self.assertCountEqual(get_suspended_email_names(), [first, second, untouched])

        with self.set_user(manager):
            self.assertEqual(unblock_sender(first), sender)
            # a second manager may have got there first
            self.assertEqual(unblock_sender(first), sender)
        self.assertFalse(is_blocked(sender))

    def test_mail_with_no_sender_has_nothing_to_block(self):
        name = make_suspended_email(
            raw="Auto-Submitted: auto-generated\nSubject: x\n\nhi"
        )

        with self.assertRaises(frappe.ValidationError):
            block_senders([name])

    def test_managers_keep_the_blocked_list_and_agents_cannot(self):
        agent = create_agent(unique_email("agent")).name
        manager = make_agent_manager()
        address = unique_email("spam")

        with self.set_user(manager):
            self.assertEqual(add_blocked_sender(f"  {address.upper()} "), address)
            self.assertIn(address, get_blocked_senders())
            with self.assertRaises(frappe.ValidationError):
                add_blocked_sender("@example.com")
            with self.assertRaises(frappe.ValidationError):
                add_blocked_sender("   ")
            remove_blocked_sender(address)
            self.assertNotIn(address, get_blocked_senders())
        with self.set_user(agent):
            for call in (
                get_blocked_senders,
                lambda: add_blocked_sender(address),
                lambda: remove_blocked_sender(address),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()

    def test_mail_parked_before_the_upgrade_is_held_as_spam(self):
        account = make_inbox()
        with self.freeze_time("2026-12-01 10:00:00"):
            bounce = make_unhandled_email(
                "null return-path",
                "From: Mail System <MAILER-DAEMON@example.com>\nReturn-Path: <>\n"
                "Subject: Undelivered Mail\n\nreturned\n",
                account,
            )
        make_unhandled_email(
            "Auto-Submitted: auto-generated",
            "From: a@example.com\nAuto-Submitted: auto-generated\n\nhi\n",
            account,
        )
        failure = make_unhandled_email(
            "Traceback (most recent call last): ...", "?", account
        )
        unreadable = make_unhandled_email(
            "X-Auto-Generated", "From: b@example.com\n\nhi\n", account
        )

        hold_parked_mail()

        self.assertCountEqual(
            frappe.get_all("Unhandled Email", pluck="name"), [failure, unreadable]
        )
        self.assertFalse(frappe.db.exists("Unhandled Email", bounce))
        newest_last = get_suspended_email_list()["data"][::-1]
        self.assertEqual(len(newest_last), 2)
        moved = newest_last[0]
        self.assertEqual(moved.sender, "mailer-daemon@example.com")
        self.assertEqual(moved.held_as, "Delivery failure")
        self.assertEqual(str(moved.creation), "2026-12-01 10:00:00")
        self.assertIn("returned", get_suspended_email(moved.name)["content"])

        # a retried patch changes nothing
        hold_parked_mail()
        self.assertCountEqual(
            frappe.get_all("Unhandled Email", pluck="name"), [failure, unreadable]
        )
        self.assertEqual(len(get_suspended_email_list()["data"]), 2)

    def test_parked_mail_already_held_keeps_its_arrival_time(self):
        account = make_inbox()
        raw = make_raw_mail("a@example.com", "Auto-Submitted: auto-generated\n")
        with self.freeze_time("2026-12-05 10:00:00"):
            held = make_suspended_email(raw=raw, email_account=account)
        with self.freeze_time("2026-12-01 10:00:00"):
            parked = make_unhandled_email(
                "Auto-Submitted: auto-generated", raw, account
            )

        hold_parked_mail()

        self.assertFalse(frappe.db.exists("Unhandled Email", parked))
        self.assertEqual(get_suspended_email_names(), [held])
        self.assertEqual(
            str(frappe.db.get_value("Communication", held, "creation")),
            "2026-12-05 10:00:00",
        )

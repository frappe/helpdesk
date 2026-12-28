import time

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase

from helpdesk.ai.ticket_input import (
    AGENT_EMAIL,
    COMMENT,
    CUSTOMER_EMAIL,
    LIMIT,
    build_ticket_text,
    load_ticket,
    restore,
    ticket_as_text,
)
from helpdesk.test_utils import (
    add_comment,
    add_message,
    create_agent,
    create_contact,
    make_ticket,
    ticket_text_entry,
    unique_email,
)

HEADER = {
    "subject": "Invoice ORD_1042 is wrong",
    "status": "Open",
    "priority": "High",
    "ticket_type": "Billing",
    "team": "Billing",
    "assignees": ["Priya Raman"],
    "opened_on": "2025-12-05",
    "customer": "John Carter",
    "company": "Acme Corp",
    "language": "Deutsch",
    "phones": ["+1 415 555 0100"],
}


class TestTicketTextSteps(UnitTestCase):
    def test_header_has_ticket_fields_and_language(self):
        text, mapping = build_ticket_text(HEADER, [])
        self.assertIn("Subject: Invoice ORD_1042 is wrong", text)
        self.assertIn("Priority: High", text)
        self.assertIn("Assignee: ⟦AGENT_1⟧", text)
        self.assertIn("Opened on: Dec 5, 2025", text)
        self.assertIn("Customer: ⟦CUSTOMER⟧", text)
        self.assertIn("Organisation: ⟦COMPANY⟧", text)
        self.assertTrue(text.split("\n\n")[0].endswith("Write in: Deutsch"))
        self.assertNotIn("rating", text)
        self.assertNotIn("555", text)
        self.assertEqual(mapping["⟦CUSTOMER⟧"], "John Carter")

    def test_resolved_header_has_rating_and_feedback(self):
        header = HEADER | {
            "rating": 0.8,
            "feedback": "Quick reply",
            "feedback_text": "<p>Thanks a lot</p>",
        }
        text, _ = build_ticket_text(header, [])
        self.assertIn("Customer rating: 4/5", text)
        self.assertIn("Customer feedback: Quick reply", text)
        self.assertIn("Customer feedback text: Thanks a lot", text)

    def test_entries_are_marked_by_kind_author_and_date(self):
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(html="Help"),
                ticket_text_entry(
                    AGENT_EMAIL, "On it", "Priya Raman", date="2025-12-06 09:00:00"
                ),
                ticket_text_entry(COMMENT, "Check the refund", "Sam Lee"),
            ],
        )
        self.assertIn("[Customer email · ⟦CUSTOMER⟧ · Dec 5]\nHelp", text)
        self.assertIn("[Agent email · ⟦AGENT_1⟧ · Dec 6]\nOn it", text)
        self.assertIn("[Internal comment · ⟦AGENT_2⟧ · Dec 5]\nCheck the refund", text)

    def test_html_becomes_text_and_images_a_tag(self):
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(
                    html='<p>Order ORD_12 *late*</p><img src="data:image/png;base64,AAA">'
                    + "<ul><li>one</li></ul>",
                    attachments=["invoice.pdf", "log.txt"],
                )
            ],
        )
        self.assertIn("Order ORD_12 *late*", text)
        self.assertIn("[image]", text)
        self.assertNotIn("base64", text)
        self.assertIn("* one", text)
        self.assertIn("Attachments: invoice.pdf, log.txt", text)

    def test_quoted_older_emails_are_cut(self):
        gmail = (
            "<div>New question</div><div class=gmail_quote><div>On Mon, Dec 5, 2025"
            " at 10:00 AM Support &lt;s@example.com&gt; wrote:<br></div>"
            "<blockquote>OLD gmail text</blockquote></div>"
        )
        outlook = (
            "<p>Still broken</p><div><b>From:</b> Support<br><b>Sent:</b> Monday<br>"
            "<b>Subject:</b> Re: x</div><p>OLD outlook text</p>"
        )
        plain = "Plain reply\n\n> OLD plain text"
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(html=gmail),
                ticket_text_entry(html=outlook),
                ticket_text_entry(html=plain),
            ],
        )
        for kept in ("New question", "Still broken", "Plain reply"):
            self.assertIn(kept, text)
        self.assertNotIn("OLD", text)

    def test_signatures_are_removed(self):
        saved = "<p>Priya Raman<br>Support Lead, Acme</p>"
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(
                    html="<p>Fixed it.</p><p>Priya Raman<br>Support Lead, Acme</p>",
                    kind=AGENT_EMAIL,
                    author="Priya Raman",
                    signature=saved,
                ),
                ticket_text_entry(html="Thanks\n\n-- \nJohn\nCEO, Acme"),
            ],
        )
        self.assertIn("Fixed it.", text)
        self.assertIn("Thanks", text)
        self.assertNotIn("Support Lead", text)
        self.assertNotIn("CEO", text)

    def test_comments_keep_quotes_and_dashes(self):
        text, _ = build_ticket_text(
            HEADER,
            [ticket_text_entry(COMMENT, "> customer said this\n--\nnote", "Sam Lee")],
        )
        self.assertIn("> customer said this\n--\nnote", text)

    def test_auto_replies_bounces_and_empty_are_dropped(self):
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(
                    html="Away until Monday", subject="Automatic reply: Invoice"
                ),
                ticket_text_entry(html="Away", subject="Out of Office: Invoice"),
                ticket_text_entry(
                    html="Could not deliver", author="MAILER-DAEMON@example.com"
                ),
                ticket_text_entry(html="Bounced", subject="Undeliverable: Invoice"),
                ticket_text_entry(html="<p> </p>"),
                ticket_text_entry(html="Real reply"),
                ticket_text_entry(html="", attachments=["screenshot.png"]),
            ],
        )
        self.assertEqual(text.count("[Customer email"), 2)
        self.assertNotIn("Away", text)
        self.assertNotIn("deliver", text)
        self.assertIn("Attachments: screenshot.png", text)

    def test_secrets_are_removed_and_never_restored(self):
        body = "\n".join(
            [
                "password: hunter2",
                "My password is wrong",
                "api_key=abcd1234",
                "Authorization: Bearer abc.def.ghi",
                "key sk_live_51Habcdefghijklmn",
                "card 4111 1111 1111 1111",
                "order 1234567890123",
                "token 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
                "id 123e4567-e89b-12d3-a456-426614174000",
                "see https://app.example.com/reset?code=XYZ123&u=1#frag",
                "log in at https://admin:pw4hunter@acme.com/login",
                "My password is wrong. The token is expired. The password is"
                + " incorrect, please help.",
                "Password:",
                "",
                "The printer still jams",
            ]
        )
        text, mapping = build_ticket_text(HEADER, [ticket_text_entry(html=body)])
        for secret in (
            "hunter2",
            "abcd1234",
            "abc.def",
            "sk_live",
            "4111",
            "9f86d0",
            "XYZ123",
            "pw4hunter",
        ):
            self.assertNotIn(secret, text)
        self.assertIn("password: [removed]", text)
        self.assertIn(
            "My password is wrong. The token is expired. The password is"
            " incorrect, please help.",
            text,
        )
        self.assertIn("Password:\n\nThe printer still jams", text)
        self.assertIn("order 1234567890123", text)
        self.assertIn("123e4567-e89b-12d3-a456-426614174000", text)
        self.assertIn("see https://app.example.com/reset\n", text)
        self.assertNotIn("hunter2", restore(text, mapping))
        self.assertNotIn("pw4hunter", restore(text, mapping))

    def test_secrets_in_bold_or_a_table_are_removed(self):
        html = (
            "<p><strong>Password:</strong> Hunter2pass</p>"
            "<p><b>API key</b>: abc123def456</p>"
            "<table><tr><td>Password</td><td>Tbl9secret</td></tr></table>"
            "<table><tr><td><p class=MsoNormal>Password<o:p></o:p></p></td>"
            "<td><p class=MsoNormal>Mso9secret<o:p></o:p></p></td></tr>"
            "<tr><td><div>API key</div></td><td><div>Div9secret</div></td></tr>"
            "<tr><td>PIN<br></td><td>Br9secret<br></td></tr></table>"
            "<p>Password:&nbsp;hunter2</p><p>My password&nbsp;is&nbsp;Nbsp2pass</p>"
            "<p>Open \"https://x.com/cb?code=SplxlOBeZQ\" or 'https://x.com/r?key=Q1w2e3'</p>"
        )
        text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=html)])
        for secret in (
            "Hunter2pass",
            "abc123def456",
            "Tbl9secret",
            "Mso9secret",
            "Div9secret",
            "Br9secret",
            "hunter2",
            "Nbsp2pass",
            "SplxlOBeZQ",
            "Q1w2e3",
        ):
            self.assertNotIn(secret, text)
        self.assertIn("API key: [removed]", text)

    def test_inline_tags_inside_a_value_do_not_split_it(self):
        for html, cleaned in (
            ("<p>My card is <b>4111</b> 1111 1111 1111</p>", "My card is [removed]"),
            ("<div>key sk_live_51Habc<wbr>DEFghijklmnop12</div>", "key [removed]"),
            ("<p>Password: hun<b>ter2</b></p>", "Password: [removed]"),
            (
                "<p><span>Pass</span><span>word</span>: hunter2</p>",
                "Password: [removed]",
            ),
            (
                "<p>My PIN is <span class=SpellE>x7k</span>92Q</p>",
                "My PIN is [removed]",
            ),
            ("<span>jane.doe</span>@example.com", "⟦EMAIL_1⟧"),
            ("<p>Password: hun<tt>ter2</tt></p>", "Password: [removed]"),
            ("<p>Password: hun<!-- x -->ter2</p>", "Password: [removed]"),
            ("<p>card 4111 1111 <strike>1111</strike> 1111</p>", "card [removed]"),
        ):
            text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=html)])
            self.assertTrue(text.endswith(f"\n{cleaned}"), html)

    def test_long_crafted_input_is_cleaned_fast(self):
        for body in (
            "https://" * 10_000,
            "-----BEGIN RSA PRIVATE KEY-----" * 2_000,
            "eyJ-" * 20_000,
            "://" + "a" * 60_000,
            " " * 40_000 + "x",
            "<pre>a" + " " * 20_000 + "b</pre>",
            "<a" * 20_000,
            "![" * 20_000,
            "<img<td" * 10_000,
            "(212) " * 10_000,
            "+1 212 555 " * 6000,
        ):
            start = time.perf_counter()
            build_ticket_text(HEADER, [ticket_text_entry(html=body)])
            self.assertLess(time.perf_counter() - start, 1, body[:20])

    def test_people_details_become_placeholders(self):
        text, mapping = build_ticket_text(
            HEADER | {"region": "US"},
            [
                ticket_text_entry(
                    html="Hi Priya, call me on +1 415 555 0100 or (212) 555-0199, mail"
                    + " john.carter@acme.com or JOHN.CARTER@acme.com. Acme Corp pays. John",
                    author="john@other.com",
                )
            ],
        )
        self.assertIn("Hi ⟦AGENT_1⟧", text)
        self.assertIn("⟦PHONE_1⟧ or ⟦PHONE_2⟧", text)
        self.assertIn("mail ⟦EMAIL_2⟧ or ⟦EMAIL_2⟧", text)
        self.assertIn("⟦COMPANY⟧ pays. ⟦CUSTOMER⟧", text)
        self.assertIn("[Customer email · ⟦EMAIL_1⟧", text)
        self.assertEqual(mapping["⟦EMAIL_1⟧"], "john@other.com")
        self.assertEqual(mapping["⟦PHONE_1⟧"], "+1 415 555 0100")
        self.assertEqual(mapping["⟦COMPANY⟧"], "Acme Corp")
        self.assertNotIn("Carter", text)

    def test_local_phone_needs_the_site_region(self):
        body = "Call 98765 43210 or +91 98765 43210"
        text, mapping = build_ticket_text(
            HEADER | {"region": "IN"}, [ticket_text_entry(html=body)]
        )
        self.assertIn("Call ⟦PHONE_1⟧ or ⟦PHONE_1⟧", text)
        self.assertEqual(mapping["⟦PHONE_1⟧"], "98765 43210")
        text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=body)])
        self.assertIn("Call 98765 43210 or ⟦PHONE_1⟧", text)

    def test_one_phone_number_keeps_one_label_in_every_format(self):
        header = HEADER | {"region": "IN", "phones": ["+91 98765 43210"]}
        body = "Call +91 98765 43210 or 098765 43210 or 98765-43210"
        text, mapping = build_ticket_text(header, [ticket_text_entry(html=body)])
        self.assertIn("Call ⟦PHONE_1⟧ or ⟦PHONE_1⟧ or ⟦PHONE_1⟧", text)
        self.assertNotIn("⟦PHONE_2⟧", mapping)

    def test_order_number_like_a_phone_is_kept(self):
        body = "Order 1234567890, ORD4155550100 and 2024-0012-3456 are late"
        text, _ = build_ticket_text(
            HEADER | {"region": "US"}, [ticket_text_entry(html=body)]
        )
        self.assertIn(body, text)

    def test_gmail_and_outlook_html_quotes_are_cut(self):
        gmail = (
            '<div dir="ltr">Any update?</div><br><div class="gmail_quote gmail_quote_container">'
            '<div dir="ltr" class="gmail_attr">On Tue, Dec 6, 2025 at 9:00 AM Support'
            ' &lt;s@example.com&gt; wrote:<br></div><blockquote class="gmail_quote">'
            "OLD gmail reply</blockquote></div>"
        )
        outlook = (
            "<div>Refund received, thanks.</div><div id=appendonsend></div><hr>"
            "<div id=divRplyFwdMsg><font><b>From:</b> Support &lt;s@example.com&gt;<br>"
            "<b>Sent:</b> Tuesday</font></div><div>OLD outlook reply</div>"
        )
        apple = (
            "<div>Works now</div><blockquote type=cite><div>OLD apple reply</div>"
            "</blockquote>"
        )
        text, _ = build_ticket_text(
            HEADER,
            [ticket_text_entry(html=h) for h in (gmail, outlook, apple)],
        )
        for kept in ("Any update?", "Refund received, thanks.", "Works now"):
            self.assertIn(kept, text)
        self.assertNotIn("OLD", text)
        self.assertNotIn("Sent:", text)

    def test_inline_image_url_never_reaches_the_model(self):
        html = '<p>See <img src="https://cdn.example.com/a.png?sig=Img9secret" alt="x"></p>'
        text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=html)])
        self.assertIn("See [image]", text)
        self.assertNotIn("cdn.example.com", text)
        url = "https://app.example.com/dl?sig=Zq81xKp0aa"
        html = f"<p>Link:<a href='{url}'>{url}</a></p>"
        text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=html)])
        self.assertNotIn("Zq81xKp0aa", text)

    def test_shared_first_name_is_left_alone(self):
        header = HEADER | {"assignees": ["John Smith"]}
        text, _ = build_ticket_text(header, [ticket_text_entry(html="John said yes")])
        self.assertIn("John said yes", text)

    def test_ids_amounts_and_dates_are_kept(self):
        body = (
            "Invoice INV-2024-0012-3456 for $1,250.00 on 2025-12-05 at 10:30, ref 4471"
        )
        text, _ = build_ticket_text(HEADER, [ticket_text_entry(html=body)])
        self.assertIn(body, text)


class TestTicketTextTrim(UnitTestCase):
    def test_under_the_limit_keeps_everything(self):
        text, _ = build_ticket_text(
            HEADER,
            [ticket_text_entry(html="a" * 1000), ticket_text_entry(html="b" * 1000)],
        )
        self.assertIn("a" * 1000, text)
        self.assertIn("b" * 1000, text)

    def test_over_the_limit_keeps_header_first_email_and_newest(self):
        entries = [ticket_text_entry(html="FIRST " + "a" * 9000)]
        entries += [
            ticket_text_entry(AGENT_EMAIL, f"MID{i} " + "m" * 9000, "Priya Raman")
            for i in range(10)
        ]
        entries += [ticket_text_entry(html="NEWEST " + "n" * 9000)]
        text, _ = build_ticket_text(HEADER, entries)
        self.assertLessEqual(len(text), LIMIT)
        self.assertTrue(text.startswith("Subject:"))
        self.assertIn("FIRST", text)
        self.assertIn("NEWEST", text)
        self.assertIn("MID9", text)
        self.assertNotIn("MID0", text)
        self.assertIn("older entries left out]", text)
        self.assertLess(text.index("FIRST"), text.index("left out"))
        self.assertLess(text.index("left out"), text.index("MID9"))

    def test_one_entry_bigger_than_the_limit_keeps_its_start(self):
        text, _ = build_ticket_text(
            HEADER, [ticket_text_entry(html="START " + "x" * (LIMIT * 2) + " END")]
        )
        self.assertEqual(len(text), LIMIT)
        self.assertIn("START", text)
        self.assertNotIn("END", text)

    def test_huge_newest_entry_keeps_its_start_after_the_first_ticket_text_entry(self):
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(html="FIRST"),
                ticket_text_entry(AGENT_EMAIL, "OLDER", "Priya Raman"),
                ticket_text_entry(AGENT_EMAIL, "BIG " + "x" * LIMIT, "Priya Raman"),
            ],
        )
        self.assertLessEqual(len(text), LIMIT)
        self.assertIn("FIRST", text)
        self.assertIn("BIG", text)
        self.assertNotIn("OLDER", text)

    def test_huge_first_email_leaves_room_for_the_newest_and_the_note(self):
        text, _ = build_ticket_text(
            HEADER,
            [
                ticket_text_entry(html="FIRST " + "a" * 70_000),
                ticket_text_entry(AGENT_EMAIL, "OLDER " + "o" * 40_000, "Priya Raman"),
                ticket_text_entry(AGENT_EMAIL, "NEWEST reply", "Priya Raman"),
            ],
        )
        self.assertLessEqual(len(text), LIMIT)
        self.assertIn("FIRST", text)
        self.assertIn("[1 older entries left out]", text)
        self.assertTrue(text.endswith("NEWEST reply"))

    def test_long_feedback_text_keeps_the_language_line(self):
        header = HEADER | {"feedback_text": "f" * 70_000}
        text, _ = build_ticket_text(header, [ticket_text_entry(html="Help")])
        self.assertIn("Write in: Deutsch", text)
        self.assertTrue(text.endswith("Help"))
        self.assertLess(len(text), 3_000)


class TestRestore(UnitTestCase):
    def test_restores_loosely_only_this_runs_labels(self):
        _, mapping = build_ticket_text(
            HEADER, [ticket_text_entry(AGENT_EMAIL, "Done", "Priya Raman")]
        )
        summary = (
            "⟦CUSTOMER⟧ from ⟦ company ⟧ asked; ⟦agent_1⟧ and ⟦ AGENT 1 ⟧ replied."
            " ⟦AGENT_7⟧ and ⟦EMAIL_3⟧ helped ⟦CUSTOMER_2⟧."
        )
        self.assertEqual(
            restore(summary, mapping),
            "John Carter from Acme Corp asked; Priya Raman and Priya Raman replied."
            " someone and someone helped the customer.",
        )

    def test_without_a_customer_name_the_label_reads_the_customer(self):
        _, mapping = build_ticket_text(HEADER | {"customer": None}, [])
        self.assertEqual(restore("⟦CUSTOMER⟧ wrote", mapping), "the customer wrote")


class TestTicketAsText(IntegrationTestCase):
    def test_loads_a_resolved_ticket_from_the_database(self):
        customer_email = unique_email("tt-customer")
        create_contact("Dana", customer_email)
        agent = create_agent(unique_email("tt-agent"), "Ravi", "Kumar")
        frappe.db.set_value(
            "User", agent.name, "email_signature", "<p>Ravi Kumar, Support</p>"
        )
        with self.set_user(customer_email):
            ticket = make_ticket(
                "Printer broken", "<p>It jams</p>", raised_by=customer_email
            )
        reply = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Sent",
                "sender": agent.email,
                "user": agent.name,
                "recipients": customer_email,
                "cc": "cc-person@example.com",
                "subject": "Re: Printer broken",
                "content": "<p>Try a reset.</p><p>Ravi Kumar, Support</p>",
                "reference_doctype": "HD Ticket",
                "reference_name": ticket.name,
            }
        ).insert(ignore_permissions=True)
        frappe.get_doc(
            {
                "doctype": "File",
                "file_name": "reset-guide.txt",
                "content": b"steps",
                "attached_to_doctype": "Communication",
                "attached_to_name": reply.name,
            }
        ).insert(ignore_permissions=True)
        add_comment(ticket.name, "<p>Known firmware bug</p>", comment_by=agent.email)
        # an agent replying from the portal: received, but still an agent email
        add_message(ticket.name, "Received", agent.email, "Sent from the portal")
        frappe.db.set_value(
            "HD Ticket",
            ticket.name,
            {
                "status_category": "Resolved",
                "feedback_rating": 0.6,
                "feedback_extra": "ok",
            },
        )

        text, mapping = ticket_as_text(ticket.name)

        self.assertIn("Subject: Printer broken", text)
        self.assertIn("Customer rating: 3/5", text)
        self.assertIn("Write in:", text)
        self.assertIn("[Customer email · ⟦CUSTOMER⟧", text)
        self.assertIn("It jams", text)
        self.assertIn("[Agent email · ⟦AGENT_1⟧", text)
        self.assertIn("Try a reset.\nAttachments: reset-guide.txt", text)
        self.assertIn("[Internal comment · ⟦AGENT_1⟧", text)
        self.assertEqual(text.count("[Agent email · ⟦AGENT_1⟧"), 2)
        self.assertIn("Known firmware bug", text)
        self.assertNotIn(", Support", text)
        self.assertNotIn("cc-person", text)
        self.assertNotIn(customer_email, text)
        self.assertEqual(mapping["⟦CUSTOMER⟧"], "Dana")
        self.assertEqual(mapping["⟦AGENT_1⟧"], "Ravi Kumar")
        self.assertLess(text.index("It jams"), text.index("Try a reset"))

    def test_region_is_the_site_country_code(self):
        ticket = make_ticket("Call me", "<p>On 98765 43210</p>")
        frappe.db.set_single_value("System Settings", "country", "India")
        self.assertEqual(load_ticket(ticket)[0]["region"], "IN")
        frappe.db.set_single_value("System Settings", "country", None)
        self.assertIsNone(load_ticket(ticket)[0]["region"])

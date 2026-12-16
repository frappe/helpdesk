# Copyright (c) 2025, Frappe Technologies and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_user_by_email

from helpdesk.test_utils import close_emailed_ticket, create_contact

CUSTOMER = "email-feedback-customer@example.com"


class IntegrationTestHDEmailFeedback(IntegrationTestCase):
    """The feedback mail goes out on close, so every rating it invites lands on
    a ticket the customer is otherwise forbidden to touch."""

    def setUp(self):
        frappe.set_user("Administrator")
        create_contact("Feedback Customer", CUSTOMER)

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_a_guest_can_rate_a_closed_ticket_from_the_email(self):
        name = close_emailed_ticket(CUSTOMER)
        self.addCleanup(frappe.delete_doc, "HD Ticket", name, force=True)
        key = frappe.db.get_value("HD Ticket", name, "key")

        frappe.set_user("Guest")
        feedback = frappe.get_doc(
            doctype="HD Email Feedback",
            key=key,
            feedback_rating=0.6,
            feedback_extra="all good",
        )
        feedback.insert(ignore_permissions=True)
        self.addCleanup(
            frappe.delete_doc, "HD Email Feedback", feedback.name, force=True
        )

        frappe.set_user("Administrator")
        self.assertEqual(frappe.db.get_value("HD Ticket", name, "feedback_rating"), 0.6)

    def test_the_email_cannot_rerate_a_ticket_rated_on_the_portal(self):
        name = close_emailed_ticket(CUSTOMER)
        self.addCleanup(frappe.delete_doc, "HD Ticket", name, force=True)
        frappe.db.set_value("HD Ticket", name, "feedback_rating", 0.4)
        key = frappe.db.get_value("HD Ticket", name, "key")

        frappe.set_user("Guest")
        feedback = frappe.get_doc(
            doctype="HD Email Feedback", key=key, feedback_rating=1
        )
        with self.assertRaises(frappe.PermissionError):
            feedback.insert(ignore_permissions=True)

        frappe.set_user("Administrator")
        self.assertEqual(frappe.db.get_value("HD Ticket", name, "feedback_rating"), 0.4)

    def test_rating_does_not_let_a_customer_edit_the_closed_ticket(self):
        """The exemption covers the rating, not the ticket it is attached to."""
        name = close_emailed_ticket(CUSTOMER)
        self.addCleanup(frappe.delete_doc, "HD Ticket", name, force=True)

        frappe.set_user(get_user_by_email(CUSTOMER))
        doc = frappe.get_doc("HD Ticket", name)
        doc.subject = "edited after closing"
        with self.assertRaises(frappe.PermissionError):
            doc.save()

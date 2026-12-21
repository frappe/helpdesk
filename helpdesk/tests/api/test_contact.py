# Copyright (c) 2022, Frappe Technologies and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api.contact import create_contact as create_contact_api
from helpdesk.api.contact import delete_contact, edit_contact, get_contact_info
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    create_customer,
    make_agent_manager,
    make_invitation,
    make_ticket,
    unique_email,
)


class TestDeleteContact(IntegrationTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_delete_contact_unlinks_tickets_and_invitations(self) -> None:
        email = "delete-contact-unlink@example.com"
        contact, customer, ticket, invitation = self.setup_contact_for_delete(
            "Test Contact Unlink", email
        )

        delete_contact(contact["contact"])

        self.assertFalse(frappe.db.exists("Contact", contact["contact"]))
        ticket.reload()
        self.assertIsNone(ticket.contact)
        invitation.reload()
        self.assertIsNone(invitation.contact)
        self.assertFalse(
            frappe.db.exists(
                "HD Customer Member",
                {"parent": customer.name, "contact_name": contact["contact"]},
            )
        )

    def test_delete_contact_deletes_linked_tickets(self) -> None:
        email = "delete-contact-tickets@example.com"
        contact, _, ticket, invitation = self.setup_contact_for_delete(
            "Test Contact Delete Tickets", email
        )

        delete_contact(contact["contact"], delete_tickets=True)

        self.assertFalse(frappe.db.exists("Contact", contact["contact"]))
        self.assertFalse(frappe.db.exists("HD Ticket", ticket.name))
        invitation.reload()
        self.assertIsNone(invitation.contact)

    def test_delete_contact_clears_customer_primary_contact(self) -> None:
        email = "delete-contact-primary@example.com"
        contact_doc, customer, _, _ = self.setup_contact_for_delete(
            "Test Contact Primary", email
        )
        customer.primary_contact = contact_doc["contact"]
        customer.save()

        delete_contact(contact_doc["contact"])

        customer.reload()
        self.assertIsNone(customer.primary_contact)

    def setup_contact_for_delete(self, customer_name: str, email: str):
        for inv in frappe.db.get_all("User Invitation", {"email": email}, pluck="name"):
            frappe.delete_doc("User Invitation", inv, force=True)

        contact = create_contact("DeleteContact", email, user=False)
        customer = create_customer(
            customer_name, [{"contact_name": contact["contact"]}]
        )
        ticket = make_ticket(customer=customer.name, contact=contact["contact"])
        invitation = make_invitation(email, customer.name, contact["contact"])
        return contact, customer, ticket, invitation


class TestContactInvitation(IntegrationTestCase):
    def test_a_cancelled_invitation_is_not_reported(self) -> None:
        email = unique_email("cancelled-invite")
        contact = create_contact("CancelledInvite", email, user=False)["contact"]
        customer = create_customer("Test Cancelled Invite Customer", [])
        expired = make_invitation(email, customer.name, contact)
        expired.db_set("status", "Expired")
        latest = make_invitation(email, customer.name, contact)
        latest.db_set("creation", frappe.utils.add_days(expired.creation, 1))
        self.assertEqual(get_contact_info(contact)["invitation"].name, latest.name)

        latest.db_set("status", "Cancelled")

        self.assertNotIn("invitation", get_contact_info(contact))


class TestEditContact(IntegrationTestCase):
    def test_a_portal_user_is_renamed_with_their_contact(self) -> None:
        from frappe.core.doctype.user.user import create_contact as sync_contact

        contact = create_contact("Before", unique_email("rename-contact"))
        agent = make_agent_manager("rename-manager")

        with self.set_user(agent):
            edit_contact(
                contact["contact"], {"first_name": "After", "last_name": "Edit"}
            )

        user = frappe.get_doc("User", contact["user"])
        self.assertEqual((user.first_name, user.last_name), ("After", "Edit"))
        # what the user's next change does to the contact
        sync_contact(user)
        self.assertEqual(
            frappe.db.get_value("Contact", contact["contact"], "full_name"),
            "After Edit",
        )

    def test_a_manager_cannot_rename_an_agent_through_their_contact(self) -> None:
        agent = make_agent_manager("renaming-manager")
        other = create_agent(unique_email("renamed-agent"), first_name="Other").name
        contact = frappe.db.get_value("Contact", {"user": other})

        with self.set_user(agent):
            edit_contact(contact, {"first_name": "Renamed"})

        self.assertEqual(frappe.db.get_value("User", other, "first_name"), "Other")


class TestCreateContact(IntegrationTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def test_customer_gets_the_new_contact_without_an_invite(self) -> None:
        customer = create_customer("Test Create Contact Customer", [])
        email = "create-contact-customer@example.com"

        name = create_contact_api(
            {"first_name": "Sam", "email": email, "customer": customer.name}
        )

        customer.reload()
        self.assertIn(name, [row.contact_name for row in customer.contacts])
        self.assertFalse(frappe.db.exists("User Invitation", {"email": email}))

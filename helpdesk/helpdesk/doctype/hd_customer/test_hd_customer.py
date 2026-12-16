# Copyright (c) 2022, Frappe Technologies and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_user_by_email

from helpdesk.helpdesk.doctype.hd_customer.hd_customer import (
    is_customer_manager,
    permission_query,
)
from helpdesk.helpdesk.hooks.user_invitation import after_accept
from helpdesk.test_utils import (
    add_contact_in_customer,
    create_contact,
    create_customer,
    create_user,
    get_granted_rights,
    get_invitation,
    make_contact,
    make_invitation,
    make_ticket,
    unique_name,
    update_role_in_customer,
)


class TestHDCustomer(IntegrationTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_contact_with_linked_user_is_added_directly(self) -> None:
        customer = create_customer("Test Customer Direct Add")
        contact = create_contact("Linked", "linked-contact@example.com")

        result = customer.add_contacts([contact["contact"]], "HD Customer")

        self.assertIn(contact["contact"], result["added"])
        self.assertEqual(result["invite_result"]["invited_emails"], [])
        member_names = [row.contact_name for row in customer.contacts]
        self.assertIn(contact["contact"], member_names)
        self.assertFalse(get_invitation(contact["user"]), "No invitation expected")

    def test_contact_without_user_gets_invited_not_added(self) -> None:
        customer = create_customer("Test Customer Invite Contact")
        email = "unlinked-contact@example.com"
        contact = create_contact("Unlinked", email, user=False)

        result = customer.add_contacts([contact["contact"]], "HD Customer")

        self.assertFalse(result["added"])
        self.assertIn(email, result["invite_result"]["invited_emails"])
        member_names = [row.contact_name for row in customer.contacts]
        self.assertNotIn(contact["contact"], member_names)
        self.assertFalse(
            frappe.db.exists("User", email),
            "No user should be auto created for an unlinked contact",
        )
        invitation = get_invitation(email)
        self.assertEqual(invitation.customer, customer.name)
        self.assertEqual(invitation.contact, contact["contact"])

    def test_contact_without_user_is_added_when_invite_is_off(self) -> None:
        customer = create_customer("Test Customer No Invite")
        email = "no-invite-contact@example.com"
        contact = create_contact("NoInvite", email, user=False)

        result = customer.add_contacts(
            [contact["contact"]], "HD Customer", invite=False
        )

        self.assertIn(contact["contact"], result["added"])
        self.assertEqual(result["invite_result"]["invited_emails"], [])
        member_names = [row.contact_name for row in customer.contacts]
        self.assertIn(contact["contact"], member_names)
        self.assertFalse(get_invitation(email), "No invitation expected")

    def test_unknown_email_is_refused_when_invite_is_off(self) -> None:
        customer = create_customer("Test Customer No Invite Unknown")

        with self.assertRaises(frappe.ValidationError):
            customer.add_contacts(
                ["nobody-here@example.com"], "HD Customer", invite=False
            )

    def test_unknown_email_gets_invited(self) -> None:
        customer = create_customer("Test Customer Invite Email")

        result = customer.add_contacts(["fresh-person@example.com"], "HD Customer")

        self.assertIn(
            "fresh-person@example.com", result["invite_result"]["invited_emails"]
        )
        invitation = get_invitation("fresh-person@example.com")
        self.assertEqual(invitation.customer, customer.name)

    def test_duplicate_contact_is_not_added_twice(self) -> None:
        customer = create_customer("Test Customer Duplicate")
        contact = create_contact("Duplicate", "duplicate-contact@example.com")

        customer.add_contacts([contact["contact"]], "HD Customer")
        result = customer.add_contacts([contact["contact"]], "HD Customer")

        self.assertFalse(result["added"])
        member_names = [row.contact_name for row in customer.contacts]
        self.assertEqual(member_names.count(contact["contact"]), 1)

    def test_manager_role_is_applied_on_add(self) -> None:
        customer = create_customer("Test Customer Manager Role")
        contact = create_contact("Manager", "manager-contact@example.com")

        customer.add_contacts([contact["contact"]], "HD Customer Manager")

        member = next(
            row for row in customer.contacts if row.contact_name == contact["contact"]
        )
        self.assertTrue(member.is_manager)
        self.assertIn("HD Customer Manager", frappe.get_roles(contact["user"]))

    def test_add_contacts_requires_manager_roles(self) -> None:
        customer = create_customer("Test Customer Permission")
        user = create_user("no-permission@example.com")

        frappe.set_user(user.name)
        with self.assertRaises(frappe.PermissionError):
            customer.add_contacts(["anyone@example.com"], "HD Customer")

    def test_save_does_not_auto_create_user(self) -> None:
        customer = create_customer("Test Customer No Auto User")
        email = "no-auto-user@example.com"
        contact = create_contact("No User", email, user=False)

        customer.append("contacts", {"contact_name": contact["contact"]})
        customer.save()

        self.assertFalse(frappe.db.exists("User", email))
        self.assertFalse(get_invitation(email))

    def test_accepted_invitation_links_contact_to_customer(self) -> None:
        customer = create_customer("Test Customer Accept Invite")
        email = "accepted-invite@example.com"
        customer.add_contacts([email], "HD Customer")
        invitation = frappe.get_doc("User Invitation", get_invitation(email).name)
        user = create_user(email)

        frappe.set_user(user.name)
        after_accept(invitation, user, user_inserted=True)
        frappe.set_user("Administrator")

        customer.reload()
        contact = frappe.db.get_value("Contact", {"user": user.name, "email_id": email})
        member_names = [row.contact_name for row in customer.contacts]
        self.assertIn(contact, member_names)

    def test_accepted_manager_invitation_sets_is_manager(self) -> None:
        customer = create_customer("Test Customer Accept Manager Invite")
        email = "accepted-manager-invite@example.com"
        customer.add_contacts([email], "HD Customer Manager")
        invitation = frappe.get_doc("User Invitation", get_invitation(email).name)
        user = create_user(email)

        frappe.set_user(user.name)
        after_accept(invitation, user, user_inserted=True)
        frappe.set_user("Administrator")

        customer.reload()
        contact = frappe.db.get_value("Contact", {"user": user.name, "email_id": email})
        member = next(
            (row for row in customer.contacts if row.contact_name == contact), None
        )
        self.assertIsNotNone(member, "Invited manager should be a member after accept")
        self.assertTrue(
            member.is_manager, "Accepted manager invite must set is_manager"
        )
        self.assertIn("HD Customer Manager", frappe.get_roles(user.name))

    def test_setting_primary_contact_makes_them_manager(self) -> None:
        customer = create_customer("Test Customer Primary Manager")
        first = create_contact("First", "primary-mgr-1@example.com")
        second = create_contact("Second", "primary-mgr-2@example.com")

        # no primary yet, so neither contact is a manager
        customer.add_contacts([first["contact"], second["contact"]], "HD Customer")
        self.assertNotIn("HD Customer Manager", frappe.get_roles(second["user"]))

        # designating a primary promotes that contact to manager
        customer.primary_contact = second["contact"]
        customer.save()

        member = next(
            row for row in customer.contacts if row.contact_name == second["contact"]
        )
        self.assertTrue(member.is_manager)
        self.assertIn("HD Customer Manager", frappe.get_roles(second["user"]))

    def test_customer_roles_follow_is_manager(self) -> None:
        customer = create_customer("Test Customer Roles")
        manager = create_contact("RoleManager", "role-manager@example.com")
        member = create_contact("RoleMember", "role-member@example.com")

        customer.add_contacts([manager["contact"]], "HD Customer Manager")
        customer.add_contacts([member["contact"]], "HD Customer")

        self.assertIn("HD Customer Manager", frappe.get_roles(manager["user"]))
        member_roles = frappe.get_roles(member["user"])
        self.assertIn("HD Customer", member_roles)
        self.assertNotIn("HD Customer Manager", member_roles)

        # promote the non-primary member, then demote; the manager role is revoked
        update_role_in_customer(customer, member["contact"], "HD Customer Manager")
        self.assertIn("HD Customer Manager", frappe.get_roles(member["user"]))
        update_role_in_customer(customer, member["contact"], "HD Customer")
        demoted_roles = frappe.get_roles(member["user"])
        self.assertNotIn("HD Customer Manager", demoted_roles)
        self.assertIn("HD Customer", demoted_roles)

    def test_manager_role_survives_demotion_when_manager_elsewhere(self) -> None:
        # A contact managing two customers keeps the global HD Customer Manager
        # role when demoted in one, and loses it only when demoted in both.
        customer_a = create_customer("Test Manager Union A")
        customer_b = create_customer("Test Manager Union B")
        contact = create_contact("UnionManager", "union-manager@example.com")
        add_contact_in_customer(customer_a, contact["contact"], is_manager=True)
        add_contact_in_customer(customer_b, contact["contact"], is_manager=True)
        self.assertIn("HD Customer Manager", frappe.get_roles(contact["user"]))

        # demote in A only: still a manager of B, so the role is retained
        update_role_in_customer(customer_a, contact["contact"], "HD Customer")
        self.assertIn("HD Customer Manager", frappe.get_roles(contact["user"]))

        # demote in B too: manager nowhere, role revoked (HD Customer stays)
        update_role_in_customer(customer_b, contact["contact"], "HD Customer")
        roles = frappe.get_roles(contact["user"])
        self.assertNotIn("HD Customer Manager", roles)
        self.assertIn("HD Customer", roles)

    def test_duplicate_contacts_are_rejected_on_save(self) -> None:
        customer = create_customer("Test Customer Duplicate Validate")
        contact = create_contact("DupValidate", "dup-validate@example.com", user=False)

        customer.append("contacts", {"contact_name": contact["contact"]})
        customer.append("contacts", {"contact_name": contact["contact"]})

        with self.assertRaises(frappe.ValidationError):
            customer.save()

    def test_create_customer_with_primary_contact(self) -> None:
        from helpdesk.api.customer import create_customer as create_customer_api

        email = "primary-contact-api@example.com"
        cleanup_customer_and_contact("Test Customer API Primary", email)

        result = create_customer_api(
            {"customer_name": "Test Customer API Primary", "customer_type": "Company"},
            {"first_name": "Primary", "last_name": "Contact", "email": email},
        )

        name = result["name"]
        self.assertEqual(result["invited_emails"], [email])
        customer = frappe.get_doc("HD Customer", name)
        contact = frappe.db.get_value("Contact", {"email_id": email}, "name")
        self.assertEqual(customer.customer_type, "Company")
        self.assertEqual(customer.primary_contact, contact)
        member = next(row for row in customer.contacts if row.contact_name == contact)
        self.assertTrue(member.is_manager)
        invitation = get_invitation(email)
        self.assertEqual(invitation.customer, name)
        self.assertEqual(invitation.contact, contact)

    def test_primary_contact_not_duplicated_after_accept(self) -> None:
        from helpdesk.api.customer import create_customer as create_customer_api

        email = "primary-accept-api@example.com"
        cleanup_customer_and_contact("Test Customer API Accept", email)

        name = create_customer_api(
            {"customer_name": "Test Customer API Accept", "customer_type": "Company"},
            {"first_name": "Primary", "email": email},
        )["name"]
        invitation = frappe.get_doc("User Invitation", get_invitation(email).name)
        user = create_user(email)

        frappe.set_user(user.name)
        after_accept(invitation, user, user_inserted=True)
        frappe.set_user("Administrator")

        customer = frappe.get_doc("HD Customer", name)
        contact = frappe.db.get_value("Contact", {"email_id": email}, "name")
        member_names = [row.contact_name for row in customer.contacts]
        self.assertEqual(member_names.count(contact), 1)

    def test_primary_contact_with_linked_user_is_not_invited(self) -> None:
        from helpdesk.api.customer import create_customer as create_customer_api

        email = "primary-linked-user@example.com"
        cleanup_customer_and_contact("Test Customer API Linked User", email)
        contact = create_contact("LinkedPrimary", email)

        result = create_customer_api(
            {
                "customer_name": "Test Customer API Linked User",
                "customer_type": "Company",
            },
            {"first_name": "LinkedPrimary", "email": email},
        )

        self.assertEqual(result["invited_emails"], [])
        customer = frappe.get_doc("HD Customer", result["name"])
        self.assertEqual(customer.primary_contact, contact["contact"])
        contacts = frappe.db.get_all("Contact", {"email_id": email}, pluck="name")
        self.assertEqual(contacts, [contact["contact"]], "Contact must be reused")
        self.assertFalse(get_invitation(email), "No invite for an existing user")

    def test_primary_contact_reuses_existing_contact_without_user(self) -> None:
        from helpdesk.api.customer import create_customer as create_customer_api

        email = "primary-existing-contact@example.com"
        cleanup_customer_and_contact("Test Customer API Existing Contact", email)
        contact = create_contact("ExistingPrimary", email, user=False)

        result = create_customer_api(
            {
                "customer_name": "Test Customer API Existing Contact",
                "customer_type": "Company",
            },
            {"first_name": "ExistingPrimary", "email": email},
        )

        name = result["name"]
        self.assertEqual(result["invited_emails"], [email])
        customer = frappe.get_doc("HD Customer", name)
        self.assertEqual(customer.primary_contact, contact["contact"])
        contacts = frappe.db.get_all("Contact", {"email_id": email}, pluck="name")
        self.assertEqual(contacts, [contact["contact"]], "Contact must be reused")
        invitation = get_invitation(email)
        self.assertEqual(invitation.customer, name)
        self.assertEqual(invitation.contact, contact["contact"])

    def test_primary_contact_links_existing_user_without_invite(self) -> None:
        from helpdesk.api.customer import create_customer as create_customer_api

        email = "primary-user-no-contact@example.com"
        cleanup_customer_and_contact("Test Customer API User Only", email)
        user = create_user(email)

        result = create_customer_api(
            {
                "customer_name": "Test Customer API User Only",
                "customer_type": "Company",
            },
            {"first_name": "UserOnly", "email": email},
        )

        self.assertEqual(result["invited_emails"], [])
        customer = frappe.get_doc("HD Customer", result["name"])
        contact = frappe.db.get_value("Contact", {"email_id": email}, "name")
        self.assertEqual(customer.primary_contact, contact)
        self.assertEqual(frappe.db.get_value("Contact", contact, "user"), user.name)
        self.assertFalse(get_invitation(email), "No invite for an existing user")

    def test_delete_customer_unlinks_tickets_and_invitations(self) -> None:
        from helpdesk.api.customer import delete_customer

        email = "delete-customer-unlink@example.com"
        contact, customer, ticket, invitation = self.setup_customer_for_delete(
            "Test Customer Unlink", email
        )

        delete_customer(customer.name)

        self.assertFalse(frappe.db.exists("HD Customer", customer.name))
        ticket.reload()
        self.assertIsNone(ticket.customer)
        invitation.reload()
        self.assertIsNone(invitation.customer)
        self.assertTrue(frappe.db.exists("Contact", contact["contact"]))

    def test_delete_customer_deletes_linked_tickets(self) -> None:
        from helpdesk.api.customer import delete_customer

        email = "delete-customer-tickets@example.com"
        contact, customer, ticket, invitation = self.setup_customer_for_delete(
            "Test Customer Delete Tickets", email
        )

        delete_customer(customer.name, delete_tickets=True)

        self.assertFalse(frappe.db.exists("HD Customer", customer.name))
        self.assertFalse(frappe.db.exists("HD Ticket", ticket.name))
        invitation.reload()
        self.assertIsNone(invitation.customer)
        self.assertTrue(frappe.db.exists("Contact", contact["contact"]))

    def setup_customer_for_delete(self, customer_name: str, email: str):
        for inv in frappe.db.get_all("User Invitation", {"email": email}, pluck="name"):
            frappe.delete_doc("User Invitation", inv, force=True)

        contact_doc = create_contact("DeleteLink", email, user=False)
        customer = create_customer(
            customer_name, [{"contact_name": contact_doc["contact"]}]
        )
        ticket = make_ticket(customer=customer.name, contact=contact_doc["contact"])
        invitation = make_invitation(email, customer.name, contact_doc["contact"])
        return contact_doc, customer, ticket, invitation

    def test_has_permission_members_read_and_never_write(self) -> None:
        customer = create_customer("Perm Member Manager")
        member = create_contact("PermMember", "perm-member@example.com")
        manager = create_contact("PermManager", "perm-manager@example.com")
        add_contact_in_customer(customer, member["contact"], is_manager=False)
        add_contact_in_customer(customer, manager["contact"], is_manager=True)
        name = customer.name

        for user in (member["user"], manager["user"]):
            with self.set_user(user):
                self.assertTrue(frappe.has_permission("HD Customer", "read", name))
                self.assertFalse(frappe.has_permission("HD Customer", "write", name))
                self.assertFalse(frappe.has_permission("HD Customer", "delete", name))

    def test_a_customer_manager_cannot_save_it_directly(self) -> None:
        manager = make_contact("perm-direct-manager")
        customer = create_customer(
            unique_name("Perm Direct Save"),
            contacts=[{"contact_name": manager["contact"], "is_manager": 1}],
        )
        customer.domain = "renamed.example.com"

        with self.set_user(manager["user"]), self.assertRaises(frappe.PermissionError):
            customer.save()
        self.assertNotEqual(
            frappe.db.get_value("HD Customer", customer.name, "domain"),
            "renamed.example.com",
        )

    def test_manager_rights_are_per_organization(self) -> None:
        managed = create_customer(unique_name("Perm Managed"))
        joined = create_customer(unique_name("Perm Joined"))
        person = make_contact("perm-dual")
        add_contact_in_customer(managed, person["contact"], is_manager=True)
        add_contact_in_customer(joined, person["contact"], is_manager=False)
        managed_ticket = self.org_ticket(managed.name)
        joined_ticket = self.org_ticket(joined.name)
        user = person["user"]

        self.assertTrue(is_customer_manager(managed.name, user))
        self.assertFalse(is_customer_manager(joined.name, user))
        self.assertTrue(
            frappe.has_permission("HD Ticket", "read", managed_ticket, user=user)
        )
        self.assertFalse(
            frappe.has_permission("HD Ticket", "read", joined_ticket, user=user)
        )

        update_role_in_customer(managed, person["contact"], "HD Customer")
        self.assertFalse(is_customer_manager(managed.name, user))
        self.assertFalse(
            frappe.has_permission("HD Ticket", "read", managed_ticket, user=user)
        )

    def org_ticket(self, customer: str) -> str:
        ticket = make_ticket(raised_by=make_contact("perm-raiser")["user"])
        ticket.db_set("customer", customer, update_modified=False)
        return ticket.name

    def test_has_permission_denies_non_member(self) -> None:
        # A portal user who is not a member is denied read and write (IDOR guard).
        customer = create_customer("Perm Non Member")
        outsider = create_contact("PermOutsider", "perm-outsider@example.com")
        name = customer.name

        frappe.set_user(outsider["user"])
        self.assertFalse(frappe.has_permission("HD Customer", "read", name))
        self.assertFalse(frappe.has_permission("HD Customer", "write", name))

    def test_permission_query_scopes_list(self) -> None:
        # Agents are unrestricted, members see only their customers, others none.
        agent = create_user("perm-query-agent@example.com")
        agent.add_roles("Agent")
        stranger = create_user("perm-query-stranger@example.com")
        member = create_contact("PermQueryMember", "perm-query-member@example.com")
        mine = create_customer("O'Brien Inc")  # apostrophe exercises SQL escaping
        other = create_customer("Perm Query Other")
        add_contact_in_customer(mine, member["contact"], is_manager=False)

        frappe.set_user(agent.name)
        self.assertEqual(permission_query(agent.name), "")
        frappe.set_user(stranger.name)
        self.assertEqual(permission_query(stranger.name), "1=0")
        frappe.set_user(member["user"])
        names = frappe.get_list("HD Customer", pluck="name")
        frappe.set_user("Administrator")
        self.assertIn(mine.name, names)
        self.assertNotIn(other.name, names)

    def test_primary_contact_must_be_a_listed_contact(self) -> None:
        customer = create_customer("Test Customer Primary Validate")
        contact = create_contact(
            "PrimaryValidate", "primary-validate@example.com", user=False
        )

        customer.append("contacts", {"contact_name": contact["contact"]})
        customer.primary_contact = "Non Existent Contact"

        with self.assertRaises(frappe.ValidationError):
            customer.save()

    def test_manager_invite_for_existing_manager_grants_both_roles(self) -> None:
        """A contact already listed as manager gets both customer roles on accept."""
        name = "Test Customer Existing Manager Invite"
        email = "existing-manager-invite@example.com"
        cleanup_customer_and_contact(name, email)
        customer = create_customer(name)
        contact = create_contact("ExistingManager", email, user=False)
        add_contact_in_customer(customer, contact["contact"], is_manager=True)
        customer.add_contacts([contact["contact"]], "HD Customer Manager")

        invitation = frappe.get_doc("User Invitation", get_invitation(email).name)
        invitation.accept(ignore_permissions=True)

        roles = frappe.get_roles(get_user_by_email(email))
        # the invite only carries the manager role; the base role must still be synced
        self.assertIn("HD Customer", roles)
        self.assertIn("HD Customer Manager", roles)

    def test_manager_role_covers_customer_permissions(self) -> None:
        """A user with only the manager role can do everything a customer can."""
        manager = get_granted_rights("HD Customer Manager")
        # an unrestricted grant also covers the own-records-only one
        manager |= {(*p[:3], 1) for p in manager}
        self.assertFalse(get_granted_rights("HD Customer") - manager)


def cleanup_customer_and_contact(customer_name: str, email: str) -> None:
    if frappe.db.exists("HD Customer", customer_name):
        frappe.delete_doc("HD Customer", customer_name, force=True)
    for c in frappe.db.get_all("Contact", {"email_id": email}, pluck="name"):
        frappe.delete_doc("Contact", c, force=True)
    if frappe.db.exists("User", email):
        frappe.delete_doc("User", email, force=True)
    for inv in frappe.db.get_all("User Invitation", {"email": email}, pluck="name"):
        frappe.delete_doc("User Invitation", inv, force=True)

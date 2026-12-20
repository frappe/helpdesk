from typing import Literal

import frappe
from frappe.core.api.user_invitation import invite_by_email
from frappe.desk.reportview import delete_bulk
from frappe.utils import validate_phone_number_with_country_code

from helpdesk.overrides.email_account import is_blocked
from helpdesk.utils import (
    CUSTOMER_PORTAL_ROOT,
    get_country_from_timezone,
    get_customers,
)


@frappe.whitelist(methods=["GET"])
def search_contacts(
    txt: str, additional_filters: str | list | None = None
) -> list[dict[Literal["full_name", "name", "email_id"], str]]:
    """Up to 10 contacts with an email matching `txt` by full name, email or name.
    As {full_name, name, email_id}. `additional_filters` adds filters (a list or its
    JSON). Respects Contact permissions."""
    doctype = "Contact"
    filters: list[list] = [[doctype, "email_id", "is", "set"]]
    if additional_filters:
        if isinstance(additional_filters, str):
            additional_filters = frappe.parse_json(additional_filters)
        filters.extend(additional_filters)
    or_filters: list[list[str]] = []
    search_fields = ["full_name", "email_id", "name"]
    if txt:
        for field in search_fields:
            or_filters.append([doctype, field, "like", f"%{txt}%"])
    return frappe.get_list(
        doctype,
        filters=filters,
        fields=search_fields,
        or_filters=or_filters,
        limit_start=0,
        limit_page_length=10,
        order_by="email_id, full_name, name",
        ignore_permissions=False,
        strict=False,
    )


@frappe.whitelist()
def delete_contact(name: str, delete_tickets: bool = False):
    """Delete a contact, unlinking it from its tickets, organizations and invitations.
    `delete_tickets` deletes those tickets too. Needs delete on Contact and write on HD
    Ticket, plus delete on HD Ticket with `delete_tickets`."""
    frappe.has_permission("Contact", "delete", throw=True)

    tickets = frappe.get_list("HD Ticket", filters={"contact": name}, pluck="name")
    frappe.has_permission("HD Ticket", "write", throw=True)
    if len(tickets) > 0:
        frappe.db.set_value("HD Ticket", tickets, "contact", None)

    if delete_tickets:
        frappe.has_permission("HD Ticket", "delete", throw=True)
        delete_bulk("HD Ticket", tickets)

    unlink_from_customers(name)

    frappe.db.set_value(
        "User Invitation",
        {"contact": name, "app_name": "helpdesk"},
        "contact",
        None,
    )
    frappe.delete_doc("Contact", name)


def unlink_from_customers(name: str):
    customers = frappe.get_all(
        "HD Customer Member",
        filters={"contact_name": name},
        pluck="parent",
    )

    for customer in customers:
        customer_doc = frappe.get_doc("HD Customer", customer)
        customer_doc.remove_contact(name)
        customer_doc.save()


@frappe.whitelist()
def create_contact(doc: dict, invite: bool = False) -> str:
    """Create a contact from `doc` and return its name.
    `doc`: first_name, last_name, image, email, phone, customer. With `invite`, emails
    `email` a portal invitation for `customer`; otherwise adds the contact to `customer`
    directly. Needs create on Contact."""
    frappe.has_permission("Contact", "create", throw=True)
    phone = doc.get("phone")
    if phone:
        validate_phone_number_with_country_code(phone, "Phone")

    contact_doc = frappe.get_doc(
        {
            "doctype": "Contact",
            "first_name": doc.get("first_name"),
            "last_name": doc.get("last_name"),
            "image": doc.get("image"),
        }
    )

    if email := doc.get("email"):
        contact_doc.append("email_ids", {"email_id": email, "is_primary": True})

    if phone:
        contact_doc.append(
            "phone_nos",
            {"phone": phone, "is_primary_phone": True, "is_primary_mobile_no": True},
        )

    contact_doc.insert()
    if invite:
        invite_by_email(
            email,
            ["HD Customer"],
            redirect_to_path=CUSTOMER_PORTAL_ROOT,
            app_name="helpdesk",
            contact=contact_doc.name,
            customer=doc.get("customer"),
        )
        contact_doc.reload()
    elif customer := doc.get("customer"):
        frappe.get_doc("HD Customer", customer).add_contacts(
            [contact_doc.name], invite=False
        )

    return contact_doc.get("name")


@frappe.whitelist(methods=["POST"])
def edit_contact(name: str, doc: dict):
    """Update a contact's name, image, emails and phones, and return its name.
    `email_ids` and `phone_nos`, when given, replace all rows. Also copies the image and
    `timezone` to its linked user, and the name when that user is a portal user or the
    caller may edit them. Needs write on Contact."""
    frappe.has_permission("Contact", "write", throw=True)
    contact_doc = frappe.get_doc("Contact", name)

    contact_doc.first_name = doc.get("first_name", contact_doc.first_name)
    contact_doc.last_name = doc.get("last_name", contact_doc.last_name)
    contact_doc.image = doc.get("image", contact_doc.image)

    email_ids = doc.get("email_ids")
    if email_ids is not None:
        contact_doc.email_ids = []
        for e in email_ids:
            contact_doc.append(
                "email_ids",
                {"email_id": e.get("email_id"), "is_primary": e.get("is_primary")},
            )

    phone_nos = doc.get("phone_nos")
    if phone_nos is not None:
        for index, p in enumerate(phone_nos, start=1):
            if phone := p.get("phone"):
                validate_phone_number_with_country_code(phone, f"Phone-row {index}")
        contact_doc.phone_nos = []
        for p in phone_nos:
            contact_doc.append(
                "phone_nos",
                {
                    "phone": p.get("phone"),
                    "is_primary_phone": p.get("is_primary"),
                    "is_primary_mobile_no": p.get("is_primary"),
                },
            )

    contact_doc.save()

    if user := contact_doc.get("user"):
        user_doc = frappe.get_doc("User", user)
        user_doc.user_image = doc.get("image", user_doc.user_image)
        user_doc.time_zone = doc.get("timezone", user_doc.time_zone)
        # The user's name is copied back to the contact whenever the user changes, so
        # it has to follow this edit. Contact write alone renames portal users only.
        if user_doc.user_type == "Website User" or frappe.has_permission(
            "User", "write", doc=user_doc
        ):
            user_doc.first_name = contact_doc.first_name or user_doc.first_name
            user_doc.last_name = contact_doc.last_name
        # the caller passed the Contact write check
        user_doc.save(ignore_permissions=True)

    return contact_doc.name


@frappe.whitelist(methods=["GET"])
def get_contact_info(name: str) -> dict:
    """A contact's organizations, last active time, time zone, country and whether it is blocked.
    Organizations come with images. Last active, time zone and country come from its
    user; without one, its unaccepted portal invitation is returned. Needs read."""
    frappe.has_permission("Contact", "read", doc=name, throw=True)
    contact = frappe.get_doc("Contact", name)
    primary_email = contact.email_ids[0].email_id if contact.email_ids else None

    result = {
        "customers": get_customers_with_image(name),
        "last_seen": None,
        "blocked": is_blocked(contact.email_id),
    }
    if not contact.user and (invite := get_invitation(name, primary_email)):
        result["invitation"] = invite

    if contact.user:
        user = frappe.db.get_value(
            "User", contact.user, ["time_zone", "last_active"], as_dict=True
        )
        result["last_seen"] = user.last_active
        if user.time_zone:
            result["timezone"] = user.time_zone
            result["country"] = get_country_from_timezone(user.time_zone)
    return result


def get_customers_with_image(name: str) -> list[dict]:
    customers = get_customers(contact=name)
    return [
        {"name": c, "image": frappe.db.get_value("HD Customer", c, "image")}
        for c in customers
    ]


def get_invitation(name: str, email: str | None) -> dict | None:
    if not email:
        return None
    invitation = frappe.db.get_value(
        "User Invitation",
        {
            "contact": name,
            "status": ["!=", "Accepted"],
            "email": email,
            "app_name": "helpdesk",
        },
        ["name", "status"],
        as_dict=True,
        order_by="creation desc",
    )
    # a cancelled invitation is as good as none; an older one must not show in its place
    if invitation and invitation.status == "Cancelled":
        return None
    return invitation

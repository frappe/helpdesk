import importlib
import json
import pkgutil
import random
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime, time
from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.cache_manager import clear_doctype_map
from frappe.core.doctype.communication.test_communication import create_email_account
from frappe.email.receive import EmailServer
from frappe.model.document import Document
from frappe.permissions import rights
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import freeze_time
from frappe.utils import (
    add_to_date,
    get_email_address,
    get_user_by_email,
    get_weekdays,
    getdate,
    now_datetime,
    random_string,
)

from helpdesk.api.banners import BANNERS, dismiss_banner
from helpdesk.api.dashboard import HelpdeskDashboard
from helpdesk.api.settings.field_dependency import create_update_field_dependency
from helpdesk.api.suspended_email import get_suspended_emails
from helpdesk.auth import authenticate
from helpdesk.consts import DEFAULT_SLA, DEFAULT_TICKET_TEMPLATE
from helpdesk.integrations.erpnext.utils import create_customer_field
from helpdesk.integrations.whatsapp.account import APP, TICKET_DOCTYPE
from helpdesk.integrations.whatsapp.api import get_messages
from helpdesk.integrations.whatsapp.outgoing import NEW_TICKET_BUTTON
from helpdesk.integrations.whatsapp.setup import WHATSAPP_APP, is_whatsapp_installed
from helpdesk.patches.link_sla_working_hours import DAY_FIELDS, OLD_ROWS
from helpdesk.utils import CUSTOMER_PORTAL_ROOT, get_customers, is_frappe_version

if is_frappe_version("16", above=True):
    from frappe.tests.utils import make_test_objects
else:
    from frappe.test_runner import make_test_objects


SLA_PRIORITY_NAME = "SLA Priority"
TEST_HOLIDAY_LIST_NAME = "Test Holiday List"


def before_tests():
    frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)  # nosemgrep
    frappe.db.set_single_value(
        "HD Settings", "enable_email_ticket_feedback", 0
    )  # nosemgrep
    frappe.db.set_single_value("HD Settings", "default_priority", None)
    # frappe.flags.mute_emails = True
    make_holiday_list()
    make_new_sla()
    make_test_objects("Email Domain", reset=True)
    create_email_account()
    create_customer_field()
    frappe.db.commit()  # nosemgrep


def make_new_sla():
    condition = "doc.priority in ['High', 'Urgent', 'Low']"
    sla_doc = make_sla(SLA_PRIORITY_NAME, condition)
    sla_doc = sla_doc.reload()
    # the default SLA's hours (Mon-Fri 10:00-18:00); a rerun's insert adds them again
    sla_doc.working_hours = sla_doc.working_hours[:1]
    frappe.db.set_value(
        "HD Working Hours",
        sla_doc.working_hours[0].working_hours,
        "holiday_list",
        TEST_HOLIDAY_LIST_NAME,
    )

    low_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Low",
            "response_time": 60 * 60 * 24,
            "resolution_time": 60 * 60 * 72,
        }
    )

    medium_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 1,
            "priority": "Medium",
            "response_time": 60 * 60 * 8,
            "resolution_time": 60 * 60 * 24,
        }
    )

    high_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "High",
            "response_time": 60 * 60 * 1,
            "resolution_time": 60 * 60 * 4,
        }
    )

    urgent_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Urgent",
            "response_time": 60 * 30,
            "resolution_time": 60 * 60 * 2,
        }
    )
    sla_doc.priorities = []
    sla_doc.append("priorities", low_priority)
    sla_doc.append("priorities", medium_priority)
    sla_doc.append("priorities", high_priority)
    sla_doc.append("priorities", urgent_priority)

    sla_doc.save()


def make_holiday_list():
    if not frappe.db.exists("HD Service Holiday List", TEST_HOLIDAY_LIST_NAME):
        # from_date = first date of current year
        from_date = datetime(datetime.today().year, 1, 1).date()
        to_date = datetime(datetime.today().year + 1, 1, 15).date()
        frappe.get_doc(
            {
                "doctype": "HD Service Holiday List",
                "holiday_list_name": TEST_HOLIDAY_LIST_NAME,
                "from_date": from_date,
                "to_date": to_date,
            }
        ).insert()


def make_sla(
    sla_name: str = "Test SLA",
    condition: str = "",
    rank: int = 0,
    priorities: list[str] | None = None,
):
    """Copy the seeded SLA. `priorities` replaces its priority rows, the
    first becoming the default priority, each row slower than the one before."""
    def_sla = frappe.get_doc("HD Service Level Agreement", DEFAULT_SLA)
    sla_doc = frappe.copy_doc(def_sla)
    sla_doc.service_level = sla_name
    sla_doc.condition = condition
    sla_doc.default_sla = 0
    sla_doc.rank = rank
    if priorities:
        sla_doc.priorities = []
        for index, priority in enumerate(priorities):
            sla_doc.append(
                "priorities",
                {
                    "priority": priority,
                    "default_priority": index == 0,
                    "response_time": 60 * 60 * (index + 1),
                    "resolution_time": 60 * 60 * 4 * (index + 1),
                },
            )
    sla_doc.insert(ignore_if_duplicate=True, ignore_permissions=True)
    return sla_doc


def make_priority(name: str):
    """Create an HD Ticket Priority. It is not added to any SLA."""
    if frappe.db.exists("HD Ticket Priority", name):
        return frappe.get_doc("HD Ticket Priority", name)
    return frappe.get_doc({"doctype": "HD Ticket Priority", "name": name}).insert(
        ignore_permissions=True
    )


def make_ticket(
    subject: str = "Test Ticket",
    description: str = "This is a test ticket.",
    save: bool = True,
    **args,
):
    """
    Creates a test HD Ticket with the given subject, description, priority, and ticket type.
    `raised_by` may be a user: the ticket is raised from their email.
    """
    if frappe.db.exists("User", args.get("raised_by")):
        args["raised_by"] = get_email_address(args["raised_by"])
    ticket = frappe.get_doc(
        {"doctype": "HD Ticket", "subject": subject, "description": description, **args}
    )
    if save:
        ticket.insert(ignore_if_duplicate=True, ignore_permissions=True)
    return ticket


def make_feedback_option(label: str, rating: float = 1.0):
    return frappe.get_doc(
        {"doctype": "HD Ticket Feedback Option", "label": label, "rating": rating}
    ).insert()


def close_emailed_ticket(raised_by: str) -> str:
    """Only a ticket that arrived by email is ever sent a feedback link."""
    ticket = make_ticket(subject="Feedback flow", raised_by=raised_by)
    frappe.db.set_value("HD Ticket", ticket.name, "source", "Email")

    doc = frappe.get_doc("HD Ticket", ticket.name)
    doc.status = "Closed"
    doc.save()
    return doc.name


def make_customer_ticket(case, raised_by: str, **values):
    """A ticket raised by a customer, removed when the test ends."""
    ticket = make_ticket(raised_by=raised_by, **values)
    case.addCleanup(frappe.delete_doc, "HD Ticket", ticket.name, force=True)
    return ticket


def make_form_script(
    case,
    name: str,
    body: str,
    apply_to_customer_portal: bool = False,
    apply_on_new_page: bool = False,
    apply_to_knowledge_base: bool = False,
):
    """An enabled HD Ticket form script whose source carries `body`; removed when the test ends."""
    frappe.delete_doc("HD Form Script", name, force=True, ignore_missing=True)
    frappe.get_doc(
        {
            "doctype": "HD Form Script",
            "name": name,
            "dt": "HD Ticket",
            "apply_to": "Form",
            "enabled": 1,
            "apply_to_customer_portal": int(apply_to_customer_portal),
            "apply_on_new_page": int(apply_on_new_page),
            "apply_to_knowledge_base": int(apply_to_knowledge_base),
            "script": f"function setupForm() {{ return {{}} }} // {body}",
        }
    ).insert()
    case.addCleanup(
        frappe.delete_doc, "HD Form Script", name, force=True, ignore_missing=True
    )


def reply_from_the_portal(case, raised_by: str, status: str) -> str:
    """The customer answers a ticket left at `status`; returns where it lands."""
    ticket = make_customer_ticket(case, raised_by)
    frappe.db.set_value("HD Ticket", ticket.name, "status", status)
    frappe.set_user(raised_by)
    frappe.get_doc("HD Ticket", ticket.name).create_communication_via_contact(
        "it is happening again"
    )
    frappe.set_user("Administrator")
    return frappe.db.get_value("HD Ticket", ticket.name, "status")


def make_template(name: str, fields: list[dict]):
    """Create an HD Ticket Template, replacing any leftover with the name."""
    if frappe.db.exists("HD Ticket Template", name):
        frappe.db.delete("HD Ticket", {"template": name})
        frappe.delete_doc("HD Ticket Template", name, force=True)
    return frappe.get_doc(
        {"doctype": "HD Ticket Template", "template_name": name, "fields": fields}
    ).insert()


def other_priority(current: str) -> str:
    """A priority different from `current`."""
    return "Urgent" if current != "Urgent" else "Low"


def default_template_rows() -> list[dict]:
    """The Default template's rows as plain dicts, for restoring later."""
    template = frappe.get_doc("HD Ticket Template", DEFAULT_TICKET_TEMPLATE)
    # every column, so a column added later is restored too
    return [
        f.as_dict(no_default_fields=True, no_child_table_fields=True)
        for f in template.fields
    ]


def set_default_template_rows(rows: list[dict]):
    """Replace every row of the Default template; returns the saved template."""
    template = frappe.get_doc("HD Ticket Template", DEFAULT_TICKET_TEMPLATE)
    template.fields = []
    for row in rows:
        template.append("fields", row)
    template.save()
    return template


def set_custom_field_permlevel(fieldname: str, permlevel: int):
    frappe.db.set_value(
        "Custom Field",
        frappe.db.get_value(
            "Custom Field", {"dt": "HD Ticket", "fieldname": fieldname}
        ),
        "permlevel",
        permlevel,
    )
    frappe.clear_cache(doctype="HD Ticket")


def get_custom_field_permlevel(fieldname: str) -> int:
    return frappe.db.get_value(
        "Custom Field", {"dt": "HD Ticket", "fieldname": fieldname}, "permlevel"
    )


def ticket_field_permlevel(fieldname: str) -> int:
    """The live level, Customize Form overrides included."""
    return frappe.get_meta("HD Ticket").get_field(fieldname).permlevel


def set_default_template_visibility(fieldname: str, visible_to: str):
    """Set who sees a field on the Default template; returns an undo for addCleanup."""
    template = frappe.get_doc("HD Ticket Template", "Default")
    row_keys = (
        "fieldname",
        "visible_to",
        "editable_after_creation",
        "required",
        "placeholder",
        "url_method",
    )
    original_rows = [{k: row.get(k) for k in row_keys} for row in template.fields]

    row = next((r for r in template.fields if r.fieldname == fieldname), None)
    if row:
        row.visible_to = visible_to
    else:
        template.append("fields", {"fieldname": fieldname, "visible_to": visible_to})
    template.save(ignore_permissions=True)

    def undo():
        doc = frappe.get_doc("HD Ticket Template", "Default")
        doc.fields = []
        for original in original_rows:
            doc.append("fields", original)
        doc.save(ignore_permissions=True)

    return undo


def get_customer_ticket(user: str):
    """Make a ticket and return it as the customer `user` sees it."""
    ticket = make_ticket(raised_by=user)
    frappe.set_user(user)
    return frappe.get_doc("HD Ticket", ticket.name)


def make_article_category(label: str, **values):
    return frappe.get_doc(
        {"doctype": "HD Article Category", "category_name": label, **values}
    ).insert()


def make_subcategory(parent: str, label: str = "Sub", **values):
    """A uniquely named Subcategory of `parent`."""
    return make_article_category(
        unique_name(label), parent_article_category=parent, **values
    )


def article_index_jobs(enqueue: MagicMock) -> list[set[str]]:
    """The articles of each search index job a patched `frappe.enqueue` was given."""
    jobs = []
    for call in enqueue.call_args_list:
        if call.args[0] == "helpdesk.search.update_article_indexes":
            jobs.append(set(call.kwargs["articles"]))
    return jobs


def category_row(name: str, with_creators: bool = False) -> frappe._dict:
    from helpdesk.api.knowledge_base import _get_categories

    return next(row for row in _get_categories(with_creators) if row.name == name)


def misplaced_categories() -> list[str]:
    """Categories whose `lft`/`rgt` range does not sit exactly inside their parent's."""
    rows = frappe.get_all(
        "HD Article Category", fields=["name", "parent_article_category", "lft", "rgt"]
    )

    def is_misplaced(row) -> bool:
        if not row.lft < row.rgt:
            return True
        enclosing = set()
        for other in rows:
            if other.lft < row.lft < other.rgt < row.rgt:
                return True  # ranges cross
            if other.lft < row.lft and row.rgt < other.rgt:
                enclosing.add(other.name)
        return enclosing != {row.parent_article_category} - {None}

    # ponytail: O(n²) over categories, fine for test data
    return [row.name for row in rows if is_misplaced(row)]


def category_range(name: str) -> tuple[int, int]:
    return tuple(frappe.db.get_value("HD Article Category", name, ["lft", "rgt"]))


def category_names() -> list[str]:
    from helpdesk.api.knowledge_base import get_categories

    return [row.name for row in get_categories()]


def use_test_index(case, search_class, db_name: str, *modules):
    """Swaps each module's `search_class` for a throwaway index."""
    search = search_class(db_name=db_name)
    search.drop_index()
    case.addCleanup(search.drop_index)
    for module in modules:
        case.enterContext(
            patch.object(
                module, search_class.__name__, lambda: search_class(db_name=db_name)
            )
        )
    return search


def is_outside_hours_banner_shown(ticket_name: str) -> bool:
    from helpdesk.helpdesk.doctype.hd_ticket.api import get_outside_hours_banner

    return get_outside_hours_banner(frappe.get_doc("HD Ticket", ticket_name))["show"]


def create_agent(
    email: str, first_name: str | None = None, last_name: str | None = None
):
    """
    Creates a test agent user with the Agent role.
    """
    user = get_or_make_user(
        email,
        first_name=first_name or email.split("@")[0],
        last_name=last_name or "Agent",
    )

    if "Agent" not in frappe.get_roles(user.name):
        user.add_roles("Agent")

    agent_name = f"{user.first_name} {user.last_name or ''}".strip()
    existing_agent = frappe.db.exists("HD Agent", {"user": user.name})
    if not existing_agent:
        frappe.get_doc(
            {
                "doctype": "HD Agent",
                "user": user.name,
                "agent_name": agent_name or email,
                "is_active": 1,
            }
        ).insert(ignore_permissions=True)

    return user


def get_current_week_monday(hours: int = 11):
    """
    Returns the current week's Monday date
    """

    current_date = getdate()
    # Get the current week's Monday
    monday = add_to_date(current_date, days=-current_date.weekday(), hours=hours)
    return monday


def get_priority_response_resolution_time(
    sla: str, priority: str, date=None, add_to_time: bool = True
):
    """
    Returns the expected response or resolution time for a given priority.
    """
    sla = frappe.get_doc("HD Service Level Agreement", sla)
    priorities = sla.get_priorities()
    high_priority = priorities[priority]
    first_response = high_priority.response_time
    resolution_time = high_priority.resolution_time
    if not add_to_time:
        return first_response, resolution_time

    date = date or get_current_week_monday()
    expected_response_by = add_to_date(date, seconds=first_response)

    expected_resolution_by = add_to_date(date, seconds=resolution_time)
    return expected_response_by, expected_resolution_by


def add_holiday(holiday_date, description="_Test Holiday"):
    """
    Adds a holiday to the system.
    """

    holiday_list_doc = frappe.get_doc("HD Service Holiday List", "Test Holiday List")
    holiday_list_doc.append(
        "holidays",
        {
            "holiday_date": holiday_date,
            "description": description,
        },
    )
    holiday_list_doc.save()


def remove_holidays():
    """
    Removes a holiday from the system.
    """
    holiday_list = frappe.get_doc("HD Service Holiday List", TEST_HOLIDAY_LIST_NAME)
    holiday_list.holidays = []
    holiday_list.save()


def create_field_dependency():
    parent_field = "ticket_type"
    child_field = "priority"
    mapping = '{"Unspecified":["Urgent","High"],"Question":["Medium","High"],"Bug":["Medium"],"Incident":["Urgent","High","Medium","Low"]}'
    enabled = 1
    fields_criteria = '{"display":{"enabled":true,"value":[{"label":"Any","value":"Any"}]},"mandatory":{"enabled":true,"value":[{"label":"Question","value":"Question"},{"label":"Bug","value":"Bug"}]}}'

    create_update_field_dependency(
        parent_field, child_field, mapping, enabled, fields_criteria
    )


def make_status(name: str = "Test Status", category: str = "Open"):
    if frappe.db.exists("HD Ticket Status", name):
        return frappe.get_doc("HD Ticket Status", name)

    doc = frappe.get_doc(
        {
            "doctype": "HD Ticket Status",
            "label_agent": name,
            "category": category,
            "is_default": 0,
        }
    )
    return doc.insert(ignore_if_duplicate=True)


def make_agent_status(agent_status: str, category="Away", enabled=1, status_order=None):
    return frappe.get_doc(
        {
            "doctype": "HD Agent Status",
            "agent_status": agent_status,
            "category": category,
            "enabled": enabled,
            "status_order": status_order,
        }
    ).insert()


def make_agent(email: str, first_name: str = "Test Agent"):
    """
    Creates a test user and HD Agent if they don't exist.
    Returns the user's ID.
    """
    user = get_or_make_user(email, first_name=first_name, send_welcome_email=1).name

    if not frappe.db.exists("HD Agent", {"user": user}):
        frappe.get_doc(
            {"doctype": "HD Agent", "user": user, "agent_name": first_name}
        ).insert(ignore_permissions=True)

    return user


def set_agent_status_enabled(status: str, enabled: bool | int):
    """Toggle a status directly in db, skips the controller checks and the
    agent reset."""
    frappe.db.set_value("HD Agent Status", status, "enabled", int(enabled))


def set_default_agent_status(status: str | None):
    """Set the default agent status directly in db."""
    frappe.db.set_single_value("HD Settings", "default_agent_status", status)


def set_agent_availability(
    user: str, availability: str | None, expires_on: str | None = None
):
    """Set an agent's availability through the document lifecycle."""
    agent = frappe.get_doc("HD Agent", {"user": user})
    agent.availability = availability
    agent.availability_expires_on = expires_on
    agent.save(ignore_permissions=True)
    return agent


def get_latest_ticket_communication(ticket_name: str):
    """
    Returns the latest Communication doc linked to the given HD Ticket.
    """
    name = frappe.get_all(
        "Communication",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": ticket_name,
        },
        pluck="name",
        limit=1,
    )
    if not name:
        return None
    return frappe.get_doc("Communication", name[0])


def add_message(
    ticket: str, direction: str, sender: str, subject: str = "Test message"
) -> None:
    """Insert a Communication on a ticket at the current (possibly frozen) time."""
    frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": "Email",
            "sent_or_received": direction,
            "sender": sender,
            "subject": subject,
            "content": subject,
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
        }
    ).insert(ignore_permissions=True)


def timeline_node(result: dict, key: str) -> dict | None:
    """The milestone with the given key from a ticket analytics response."""
    return next((n for n in result["timeline"] if n["key"] == key), None)


def add_comment(
    ticket: str,
    content: str = "This is a test comment.",
    comment_by: str | None = None,
    save: bool = True,
):
    """
    Creates a test agent comment (core Comment) for a given ticket.
    """
    comment = frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Comment",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "content": content,
            "comment_email": comment_by,
        }
    )
    if save:
        return comment.insert(ignore_permissions=True)
    return comment


def set_ticket_status_and_communication_date(ticket_name, status, communication_date):
    """Force a ticket's status and the date of all its communications directly in the
    database, bypassing controller side effects. Useful for testing scheduled jobs that
    key off communication_date (auto close, SLA escalation, reminders)."""
    frappe.db.set_value(
        "HD Ticket", ticket_name, "status", status, update_modified=False
    )
    for comm_name in frappe.get_all(
        "Communication",
        filters={"reference_doctype": "HD Ticket", "reference_name": ticket_name},
        pluck="name",
    ):
        frappe.db.set_value(
            "Communication",
            comm_name,
            "communication_date",
            communication_date,
            update_modified=False,
        )


def create_contact(name, email, user=True, role="HD Customer"):
    result = {}

    # Delete any existing contacts with this email so we always start clean
    existing = frappe.db.get_all("Contact", filters={"email_id": email}, pluck="name")
    for c in existing:
        frappe.delete_doc("Contact", c, force=True)

    contact = frappe.get_doc(
        {
            "doctype": "Contact",
            "first_name": name,
            # top-level email_id is what set_contact() queries via
            # frappe.db.get_value("Contact", {"email_id": email_id})
            "email_id": email,
        }
    )
    contact.append("email_ids", {"email_id": email, "is_primary": 1})
    contact.insert()

    result["contact"] = contact.name
    if not user:
        return result

    if get_user_by_email(email):
        # User may have linked docs (tickets) — just strip roles and reuse
        _user = get_or_make_user(email)
        _user.roles = []
        _user.save(ignore_permissions=True)
    else:
        _user = get_or_make_user(email, first_name=name, send_welcome_email=1)

    _user.add_roles(role)

    # link the user to the contact so get_customers(user=email) resolves correctly
    frappe.db.set_value("Contact", contact.name, "user", _user.name)

    result["user"] = _user.name
    result["email"] = email
    return result


def make_contact(prefix: str = "customer") -> dict:
    email = unique_email(prefix)
    return create_contact(email.split("@")[0], email)


def create_customer(name, contacts=[], primary_contact=None):
    if frappe.db.exists("HD Customer", name):
        frappe.delete_doc("HD Customer", name, force=True)

    customer = frappe.get_doc(
        {
            "doctype": "HD Customer",
            "customer_name": name,
            "primary_contact": primary_contact,
        }
    )

    for c in contacts:
        customer.append("contacts", c)
    return customer.insert()


def get_or_make_user(email: str, **values):
    """A user's ID is not their email, so they are found by email."""
    if name := get_user_by_email(email) or frappe.db.exists("User", email):
        return frappe.get_doc("User", name)
    values.setdefault("first_name", email.split("@")[0])
    values.setdefault("send_welcome_email", 0)
    return frappe.get_doc(doctype="User", email=email, **values).insert(
        ignore_permissions=True
    )


def create_user(email: str):
    """Create (or fetch) a plain User with no helpdesk roles."""
    return get_or_make_user(email)


def make_organization(label: str) -> tuple:
    """Returns `(customer, owner, manager, member)`."""
    prefix = label.lower().replace(" ", "-")
    owner, manager, member = (
        create_contact(f"{label} {role}", unique_email(f"{prefix}-{role.lower()}"))
        for role in ("Owner", "Manager", "Member")
    )
    customer = create_customer(
        unique_name(f"Test {label}"),
        [
            {"contact_name": owner["contact"]},
            {"contact_name": manager["contact"], "is_manager": 1},
            {"contact_name": member["contact"]},
        ],
        primary_contact=owner["contact"],
    )
    return customer, owner, manager, member


def make_invitation(email: str, customer: str, contact: str | None = None):
    return frappe.get_doc(
        doctype="User Invitation",
        email=email,
        roles=[{"role": "HD Customer"}],
        app_name="helpdesk",
        redirect_to_path=CUSTOMER_PORTAL_ROOT,
        customer=customer,
        contact=contact,
    ).insert(ignore_permissions=True)


def get_invitation(email: str):
    """Return the helpdesk User Invitation raised for an email, if any."""
    return frappe.db.get_value(
        "User Invitation",
        {"email": email, "app_name": "helpdesk"},
        ["name", "customer", "contact"],
        as_dict=True,
    )


def get_organization_members(customer: str) -> dict:
    from helpdesk.api.customer import get_organization

    return {
        member["contact"]: member
        for member in get_organization(customer)["members"]
        if member.get("contact")
    }


def get_organization_card(customer: str) -> dict:
    from helpdesk.api.customer import get_portal_account

    return next(
        organization
        for organization in get_portal_account()["organizations"]
        if organization["name"] == customer
    )


def delete_invitations(email: str) -> None:
    frappe.set_user("Administrator")
    names = frappe.get_all(
        "User Invitation", {"email": email, "app_name": "helpdesk"}, pluck="name"
    )
    for name in names:
        frappe.delete_doc("User Invitation", name, force=True)


def update_role_in_customer(customer, contact, role="HD Customer", is_primary=False):
    frappe.set_user("Administrator")
    is_manager = True if role == "HD Customer Manager" else False

    for c in customer.get("contacts", []):
        if c.get("contact_name") != contact:
            continue
        c.is_manager = is_manager

    if is_primary:
        customer.primary_contact = contact

    customer.save()


def add_contact_in_customer(customer, contact, is_manager=False, is_primary=False):
    frappe.set_user("Administrator")
    customer.append(
        "contacts",
        {"contact_name": contact, "is_manager": is_manager},
    )
    if is_primary:
        customer.primary_contact = contact

    customer.save()


def cleanup_contact_users(contacts, customers=[]):
    frappe.set_user("Administrator")
    for contact in contacts:
        contact_name = contact.get("contact")
        user = contact.get("user")
        user_email = get_email_address(user) if user else None

        # remove from any customer
        linked_customers = get_customers(contact=contact_name)
        for customer in linked_customers:
            customer_doc = frappe.get_doc("HD Customer", customer)
            customer_doc.contacts = [
                c
                for c in customer_doc.contacts
                if c.get("contact_name") != contact_name
            ]
            customer_doc.save()

        if user and frappe.db.exists("User", user):
            frappe.delete_doc("User", user, force=True)

        existing = (
            frappe.db.get_all("Contact", filters={"email_id": user_email}, pluck="name")
            if user_email
            else []
        )
        for c in existing:
            frappe.delete_doc("Contact", c, force=True)

    for c in customers:
        if frappe.db.exists("HD Customer", c):
            frappe.delete_doc("HD Customer", c, force=True)
        if frappe.db.exists("HD Customer", c):
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)


def make_team(team_name, members=[], disabled=False):
    """Create an HD Team with optional members. A default agent is created if no members are provided."""
    if not members:
        members = [make_agent("default_team_agent@example.com")]

    # The team's auto-created Assignment Rule lands in the cached doctype map,
    # which a test rollback cannot undo; re-sync the cache when that happens.
    frappe.db.after_rollback.add(
        lambda: clear_doctype_map("Assignment Rule", "HD Ticket")
    )

    if frappe.db.exists("HD Team", team_name):
        team = frappe.get_doc("HD Team", team_name)
        team.disabled = disabled
        team.users = []
        for member in members:
            team.append("users", {"user": member})
        team.save(ignore_permissions=True)
        return team

    # Create new team - this will trigger after_insert which creates assignment rule
    team = frappe.get_doc(
        {
            "doctype": "HD Team",
            "team_name": team_name,
        }
    )
    for member in members:
        team.append("users", {"user": member})
    team.disabled = disabled
    team.insert(ignore_permissions=True)
    return team


def upload_test_file(file_name: str) -> str:
    """Upload an image from desk/public/ as a standalone private File, returning its name."""
    file_path = frappe.get_app_path("helpdesk", "..", "desk", "public", file_name)
    with open(file_path, "rb") as f:
        content = f.read()
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "is_private": 1,
            "content": content,
        }
    ).insert(ignore_permissions=True)
    return file_doc.name


def make_notification_log(name: str, ticket: str, user: str, **values) -> None:
    """Write a Notification Log row straight to the table under a fixed name.

    Inserted rather than raised through the real producers so a test can state
    the exact type, app and read flag it needs.
    """
    frappe.db.delete("Notification Log", {"name": name})
    doc = frappe.new_doc("Notification Log")
    doc.name = name
    doc.update(
        {
            "for_user": user,
            "from_user": user,
            "document_type": "HD Ticket",
            "document_name": ticket,
            "subject": "seeded notification",
            "read": 0,
            **values,
        }
    )
    doc.db_insert()


def unique_name(prefix: str) -> str:
    """`prefix` plus a random suffix, for records that must not clash across tests."""
    return f"{prefix}-{frappe.generate_hash(length=8)}"


def unique_email(prefix: str) -> str:
    """A random example.com address starting with `prefix`."""
    return f"{unique_name(prefix)}@example.com"


def make_agent_manager(prefix: str = "agent-manager") -> str:
    """Create an agent with a unique email and the Agent Manager role, returning the user name."""
    manager = create_agent(unique_email(prefix)).name
    frappe.get_doc("User", manager).add_roles("Agent Manager")
    return manager


def make_article(
    title: str | None = None,
    status: str = "Published",
    category: str | None = None,
    visibility: str | None = "Public",
    **values,
) -> str:
    """Public by default; `visibility=None` keeps the field's default."""
    title = title or unique_name("Test Article")
    return (
        frappe.get_doc(
            {
                "doctype": "HD Article",
                "title": title,
                "content": f"<p>{title}</p>",
                "status": status,
                "category": category,
                "visibility": visibility,
                **values,
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


def make_article_feedback(article: str, feedback: int) -> None:
    """Record Administrator's feedback on an article (1 like, 2 dislike)."""
    frappe.get_doc(
        {
            "doctype": "HD Article Feedback",
            "user": "Administrator",
            "article": article,
            "feedback": feedback,
        }
    ).insert(ignore_permissions=True)


def make_search_hit(article: str, section: str = "intro") -> frappe._dict:
    """A search index hit shaped like helpdesk.search.search items."""
    name = f"{article}#{section}"
    return frappe._dict(id=f"HD Article:{name}", name=name, subject=article)


def make_search_page(*hits: frappe._dict) -> list[dict]:
    """A helpdesk.search.search result holding the given article hits."""
    return [{"title": "Articles", "items": list(hits)}]


def make_assignment_rule(
    name: str, document_type: str, users: list[str] | None = None
) -> str:
    """A disabled rule, so it never enters the live assignment rule cache."""
    rule = frappe.get_doc(
        {
            "doctype": "Assignment Rule",
            "name": name,
            "assignment_rule_name": name,
            "document_type": document_type,
            "description": "Test assignment rule",
            "assign_condition": "status == 'Open'",
            "rule": "Round Robin",
            "priority": 2,
            "disabled": 1,
            "assignment_days": [{"day": "Monday"}],
            "users": [{"user": user} for user in users or []],
        }
    ).insert(ignore_permissions=True)
    return rule.name


def make_todo(ticket: str, user: str, creation: str | None = None) -> str:
    """Open a ToDo for `user` on `ticket`, optionally backdated to `creation`."""
    todo = frappe.get_doc(
        {
            "doctype": "ToDo",
            "allocated_to": user,
            "reference_type": "HD Ticket",
            "reference_name": ticket,
            "description": "Assigned in test",
        }
    ).insert(ignore_permissions=True)
    if creation:
        frappe.db.set_value(
            "ToDo", todo.name, "creation", creation, update_modified=False
        )
    return todo.name


def make_default_view(
    user: str, columns: list | None = None, rows: list | None = None
) -> None:
    """Replace `user`'s default HD Ticket list view with one of the given columns and rows."""
    delete_default_views(user)
    frappe.get_doc(
        {
            "doctype": "HD View",
            "dt": "HD Ticket",
            "user": user,
            "is_default": 1,
            "columns": frappe.as_json(columns or []),
            "rows": frappe.as_json(rows or []),
        }
    ).insert(ignore_permissions=True)


def delete_default_views(user: str) -> None:
    """Delete `user`'s default HD Ticket list views."""
    frappe.db.delete("HD View", {"user": user, "dt": "HD Ticket", "is_default": 1})


def make_tagged_ticket(team: str, created_on: str, *tags: str):
    """A ticket for `team` created at `created_on`, carrying the given tags."""
    with freeze_time(created_on):
        ticket = make_ticket(subject="Tag chart", agent_group=team)
    for tag in tags:
        ticket.add_tag(tag)
    return ticket


def make_email_account(**overrides: Any) -> str:
    """An Email Account on example.com's servers, with a unique name and address.

    Patch EmailServer first, or it tries to log in to the mail server.
    """
    suffix = frappe.generate_hash(length=6)
    account = frappe.get_doc(
        {
            "doctype": "Email Account",
            "email_account_name": f"Support {suffix}",
            "email_id": f"support-{suffix}@example.com",
            "password": "app-password",
            "email_server": "imap.example.com",
            "smtp_server": "smtp.example.com",
            "use_imap": 1,
            "use_ssl": 1,
            "imap_folder": [{"folder_name": "INBOX", "append_to": "HD Ticket"}],
            "enable_incoming": 1,
            "enable_outgoing": 1,
            **overrides,
        }
    )
    return account.insert().name


def make_inbox(**overrides: Any) -> str:
    """An incoming Email Account that can be saved without a mail server."""
    with patch.object(EmailServer, "connect", return_value=True):
        return make_email_account(**overrides)


def make_raw_mail(sender: str, headers: str = "") -> str:
    """A plain-text sales mail from `sender`, with a fresh Message-ID and `headers`."""
    message_id = frappe.generate_hash(length=12)
    return (
        f"Message-ID: <{message_id}@example.com>\nFrom: {sender}\n"
        f"{headers}Subject: Cheap licences {message_id}\n\nBuy now.\n"
    )


def make_sent_ticket_communication(ticket) -> str:
    """A reply sent on `ticket`; return its Message-ID, for mail answering it."""
    message_id = f"sent-{ticket.name}@{frappe.local.site}"
    frappe.get_doc(
        {
            "doctype": "Communication",
            "sent_or_received": "Sent",
            "subject": f"Re: {ticket.subject}",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket.name,
            "message_id": message_id,
        }
    ).insert(ignore_permissions=True)
    return message_id


def pull_mail(account: str, *raws: str | bytes) -> list:
    """The mails an Email Account hands on to tickets when its server holds `raws`."""
    # imported here: this module of frappe's holds test cases
    from frappe.email.doctype.email_account import test_email_account

    uids = [str(uid).encode() for uid in range(1, len(raws) + 1)]
    messages = [raw.encode() if isinstance(raw, str) else raw for raw in raws]
    inbox = {"latest_messages": messages, "uid_list": uids}
    # a mail that cannot be read commits, which would outlive the test's rollback
    with (
        patch.object(frappe.db, "commit"),
        patch.object(EmailServer, "connect", return_value=True),
    ):
        return test_email_account.TestEmailAccount.mocked_get_inbound_mails(
            frappe.get_doc("Email Account", account), {'"INBOX"': inbox}
        )


def receive_mail(account: str, *raws: str | bytes) -> list:
    """The Communications an Email Account files for `raws`, as its scheduled pull does."""
    return [mail.process() for mail in pull_mail(account, *raws)]


def get_linked_email_accounts(user: str) -> set[str]:
    """The Email Accounts linked to a user through their User Emails table."""
    return set(
        frappe.get_all("User Email", filters={"parent": user}, pluck="email_account")
    )


def get_user_roles(user: str) -> list[str]:
    """A user's Has Role rows, duplicates included (unlike frappe.get_roles)."""
    return frappe.get_all(
        "Has Role", filters={"parent": user, "parenttype": "User"}, pluck="role"
    )


def get_granted_rights(role: str) -> set[tuple]:
    """(doctype, permlevel, right, if_owner) for every right the role's DocPerms grant."""
    perms = frappe.get_all(
        "DocPerm", {"role": role}, ["parent", "permlevel", "if_owner", *rights]
    )
    return {
        (p.parent, p.permlevel, r, p.if_owner) for p in perms for r in rights if p[r]
    }


def show_only_banners(*banners: str):
    """Turn on exactly `banners` in HD Settings and turn every other banner off."""
    for banner, flag in BANNERS.items():
        frappe.db.set_single_value("HD Settings", flag, int(banner in banners))


def fake_cloud_settings(trial: dict | None) -> MagicMock:
    """Stand-in for Frappe's Cloud Settings on a v2 site whose billing reports `trial`."""
    cloud_settings = MagicMock()
    cloud_settings.is_cloud_settings_enabled.return_value = True
    cloud_settings.get_billing.return_value = {"trial": trial}
    return cloud_settings


def as_v2_site():
    """Site config that makes `is_v2_site()` true, as a Frappe Cloud v2 bench writes it."""
    return patch.dict(
        frappe.local.conf,
        {"pilot_endpoint": "https://pilot.example.com", "pilot_auth_token": "test"},
    )


def as_non_v2_site():
    """Site config without pilot credentials, so `is_v2_site()` is false."""
    return patch.dict(
        frappe.local.conf, {"pilot_endpoint": None, "pilot_auth_token": None}
    )


def dismiss_banner_as(user: str, banner: str) -> MagicMock:
    """Dismiss `banner` as `user`, returning the realtime publisher mock."""
    previous_user = frappe.session.user
    frappe.set_user(user)
    try:
        with patch("frappe.publish_realtime") as publish_realtime:
            dismiss_banner(banner)
    finally:
        frappe.set_user(previous_user)
    return publish_realtime


def ticket_pings(publish_realtime: MagicMock) -> set[str]:
    return {
        call.kwargs["user"]
        for call in publish_realtime.call_args_list
        if call.args
        and call.args[0] == "helpdesk:ticket-update"
        and call.kwargs.get("user")
        and not call.kwargs.get("room")
    }


def make_assigned_ticket(agent: str, subject: str, status: str | None = None):
    """A ticket that has been responded to and is assigned to `agent`, so dashboard
    queries filtered by that agent only see the tickets a test creates."""
    ticket = make_ticket(subject=subject)
    ticket.reload()
    ticket.first_responded_on = now_datetime()
    if status:
        ticket.status = status
    ticket.save()
    frappe.db.set_value("HD Ticket", ticket.name, "_assign", json.dumps([agent]))
    return ticket


def get_number_cards(agent: str, from_date: str, to_date: str) -> dict[str, dict]:
    """dashboard number cards for tickets assigned to `agent`, keyed by title"""
    filters = frappe._dict(from_date=from_date, to_date=to_date, agent=agent)
    cards = HelpdeskDashboard(filters).get_number_card_data()
    return {card["title"]: card for card in cards}


WHATSAPP_PACKAGE = "helpdesk.integrations.whatsapp"
WHATSAPP_GET_MESSAGES = "helpdesk.integrations.whatsapp.api.get_messages"

# every Graph API call the whatsapp app makes goes through these
META_REQUEST = "whatsapp.whatsapp.api.whatsapp.WhatsApp._request"
META_UPLOAD = "whatsapp.whatsapp.api.whatsapp.WhatsApp.upload_media"

requires_whatsapp = unittest.skipUnless(
    is_whatsapp_installed(), "needs the whatsapp app"
)


def make_whatsapp_account(**values) -> str:
    """Insert an Active WA Account and return its name."""
    doc = frappe.get_doc(
        {
            "doctype": "WA Account",
            "account_name": f"Test {random_string(6)}",
            "phone_id": random_string(10),
            "business_id": random_string(10),
            "status": "Active",
            "access_token": "test-token",
            "app": APP,
            "append_to": TICKET_DOCTYPE,
            **values,
        }
    )
    return doc.insert(ignore_permissions=True).name


def receive_message(
    sender: str, text: str, account: str, profile_name: str = "Test Customer", **msg
) -> Document:
    """Deliver a text the way Meta's webhook does, and return the stored WA Message."""
    from whatsapp.whatsapp.webhook import _create_incoming_message

    message = {
        "from": sender,
        "id": f"wamid.{random_string(16)}",
        "type": "text",
        "text": {"body": text},
        **msg,
    }
    _create_incoming_message(message, account, {"name": profile_name})
    return frappe.get_doc("WA Message", {"message_id": message["id"]})


def press_button(sender: str, account: str, prompt: str, button_id: str) -> Document:
    """Answer an interactive message by pressing one of its buttons, as WhatsApp sends it."""
    prompt_doc = frappe.get_doc("WA Message", prompt)
    title = next(
        row.title
        for row in prompt_doc.interactive_buttons
        if row.button_id == button_id
    )
    return receive_message(
        sender,
        "",
        account,
        type="interactive",
        interactive={"button_reply": {"id": button_id, "title": title}},
        context={"id": prompt_doc.message_id},
    )


def react_to(sender: str, account: str, message_id: str, emoji: str) -> Document:
    return receive_message(
        sender,
        "",
        account,
        type="reaction",
        reaction={"emoji": emoji, "message_id": message_id},
    )


@contextmanager
def mock_meta() -> Iterator[MagicMock]:
    """Patch the Graph API so sends and number lookups never leave the test."""
    with (
        patch(META_REQUEST, side_effect=meta_response) as request,
        patch(META_UPLOAD, side_effect=lambda *args: {"id": random_string(12)}),
    ):
        yield request


def meta_response(method: str, endpoint: str, **kwargs) -> dict:
    # a fresh id per send, so replies and reactions find the right message
    if method == "POST" and endpoint.endswith("/messages"):
        return {"messages": [{"id": f"wamid.{random_string(16)}"}]}
    return {}


def make_whatsapp_template(**values) -> str:
    """Store an Approved WA Template for tickets without registering it with Meta."""
    name = f"test_{random_string(8).lower()}"
    doc = frappe.get_doc(
        {
            "doctype": "WA Template",
            "template_label": name,
            "template_name": name,
            "message": "Hello, your ticket is {{subject}}",
            "status": "Approved",
            "template_type": "Utility",
            "reference_doctype": "HD Ticket",
            "template_variables": [
                {
                    "variable_name": "subject",
                    "variable_example": "Order late",
                    "variable_field": "subject",
                }
            ],
            **values,
        }
    )
    doc.flags.from_sync = True
    return doc.insert(ignore_permissions=True).name


def make_number() -> str:
    """A random valid Indian mobile number in WhatsApp's format, without the plus."""
    return f"9198{random.randint(10**7, 10**8 - 1)}"


def sent_payloads(meta: MagicMock) -> list[dict]:
    """The message payloads posted to Meta, oldest first."""
    return [
        call.kwargs["json"]
        for call in meta.call_args_list
        if call.args[0] == "POST" and call.args[1].endswith("/messages")
    ]


def get_whatsapp_app_api(method: str):
    """The whatsapp app's messages endpoint `method`, imported late so the module loads without the app."""
    from whatsapp.whatsapp.api import messages

    return getattr(messages, method)


@contextmanager
def as_request(cmd: str, **form) -> Iterator[None]:
    """Run as a request to `cmd`, which is what the access guard reads."""
    with patch.dict(frappe.form_dict, {"cmd": cmd, **form}):
        yield


def refuse_sends(method: str, endpoint: str, **kwargs) -> dict:
    """A fake Meta that refuses every message send and answers the rest."""
    if method == "POST" and endpoint.endswith("/messages"):
        raise requests.HTTPError("Meta refused the message")
    return meta_response(method, endpoint, **kwargs)


def make_inbound_account() -> "frappe.model.document.Document":
    """Insert an Email Account that appends incoming mail to HD Ticket."""
    return frappe.get_doc(
        doctype="Email Account",
        email_account_name=f"WhatsApp Guard {frappe.generate_hash(length=6)}",
        email_id=f"guard-{frappe.generate_hash(length=6)}@example.com",
        append_to="HD Ticket",
    ).insert(ignore_permissions=True)


def raw_mail(headers: str) -> str:
    """A raw customer email with the extra `headers`, for Email Account inbound tests."""
    return (
        "From: Mail Customer <mail.customer@example.com>\n"
        "To: support@example.com\n"
        f"{headers}\n"
        f"Message-ID: <{frappe.generate_hash()}@example.com>\n"
        "Content-Type: text/plain\n\n"
        "Any update on my order?\n"
    )


def get_ticket_communications(ticket: str) -> list[str]:
    """Names of the ticket's Communications."""
    return frappe.get_all(
        "Communication",
        filters={"reference_doctype": "HD Ticket", "reference_name": ticket},
        pluck="name",
    )


def relink_to_contact(doc, method: str | None = None) -> None:
    """Stands in for CRM's validate, which links messages to its own records."""
    doc.reference_doctype, doc.reference_docname = "Contact", "Anyone"


def send_whatsapp_message(ticket: str, message: str) -> str:
    """Send `message` through the whatsapp app to the ticket's WhatsApp contact; returns the WA Message."""
    from whatsapp.whatsapp.api.messages import send_message as send

    to = frappe.db.get_value("WA Message", {"reference_docname": ticket}, "to")
    return send(to, message, reference_doctype="HD Ticket", reference_docname=ticket)


def read_whatsapp_thread(ticket: str) -> dict:
    """The ticket's WhatsApp thread, read through the portal endpoint."""
    # set_user clears the request form, so set the endpoint per call
    with as_request(WHATSAPP_GET_MESSAGES):
        return get_messages(ticket)


def update_whatsapp_status(status: dict, account: str) -> None:
    """Apply a Meta delivery status webhook entry to the account's messages."""
    from whatsapp.whatsapp.webhook import _update_message_status

    _update_message_status(status, account)


def customer_pings(publish, user: str) -> int:
    """How many ticket-update events the mocked `publish` sent to `user`."""
    return sum(
        1
        for call in publish.call_args_list
        if call.args[0] == "helpdesk:ticket-update" and call.kwargs.get("user") == user
    )


def call_through_gate(cmd: str) -> None:
    """Run the block_endpoints gate as a request to `cmd` would."""
    with patch.dict(frappe.form_dict, {"cmd": cmd}):
        return authenticate()


@contextmanager
def fresh_test_modules() -> Iterator[None]:
    """Re-import the WhatsApp test modules and this module from scratch, putting the loaded ones back afterwards."""
    loaded = {
        name: module
        for name, module in sys.modules.items()
        # this module too: requires_whatsapp is decided when it is imported
        if name.startswith(f"{WHATSAPP_PACKAGE}.test") or name == __name__
    }
    with patch.dict(sys.modules):
        for name in loaded:
            del sys.modules[name]
        yield
    for name, module in loaded.items():
        parent, child = name.rsplit(".", 1)
        setattr(sys.modules[parent], child, module)


@contextmanager
def without_whatsapp() -> Iterator[None]:
    """Pretend the whatsapp app is not installed: gone from the app list, its doc events unhooked."""
    apps = [app for app in frappe.get_installed_apps() if app != WHATSAPP_APP]
    hooks = {
        doctype: {
            event: [m for m in methods if not m.startswith(f"{WHATSAPP_APP}.")]
            for event, methods in events.items()
        }
        for doctype, events in frappe.get_doc_hooks().items()
    }
    with (
        patch("frappe.get_installed_apps", return_value=apps),
        patch.object(frappe.local, "doc_events_hooks", hooks),
    ):
        yield


def whatsapp_test_classes() -> list[type]:
    """Every test class in the WhatsApp test package, freshly imported."""
    package = importlib.import_module(f"{WHATSAPP_PACKAGE}.tests")
    modules = [
        importlib.import_module(f"{WHATSAPP_PACKAGE}.tests.{info.name}")
        for info in pkgutil.iter_modules(package.__path__)
    ]
    return [
        value
        for module in modules
        for value in vars(module).values()
        if isinstance(value, type)
        and issubclass(value, unittest.TestCase)
        and value.__module__ == module.__name__
    ]


def get_ticket_source_options() -> list[str]:
    """The HD Ticket source field's options, from fresh meta."""
    frappe.clear_cache(doctype="HD Ticket")
    return frappe.get_meta("HD Ticket").get_field("source").options.split("\n")


@requires_whatsapp
class WhatsAppIncomingTestCase(IntegrationTestCase):
    """Base for WhatsApp intake tests: a fresh account and number per test, with Meta mocked."""

    def setUp(self) -> None:
        self.meta = self.enterContext(mock_meta())
        self.account = make_whatsapp_account()
        self.number = make_number()

    def tearDown(self) -> None:
        frappe.set_user("Administrator")
        frappe.db.rollback()

    def receive(
        self, text: str, number: str | None = None, account: str | None = None, **msg
    ):
        return receive_message(
            number or self.number, text, account or self.account, **msg
        )

    def press(self, button: str):
        return press_button(self.number, self.account, self.prompts()[-1].name, button)

    def create_new_ticket(self) -> str:
        """Press Create new ticket and return the ticket it opened, which its answer isn't on."""
        self.press(NEW_TICKET_BUTTON)
        return frappe.get_last_doc("HD Ticket", {"contact": self.contact()}).name

    def contact(self) -> str:
        message = frappe.get_last_doc(
            "WA Message", {"to": self.profile(), "direction": "Incoming"}
        )
        return frappe.db.get_value("HD Ticket", message.reference_docname, "contact")

    def profile(self) -> str:
        return frappe.db.get_value(
            "WA Profile",
            {"phone_number": f"+{self.number}", "whatsapp_account": self.account},
        )

    def prompts(self) -> list:
        return frappe.get_all(
            "WA Message",
            filters=[
                ["WA Message", "direction", "=", "Outgoing"],
                ["WA Message", "to", "=", self.profile()],
                ["WA Message Interactive Button", "button_id", "=", NEW_TICKET_BUTTON],
            ],
            fields=["name", "reference_docname"],
            order_by="creation asc",
        )

    @staticmethod
    def ticket_of(message) -> str:
        return message.reference_docname

    @staticmethod
    def close(ticket: str) -> str:
        doc = frappe.get_doc("HD Ticket", ticket)
        doc.status = "Closed"
        doc.save()
        return ticket

    @staticmethod
    def make_contact(email: str, phone: str, primary_field: str) -> str:
        contact = frappe.get_doc({"doctype": "Contact", "first_name": "Known"})
        contact.add_email(email, is_primary=1)
        contact.add_phone(phone, **{primary_field: 1})
        return contact.insert(ignore_permissions=True).name

    @staticmethod
    def clear_assignment_rule_cache() -> None:
        from frappe.cache_manager import clear_doctype_map

        clear_doctype_map("Assignment Rule", "HD Ticket")


def tag_apps(tag: str) -> list[str]:
    """apps listed in the Tag App rows of `tag`"""
    return frappe.get_all(
        "Tag App", filters={"parenttype": "Tag", "parent": tag}, pluck="app_name"
    )


def comment_contents(ticket: str, comment_type: str) -> list[str]:
    """contents of the `comment_type` comments on HD Ticket `ticket`"""
    return frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "comment_type": comment_type,
        },
        pluck="content",
    )


def make_suspended_email(
    headers: str = "Auto-Submitted: auto-generated\n",
    sender: str = "Alerts <alerts@example.com>",
    subject: str = "Disk almost full",
    to: str = "Support <support@example.com>",
    raw: str | bytes | None = None,
    email_account: str | None = None,
) -> str:
    """A mail the inbox held back from tickets; return its Communication.

    `raw` replaces the whole message; the other header arguments then do nothing.
    """
    message_id = f"<{frappe.generate_hash(length=12)}@example.com>"
    raw = raw or (
        f"Message-ID: {message_id}\nFrom: {sender}\nTo: {to}\nSubject: {subject}\n"
        f"{headers}Content-Type: text/plain; charset=utf-8\n\nThe disk is 91% full.\n"
    )
    (communication,) = receive_mail(email_account or make_inbox(), raw)
    return communication.name


def get_suspended_email_names(filters: list | None = None) -> list[str]:
    """The names on the first page of suspended emails matching `filters`."""
    return [row.name for row in get_suspended_emails(filters)["data"]]


SHIFT_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")


def shift_monday_at(hour: int, minute: int = 0) -> datetime:
    """A moment on Monday 2025-01-06, the only workday of the shifts below."""
    return datetime(2025, 1, 6, hour, minute)


def make_shift(start: str, end: str, days: tuple[str, ...] = ("Monday",), **row) -> str:
    """`row` adds fields to every day, such as break_start and break_end."""
    return (
        frappe.get_doc(
            {
                "doctype": "HD Working Hours",
                "working_hours_name": unique_name("Shift"),
                "hours": [
                    {"workday": day, "start_time": start, "end_time": end, **row}
                    for day in days
                ],
            }
        )
        .insert()
        .name
    )


def link_shifts(agent: str, *shifts: str):
    doc = frappe.get_doc("HD Agent", {"user": agent})
    doc.set("working_hours", [{"working_hours": shift} for shift in shifts])
    doc.save(ignore_permissions=True)


def set_agent_shifts(test: IntegrationTestCase, value: int):
    """Set the "Enable agent shifts" switch; the cleanup puts the site's old value back."""
    old = frappe.db.get_single_value("HD Settings", "enable_agent_shifts")
    frappe.db.set_single_value("HD Settings", "enable_agent_shifts", value)
    test.addCleanup(
        frappe.db.set_single_value, "HD Settings", "enable_agent_shifts", old
    )


def team_of_rule(rule) -> str:
    return frappe.db.get_value("HD Team", {"assignment_rule": rule.name})


def open_assignee(ticket: str) -> str | None:
    return next(
        iter(
            frappe.get_all(
                "ToDo",
                filters={"reference_name": ticket, "status": "Open"},
                pluck="allocated_to",
            )
        ),
        None,
    )


def make_working_hours(rows: list[tuple], insert: bool = True):
    """rows: (workday, start, end) or (workday, start, end, break_start, break_end)."""
    keys = ("workday", "start_time", "end_time", "break_start", "break_end")
    doc = frappe.get_doc(
        {
            "doctype": "HD Working Hours",
            "working_hours_name": unique_name("Shift"),
            "hours": [dict(zip(keys, row)) for row in rows],
        }
    )
    return doc.insert() if insert else doc


def week_moment(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment `day` days after MONDAY."""
    return datetime(2025, 1, 6 + day, hour, minute)


def linked_hours(agent: str) -> list[str]:
    return [
        row.working_hours for row in frappe.get_doc("HD Agent", agent).working_hours
    ]


def set_sla_working_hours(sla, links):
    sla.working_hours = []
    for name in links:
        sla.append("working_hours", {"working_hours": name})
    return sla


def make_working_hours_from_rows(rows, name=None, holiday_list=None):
    return frappe.get_doc(
        {
            "doctype": "HD Working Hours",
            "working_hours_name": name or f"Shift {frappe.generate_hash(length=8)}",
            "holiday_list": holiday_list,
            "hours": rows,
        }
    ).insert()


def add_old_sla_day_rows(sla_name: str, rows: list[dict]):
    """Rows of the removed day table, which the patch still reads."""
    for idx, row in enumerate(rows, 1):
        frappe.get_doc(
            {
                "doctype": "HD Service Day",
                "parent": sla_name,
                "idx": idx,
                **OLD_ROWS,
                **row,
            }
        ).db_insert()


def get_sla_before_patch(name: str, holiday_list: str | None):
    """The policy with the clock it had before the patch: its day rows, off on its holidays."""
    sla = frappe.get_doc("HD Service Level Agreement", name)
    rows = frappe.get_all(
        "HD Service Day", filters={**OLD_ROWS, "parent": name}, fields=DAY_FIELDS
    )
    week = {
        row.workday: frappe.get_doc(
            {"doctype": "HD Service Day", **row}
        ).get_working_intervals()
        for row in rows
    }
    holidays = (
        {
            getdate(row.holiday_date)
            for row in frappe.get_doc("HD Service Holiday List", holiday_list).holidays
        }
        if holiday_list
        else set()
    )

    def get_intervals(day):
        if day in holidays:
            return []
        midnight = datetime.combine(day, time())
        weekday = get_weekdays()[day.weekday()]
        return [
            (midnight + start, midnight + end) for start, end in week.get(weekday, [])
        ]

    sla.get_intervals = get_intervals
    # the patch deleted the links, and the clock refuses a policy without any
    sla.get_linked_hours = lambda: ["old day rows"]
    return sla


def weekday_rows(start, end, break_start=None, break_end=None):
    return [
        {
            "workday": workday,
            "start_time": start,
            "end_time": end,
            "break_start": break_start,
            "break_end": break_end,
        }
        for workday in SHIFT_WEEKDAYS
    ]


def make_flow_model(title: str = "Helpdesk Test Model") -> str:
    """Insert an enabled Flow Model and return its name."""
    return (
        frappe.get_doc(
            doctype="Flow Model",
            title=title,
            model_id="openai/gpt-4o-mini",
            enabled=1,
        )
        .insert(ignore_permissions=True)
        .name
    )


def flow_answer(output: str, reason: str = "done"):
    """A FakeDaemon `answer`: one turn whose reply is `output`; reason "error" fails the run."""
    from frappe.flow.tests.test_fake_daemon import row, text

    def answer(seq, run_id, message):
        return [
            row(seq, "run_started", run_id=run_id),
            row(seq + 1, "user_message", content=message),
            row(seq + 2, "assistant_message", content=text(output)),
            row(seq + 3, "run_ended", reason=reason),
        ]

    return answer


def ticket_text_entry(
    kind: str = "customer_email",
    html: str = "Hello",
    author: str = "John Carter",
    **values,
) -> dict:
    """One plain-data entry for `helpdesk.ai.ticket_text.build_ticket_text`."""
    return {
        "kind": kind,
        "author": author,
        "date": "2025-12-05 10:00:00",
        "html": html,
        **values,
    }


def make_flow_run(agent: str, rating: str = "", comment: str | None = None) -> str:
    """A Completed Flow Run of `agent` in a new chat owned by the Helpdesk AI user,
    as a summary job leaves it. The agent needs a model."""
    from helpdesk.ai import ai_user

    user = frappe.session.user
    frappe.set_user(ai_user())
    try:
        session = frappe.get_doc(doctype="Flow Session", agent=agent).insert(
            ignore_permissions=True
        )
        return (
            frappe.get_doc(
                doctype="Flow Run",
                session=session.name,
                source="Manual",
                status="Completed",
                feedback_rating=rating,
                feedback_comment=comment,
            )
            .insert(ignore_permissions=True)
            .name
        )
    finally:
        frappe.set_user(user)

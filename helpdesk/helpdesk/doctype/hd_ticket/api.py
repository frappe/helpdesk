import json
from datetime import timedelta

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.model.document import get_controller
from frappe.rate_limiter import rate_limit
from frappe.utils import get_email_address, get_user_info_for_avatar, now_datetime
from frappe.utils.caching import redis_cache
from pypika import Order

from helpdesk.api.doc import handle_at_me_support
from helpdesk.api.ticket_analytics import user_ids
from helpdesk.helpdesk.doctype.hd_form_script.hd_form_script import get_form_script
from helpdesk.helpdesk.doctype.hd_settings.helpers import get_rendered_banner_msg
from helpdesk.helpdesk.doctype.hd_ticket.ticket_origin import TICKET_ORIGIN_FIELDS
from helpdesk.integrations.whatsapp.outgoing import get_first_agent_reply_on
from helpdesk.integrations.whatsapp.setup import WHATSAPP_SOURCE
from helpdesk.ticket_fields import TicketFields
from helpdesk.utils import agent_only, is_agent, parse_call_logs

TIMELINE_FIELDS = ("status",)


@frappe.whitelist(allow_website_user=True)
# far above anyone filling the form by hand; per user, since an office shares one IP
@rate_limit(limit=300, seconds=60, user_based=True)
# flake8: noqa
def new(doc: dict, attachments: list[dict] = [], origin: dict | None = None):
    """Create a ticket raised by the session user and return it.
    `doc` holds the ticket fields; `attachments` are the File records
    `upload_file` returned. Fields hidden from the caller are left out of the
    result. Needs create on HD Ticket; rate limited to 300 a minute per user."""
    _validate_attachments(attachments)
    doc["doctype"] = "HD Ticket"
    doc["source"] = "Portal"
    doc["attachments"] = attachments
    doc["raised_by"] = get_email_address()
    d = frappe.get_doc(doc)
    # only the portal sends an origin
    d.flags.ticket_origin = origin
    d.insert()
    return TicketFields().strip_hidden_fields(d.as_dict())


def _validate_attachments(attachments: list) -> None:
    """Attachments are the File records `upload_file` returned, looked up by name."""
    if all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in attachments):
        return
    frappe.throw(_("Attachments must be files uploaded with the ticket"))


@frappe.whitelist(methods=["GET"], allow_website_user=True)
def get_timeline_changes(name: str) -> list[dict]:
    """A ticket's status changes, oldest first, each with from, to, when and who.
    Who is a name and image only. Needs read on the ticket."""
    frappe.has_permission("HD Ticket", "read", name, throw=True)
    versions = frappe.get_all(
        "Version",
        filters={"ref_doctype": "HD Ticket", "docname": name},
        or_filters=[["data", "like", f'%"{field}"%'] for field in TIMELINE_FIELDS],
        fields=["owner", "creation", "data"],
        order_by="creation asc",
    )
    changes = []
    for version in versions:
        for field, old, new in frappe.parse_json(version.data).get("changed", []):
            if field in TIMELINE_FIELDS:
                changes.append(
                    {
                        "field": field,
                        "from": old,
                        "to": new,
                        "by": get_name_and_image(version.owner),
                        "on": version.creation,
                    }
                )
    return changes


def get_name_and_image(user: str) -> dict:
    """Customers see who changed the status, never their email."""
    info = get_user_info_for_avatar(user)
    return {"name": info["name"], "image": info["image"]}


@frappe.whitelist(allow_website_user=True)
def get_one(name: str):
    """A ticket with its conversation, as the customer portal's ticket page shows it.
    The ticket as this user may read it, its conversation, the contact card, the
    template rows, the form script and `overdue_by`. Marks the ticket seen by the
    caller."""
    frappe.has_permission("HD Ticket", "read", name, throw=True)
    fields = TicketFields()

    doc = frappe.get_doc("HD Ticket", name)
    # desk's getdoc does this; without it the portal list stays bold
    doc.add_seen()
    outside_hours_banner = get_outside_hours_banner(doc)
    overdue_by = doc.get_overdue_by()
    is_whatsapp = doc.source == WHATSAPP_SOURCE
    # validate_feedback's rule for a rating; it reads `source`, which the strip hides
    has_agent_replied = doc.has_agent_replied
    # strips permlevel fields the caller cannot read; no-op for agents
    doc.apply_fieldlevel_read_permissions()
    ticket = fields.strip_hidden_fields(doc.as_dict())
    # core caches comment and email snippets here; nothing in the SPA reads it
    ticket.pop("_comments", None)

    QBContact = frappe.qb.DocType("Contact")
    contact = (
        frappe.qb.from_(QBContact)
        .select(
            QBContact.email_id,
            QBContact.full_name,
            QBContact.image,
            QBContact.name,
        )
        .where(QBContact.name == ticket.contact)
        .run(as_dict=True)
    )
    contact = contact[0] if contact else contact_from_email(ticket.raised_by)

    return {
        **ticket,
        "communications": get_communications(name),
        # when, not who: customers can't read assignees; cancelled rows count
        "assigned_on": frappe.db.get_value(
            "ToDo",
            {"reference_type": "HD Ticket", "reference_name": name},
            "creation",
            order_by="creation asc",
        ),
        "contact": contact,
        # `customer` is already readable here; customers can't read HD Customer
        "customer_image": ticket.get("customer")
        and frappe.db.get_value("HD Customer", ticket.customer, "image"),
        "outside_hours_banner": outside_hours_banner,
        "overdue_by": overdue_by,
        "has_agent_replied": has_agent_replied,
        # `source` is internal; the page only needs to know which thread to show
        "is_whatsapp": is_whatsapp,
        # first_responded_on is also stamped by a status change
        "first_whatsapp_reply_on": (
            get_first_agent_reply_on(name) if is_whatsapp else None
        ),
        "template": {"fields": fields.get_form()},
        # the page decides, not the reader: an agent here sees the portal too
        "_form_script": get_form_script("HD Ticket", is_customer_portal=True),
    }


def contact_from_email(email: str | None) -> dict:
    """Stand-in card for a ticket with no contact. The email is all there is,
    and it is missing entirely when the reader cannot see `raised_by`."""
    return {
        "email_id": email,
        "name": (email or "").split("@")[0],
        "phone": "",
        "mobile_no": "",
        "image": "",
    }


def get_assignee(_assign: str):
    j = frappe.parse_json(_assign)
    if not j or len(j) < 1:
        return
    return get_user_info_for_avatar(j.pop())


def get_communications(ticket: str):
    if not frappe.has_permission("HD Ticket", "read", ticket):
        return []
    QBCommunication = frappe.qb.DocType("Communication")
    communications = (
        frappe.qb.from_(QBCommunication)
        .select(
            QBCommunication.bcc,
            QBCommunication.cc,
            QBCommunication.content,
            QBCommunication.creation,
            QBCommunication.communication_date,
            QBCommunication.name,
            QBCommunication.sender,
            QBCommunication.recipients,
            QBCommunication.subject,
            QBCommunication.delivery_status,
            QBCommunication.sent_or_received,
            QBCommunication.user,
        )
        .where(QBCommunication.reference_doctype == "HD Ticket")
        .where(QBCommunication.reference_name == ticket)
        .orderby(QBCommunication.creation, order=Order.asc)
        .run(as_dict=True)
    )
    sender_ids = user_ids([c.sender for c in communications if c.sender])
    for c in communications:
        if c.sent_or_received == "Sent" and c.user:
            c.author_id = c.user
        else:
            c.author_id = sender_ids.get(c.sender, c.sender)
    authors = {c.author_id for c in communications if c.author_id}
    agents = {author for author in authors if is_agent(author)}
    viewer_is_agent = is_agent()
    attachments = get_attachments_by_name(
        "Communication", [c.name for c in communications]
    )
    for c in communications:
        if not viewer_is_agent:
            # portal never shows recipients, so don't send them
            c.pop("recipients")
            c.pop("cc")
            c.pop("bcc")
        c.attachments = attachments.get(c.name, [])
        c.user = get_user_info_for_avatar(c.author_id)
        # by author role: agents may reply from the portal
        c.is_agent = c.pop("author_id") in agents
    return communications


def get_call_logs(ticket: str):
    linked_calls = frappe.db.get_all(
        "Dynamic Link",
        filters={"link_name": ticket, "parenttype": "TP Call Log"},
        pluck="parent",
    )

    calls = []

    for call in linked_calls:
        call = frappe.get_cached_doc(
            "TP Call Log",
            call,
            fields=[
                "name",
                "caller",
                "receiver",
                "duration",
                "type",
                "status",
                "from",
                "to",
                "recording_url",
                "creation",
            ],
        ).as_dict()

        calls.append(call)

    call_logs = parse_call_logs(calls)
    return call_logs


def get_attachments_by_name(doctype: str, names: list[str]) -> dict[str, list[dict]]:
    """One query for every document's files."""
    if not names:
        return {}
    files = frappe.get_all(
        "File",
        filters={"attached_to_doctype": doctype, "attached_to_name": ["in", names]},
        fields=["name", "file_url", "file_name", "attached_to_name"],
    )
    grouped = {}
    for file in files:
        grouped.setdefault(file.pop("attached_to_name"), []).append(file)
    return grouped


@redis_cache()
def get_attachments(doctype, name):
    QBFile = frappe.qb.DocType("File")

    return (
        frappe.qb.from_(QBFile)
        .select(QBFile.name, QBFile.file_url, QBFile.file_name)
        .where(QBFile.attached_to_doctype == doctype)
        .where(QBFile.attached_to_name == name)
        .run(as_dict=True)
    )


@frappe.whitelist(methods=["POST"], allow_website_user=True)
def export_tickets() -> None:
    """Download tickets as CSV or Excel, as Frappe's report export does.
    Takes its form arguments; the doctype is always HD Ticket, so the ticket
    permission query limits the rows to the ones the caller may read."""
    from frappe.desk.reportview import export_query

    frappe.form_dict.doctype = "HD Ticket"
    export_query()


@frappe.whitelist()
@agent_only
def merge_ticket(source: str, target: str):
    """Merge ticket `source` into `target`, closing `source` and marking it merged.
    Copies its comments, emails and files to the target, then posts a reply on
    the source, emailed to its customer, and a comment on the target linking the
    two. Agents with write on both."""
    # check if source and target exists
    if not frappe.db.exists("HD Ticket", source):
        frappe.throw(_("Source ticket does not exist"))
    if not frappe.db.exists("HD Ticket", target):
        frappe.throw(_("Target ticket does not exist"))
    if source == target:
        frappe.throw(_("Source and target ticket cannot be same"))
    if frappe.db.get_value("HD Ticket", source, "is_merged"):
        frappe.throw(_("Ticket #{0} is already merged").format(source))
    for name in (source, target):
        frappe.has_permission("HD Ticket", "write", doc=name, throw=True)
    if WHATSAPP_SOURCE in frappe.get_all(
        "HD Ticket", filters={"name": ("in", (source, target))}, pluck="source"
    ):
        frappe.throw(_("WhatsApp tickets cannot be merged"))
    # ticket_input imports this module
    from helpdesk.ai.summary import triggers

    with triggers.triggers_paused():
        controller = get_controller("HD Ticket")

        source_comments = frappe.get_all(
            "Comment",
            filters={"reference_doctype": "HD Ticket", "reference_name": source},
            pluck="name",
        )
        duplicate_list_retain_timestamp("Comment", source_comments, target, controller)

        source_communications = frappe.get_all(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": source},
            pluck="name",
        )
        duplicate_list_retain_timestamp(
            "Communication", source_communications, target, controller
        )

        source_attachments = frappe.get_all(
            "File",
            filters={"attached_to_doctype": "HD Ticket", "attached_to_name": source},
            pluck="name",
        )
        duplicate_list_retain_timestamp("File", source_attachments, target, controller)

        doc = frappe.get_doc("HD Ticket", source)

        doc.status = "Closed"
        doc.is_merged = 1
        doc.merged_with = target
        # the server owns the merge link; without this the permlevel reset drops it
        # and closes the source anyway, leaving nothing to say where it went
        doc.flags.ignore_permlevel_for_fields = ["is_merged", "merged_with"]
        doc.save()

        message = _(
            "This ticket (#{0}) has been merged with ticket <a href = '/helpdesk/tickets/{1}'>#{1}</a>."
        ).format(source, target)
        controller.reply_via_agent(
            doc,
            message=message,
        )

        # comment in target ticket that
        c = frappe.new_doc("Comment")
        c.comment_type = "Comment"
        c.reference_doctype = "HD Ticket"
        c.reference_name = target
        source_link = frappe.utils.get_url("/helpdesk/tickets/" + str(source))
        target_link = frappe.utils.get_url("/helpdesk/tickets/" + str(target))
        c.content = _(
            f"Ticket <a href={source_link}> #{source}</a>  has been merged with ticket #{target}."
        )
        c.save()
    triggers.after_move(target)


def duplicate_list_retain_timestamp(doctype, activities: list, target: str, controller):
    for activity in activities:
        attachments = get_attachments(
            "Comment",
            activity,
        )

        original_doc = frappe.get_doc(doctype, activity)

        duplicate_doc = frappe.copy_doc(original_doc)

        if doctype == "Communication":
            duplicate_doc.reference_name = target
            attachments = get_attachments(
                "Communication",
                activity,
            )

        elif doctype == "Comment":
            duplicate_doc.reference_name = target
            # the target keeps its own pins; a copied pin could break its cap and abort the merge
            duplicate_doc.is_pinned = 0
            attachments = get_attachments(
                "Communication",
                activity,
            )

        elif doctype == "File":
            duplicate_doc.attached_to_name = target

        duplicate_doc.insert(ignore_permissions=True)

        if doctype == "File":
            continue

        attachments = get_attachments(
            doctype,
            activity,
        )
        for attachment in attachments:
            controller.attach_file_with_doc(
                duplicate_doc,
                doctype,
                duplicate_doc.name,
                attachment["file_url"],
                attachment["file_name"],
            )

        frappe.db.set_value(
            duplicate_doc.doctype,
            duplicate_doc.name,
            {
                "creation": original_doc.creation,
                "modified": original_doc.modified,
                "owner": original_doc.owner,
                "modified_by": original_doc.modified_by,
            },
            update_modified=False,
        )


@frappe.whitelist()
@agent_only
def split_ticket(subject: str, communication_id: str):
    """Split a ticket at an email into a new ticket and return the new ticket's name.
    The new ticket copies the original with `subject`, status Open and no SLA, and
    takes that email and every later email, comment and file. Posts a reply on
    the original pointing to it, emailed to its customer. Agents with write on
    the original."""
    reference_doctype, ticket_id, communicaton_creation_time = frappe.db.get_value(
        "Communication",
        communication_id,
        ["reference_doctype", "reference_name", "creation"],
    ) or (None, None, None)
    if reference_doctype != "HD Ticket" or not ticket_id:
        frappe.throw(_("Email is not part of a ticket"), frappe.DoesNotExistError)
    frappe.has_permission("HD Ticket", "write", doc=ticket_id, throw=True)

    if frappe.db.get_value("HD Ticket", ticket_id, "source") == WHATSAPP_SOURCE:
        frappe.throw(_("WhatsApp tickets cannot be split"))
    from helpdesk.ai.summary import triggers

    with triggers.triggers_paused():
        ticket_doc = frappe.get_doc("HD Ticket", ticket_id)
        new_ticket = duplicate_ticket(ticket_doc, subject)

        # update emails
        frappe.db.set_value(
            "Communication",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": ticket_id,
                "creation": [">=", communicaton_creation_time],
            },
            "reference_name",
            new_ticket,
            update_modified=False,
        )

        # update comments
        frappe.db.set_value(
            "Comment",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": ticket_id,
                "creation": [">=", communicaton_creation_time],
            },
            "reference_name",
            new_ticket,
            update_modified=False,
        )

        # update attachments
        frappe.db.set_value(
            "File",
            {
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": ticket_id,
                "creation": [">=", communicaton_creation_time],
            },
            "attached_to_name",
            new_ticket,
            update_modified=False,
        )

        new_ticket_link = frappe.utils.get_url("/helpdesk/tickets/" + str(new_ticket))

        controller = get_controller("HD Ticket")
        controller.reply_via_agent(
            ticket_doc,
            message=_(
                "This ticket has been split to a new ticket. Please follow up on ticket <a href={0}>#{1}</a>."
            ).format(new_ticket_link, new_ticket),
        )
    triggers.after_split(ticket_id, new_ticket)

    # Email on the old ticket that it has been split to new_ticket
    return new_ticket


def duplicate_ticket(ticket_doc, subject):
    from copy import deepcopy

    new_ticket = deepcopy(ticket_doc)
    new_ticket.subject = subject
    new_ticket.status = "Open"
    new_ticket.ticket_split_from = ticket_doc.name
    new_ticket.description = None
    new_ticket.first_response_time = 0
    new_ticket.first_responded_on = None

    new_ticket.creation = now_datetime()
    new_ticket.opening_date = frappe.utils.nowdate()
    new_ticket.opening_time = frappe.utils.nowtime()

    new_ticket.is_merged = 0
    new_ticket.merged_with = None
    # an agent made it; where the customer started belongs to the original
    new_ticket.update(dict.fromkeys(TICKET_ORIGIN_FIELDS))

    if new_ticket.sla:
        new_ticket.sla = None
        new_ticket.agreement_status = "First Response Due"
        new_ticket.resolution_by = None
        new_ticket.service_level_agreement_creation = now_datetime()
        new_ticket.on_hold_since = None
        new_ticket.total_hold_time = None
        new_ticket.response_by = None
        new_ticket.response_date = None
        new_ticket.resolution_date = None
        new_ticket.resolution_time = None
        new_ticket.user_resolution_time = None

    new_ticket.insert(ignore_permissions=True)

    return new_ticket.name


@frappe.whitelist()
@agent_only
def get_ticket_customizations():
    """Every field the agent details tab may show, as this user may see it."""
    return {
        "fields": TicketFields().get_layout(),
        "_form_script": get_form_script("HD Ticket"),
    }


@frappe.whitelist()
# TODO: make it bette, on mount fetch only once and cache it
def get_navigation_tickets(ticket: str, current_view: str | None = None):
    """
    Get a list of tickets to navigate
    """

    filters = get_navigation_filters(ticket, current_view)
    order_by = get_navigation_order_by(current_view)

    try:
        tickets = frappe.get_list(
            "HD Ticket",
            pluck="name",
            filters=filters,
            order_by=order_by,
            limit=40,
        )

        # Extract just the ticket IDs
        ticket_ids = [ticket, *tickets]
        # print("\n\n", ticket_ids, "\n\n")
        return ticket_ids

    except Exception as e:
        frappe.log_error(f"Error in get_navigation_tickets: {str(e)}")
        # Return empty list if there's an error
        return []


def get_navigation_filters(ticket: str, current_view: str = None):
    conditions = _to_conditions(_get_view_filters(current_view))
    # Custom filter "__assigned_on" is not available in any doctype
    conditions = [c for c in conditions if c[0] != "__assigned_on"]
    conditions.append(["name", "!=", ticket])
    return handle_at_me_support(conditions)


def _get_view_filters(current_view: str | None) -> dict | list:
    filters = _parse_view_filters(
        frappe.get_value("HD View", current_view, "filters") if current_view else None
    )
    if filters:
        return filters
    return _parse_view_filters(
        frappe.db.get_value(
            "HD View",
            {"dt": "HD Ticket", "is_default": 1, "user": frappe.session.user},
            "filters",
        )
    )


def _parse_view_filters(raw) -> dict | list:
    if not raw:
        return []
    try:
        return (json.loads(raw) if isinstance(raw, str) else raw) or []
    except (json.JSONDecodeError, TypeError):
        return []


def _to_conditions(filters: dict | list) -> list:
    """Normalize dict filters (legacy saved views) to a list of conditions."""
    if isinstance(filters, dict):
        return [
            [key, *value] if isinstance(value, list) else [key, "=", value]
            for key, value in filters.items()
        ]
    return [c for c in filters if isinstance(c, list) and len(c) >= 3]


def get_navigation_order_by(view):
    if not view:
        order_by = frappe.get_value(
            "HD View",
            {"dt": "HD Ticket", "is_default": 1, "user": frappe.session.user},
            "order_by",
        )
    elif view:
        order_by = frappe.get_value("HD View", view, "order_by")

    if order_by:
        return order_by
    return "modified desc"


@frappe.whitelist()
def get_ticket_contact(ticket: str):
    """A ticket's contact: name, email, phone, mobile and image.
    A stand-in built from `raised_by` when it has none. Needs read on the ticket."""
    frappe.has_permission("HD Ticket", "read", ticket, throw=True)
    if not frappe.db.exists("HD Ticket", ticket):
        return None
    contact, raised_by = frappe.db.get_value(
        "HD Ticket", ticket, ["contact", "raised_by"]
    )
    if contact:
        data = frappe.db.get_value(
            "Contact",
            contact,
            ["name", "email_id", "phone", "mobile_no", "image"],
            as_dict=1,
        )
    else:
        data = contact_from_email(raised_by)
    return data


@frappe.whitelist()
def get_recent_similar_tickets(ticket: str):
    """Up to 4 recent tickets from the same customer or raiser, as `recent_tickets`.
    At most 2 by customer, newest first, never the ticket itself. `similar_tickets`
    is always empty. Needs read on the ticket."""
    frappe.has_permission("HD Ticket", "read", str(ticket), throw=True)
    if not frappe.db.exists("HD Ticket", ticket):
        return {"recent_tickets": [], "similar_tickets": []}

    recent_tickets = get_recent_tickets(ticket)
    # Update this with TextBlob or SQLite Vector Search
    similar_tickets = []
    # print('\n\n',recent_tickets,'\n\n')
    return {"recent_tickets": recent_tickets, "similar_tickets": similar_tickets}


def get_recent_tickets(ticket: str):
    fields = ["subject", "creation", "name", "status"]
    [raised_by, customer] = frappe.db.get_value(
        "HD Ticket", ticket, ["raised_by", "customer"]
    )
    org_tickets = []
    user_tickets = []
    if customer:
        org_tickets = (
            frappe.get_list(
                "HD Ticket",
                filters={
                    "name": ["!=", ticket],
                    "customer": customer,
                },
                fields=fields,
                order_by="creation desc",
                limit=2,
            )
            or []
        )

    if raised_by:
        # Exclude the current ticket and any already picked up as org tickets,
        # otherwise a ticket matching both `customer` and `raised_by` shows twice.
        excluded = [ticket] + [t.name for t in org_tickets]
        user_tickets = (
            frappe.get_list(
                "HD Ticket",
                filters={
                    "name": ["not in", excluded],
                    "raised_by": raised_by,
                },
                fields=fields,
                order_by="creation desc",
                limit=4 - len(org_tickets),
            )
            or []
        )
    return org_tickets + user_tickets


@frappe.whitelist()
def get_ticket_assignees(ticket: str) -> list[dict]:
    """A ticket's assignees; agent callers also get each one's image and availability.
    Anyone else gets names only. Needs read on the ticket."""
    frappe.has_permission("HD Ticket", "read", ticket, throw=True)
    assignee_names = json.loads(
        frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]"
    )
    if not assignee_names:
        return []
    # Presence details are for the agent desk only; customers get plain names.
    if not is_agent():
        return [{"name": name} for name in assignee_names]
    # Enrich each assignee with their agent status so the UI can show presence
    # without a separate lookup. Non-agent assignees fall back to just the name.
    agents = {
        agent.name: agent
        for agent in frappe.get_all(
            "HD Agent",
            filters={"name": ["in", assignee_names]},
            fields=[
                "name",
                "agent_name",
                "user_image",
                "availability",
                "availability_changed_on",
            ],
        )
    }
    return [agents.get(name, {"name": name}) for name in assignee_names]


def show_banner_next_day(ticket):
    """Show the banner until the first working day after the ticket was raised begins."""
    next_start = ticket.get_sla().get_next_working_day_start(ticket.creation)
    return next_start is None or now_datetime() <= next_start


def get_outside_hours_banner(ticket) -> dict:
    show_banner_settings = frappe.db.get_single_value(
        "HD Settings", "enable_outside_hours_banner"
    )
    if not show_banner_settings:
        return {"show": False}

    is_currently_outside = (
        ticket.is_currently_outside_working_hours()
        and ticket.raised_outside_working_hours
        and show_banner_next_day(ticket)
    )
    if is_currently_outside and not ticket.has_agent_replied:
        banner_data = get_rendered_banner_msg(ticket.name)

        return {"msg": banner_data.get("banner_msg"), "show": True}

    return {"show": False}

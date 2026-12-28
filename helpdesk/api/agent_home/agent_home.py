import json
from datetime import date, timedelta

import frappe
from dateutil.relativedelta import relativedelta
from frappe.query_builder import DocType
from frappe.query_builder.functions import Avg, Count, Function
from frappe.utils import add_months, today
from pypika import Case

from helpdesk.api.agent_home.utils import (
    calculate_percentage_change,
    get_default_agent_dashboard,
    get_ticket_count,
)
from helpdesk.api.analytics_utils import get_avg_time_metric
from helpdesk.utils import agent_only, format_time_difference


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_dashboard(reset_layout: bool = False):
    """The current agent's home dashboard layout, each chart filled with its data.
    Returns {layout, default_layout (JSON), dashboard_id}. Uses their saved layout, or
    the default one; `reset_layout` returns the default but keeps the saved one."""
    dashboard = frappe.db.exists("HD Field Layout", {"user": frappe.session.user})
    dashboard_id = None

    if not dashboard:
        layout = json.loads(get_default_agent_dashboard())
    else:
        dashboard = frappe.db.get_value(
            "HD Field Layout",
            {"user": frappe.session.user},
            ["name", "layout"],
        )
        if reset_layout:
            layout = json.loads(get_default_agent_dashboard())
        else:
            layout = json.loads(dashboard[1])
        dashboard_id = dashboard[0]

    for chart in layout:
        method_name = f"get_{chart['chart']}"
        if hasattr(frappe.get_attr("helpdesk.api.agent_home.agent_home"), method_name):
            method = getattr(
                frappe.get_attr("helpdesk.api.agent_home.agent_home"), method_name
            )
            chart["data"] = method()
        else:
            chart["data"] = None

    return {
        "layout": layout,
        "default_layout": get_default_agent_dashboard(),
        "dashboard_id": dashboard_id,
    }


def _resolve_window(period: str):
    """Returns (current_from, current_to, prev_from, prev_to) using a rolling
    window via date_diff (matches dashboard.py)."""
    periods = {
        "last 7 days": 7,
        "last week": 7,
        "last month": 30,
        "last 3 months": 90,
    }
    days = periods.get((period or "").lower(), 30)

    current_to = frappe.utils.nowdate()
    current_from = frappe.utils.add_days(current_to, -(days - 1))

    diff = frappe.utils.date_diff(current_to, current_from)
    if diff == 0:
        diff = 1
    previous_from = frappe.utils.add_days(current_from, -diff)
    previous_to = frappe.utils.add_days(current_from, -1)

    return current_from, current_to, previous_from, previous_to


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_agent_tickets(period: str = "last month"):
    """Daily counts of tickets assigned to the current agent, with total and % change.
    Counted by creation day, 0 for empty days, against the previous window of the same
    length. `period`: "last 7 days", "last week", "last month" or "last 3 months"; else
    30 days."""
    current_from, current_to, previous_from, previous_to = _resolve_window(period)

    def get_ticket_data(from_date, to_date):
        Ticket = DocType("HD Ticket")
        creation_date = Function("DATE", Ticket.creation)
        to_date_plus_one = Function(
            "DATE_ADD", to_date, frappe.qb.terms.PseudoColumn("INTERVAL 1 DAY")
        )

        result = (
            frappe.qb.from_(Ticket)
            .select(
                creation_date.as_("date"),
                Count(Ticket.name).as_("count"),
            )
            .where(Ticket.creation >= from_date)
            .where(Ticket.creation < to_date_plus_one)
            .where(
                Function(
                    "JSON_SEARCH", Ticket._assign, "one", frappe.session.user
                ).isnotnull()
            )
            .groupby(creation_date)
            .orderby(creation_date)
            .run(as_dict=True)
        )
        return result

    current_result = get_ticket_data(current_from, current_to)
    previous_result = get_ticket_data(previous_from, previous_to)

    current_total = sum(row["count"] for row in current_result)
    previous_total = sum(row["count"] for row in previous_result)

    percentage_change = calculate_percentage_change(current_total, previous_total)

    # Fill missing days with 0
    from_date_obj = date.fromisoformat(current_from)
    to_date_obj = date.fromisoformat(current_to)
    date_dict = {}
    current_date = from_date_obj
    while current_date <= to_date_obj:
        date_str = current_date.isoformat()
        date_dict[date_str] = 0
        current_date += timedelta(days=1)

    for row in current_result:
        date_dict[str(row["date"])] = row["count"]

    data = [{"date": date, "count": count} for date, count in sorted(date_dict.items())]

    return {
        "data": data,
        "total": current_total,
        "percentage_change": percentage_change,
    }


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_avg_first_response_time(period: str = "last month"):
    """The current agent's average first response time per day, overall and % change.
    In seconds, over SLA tickets assigned to them, compared with the previous period.
    `period`: "last week", "last month", "last 3 months" or "last 6 months"; else
    7 days."""
    return get_avg_time_metric(period, "first_response_time", scope="agent")


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_avg_resolution_time(period: str = "last month"):
    """The current agent's average resolution time per day, overall and % change.
    In seconds, over resolved SLA tickets assigned to them, compared with the previous
    period. `period`: "last week", "last month", "last 3 months" or "last 6 months";
    else 7 days."""
    return get_avg_time_metric(period, "resolution_time", scope="agent")


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_recent_feedback(
    period: str = "all_time",
    sort_order: str = "positive_first",
    from_date: str = None,
    to_date: str = None,
):
    """Ratings on the current agent's tickets: average, 1-5 star counts, 20 feedbacks.
    Average is out of 5. Best rated first, or worst with `sort_order` "negative_first".
    `period`: "last_week", "last_month", "last_3_months", "last_6_months",
    "custom_range" with from_date and to_date, or anything else for all time."""
    agent = frappe.session.user
    Ticket = DocType("HD Ticket")
    Contact = DocType("Contact")

    # Build period filter
    period_filter = None
    period_end_filter = None
    if period == "custom_range" and from_date and to_date:
        period_filter = from_date
        period_end_filter = to_date
    elif period == "last_week":
        period_filter = frappe.utils.add_days(frappe.utils.nowdate(), -7)
    elif period == "last_month":
        period_filter = frappe.utils.add_days(frappe.utils.nowdate(), -30)
    elif period == "last_3_months":
        period_filter = frappe.utils.add_days(frappe.utils.nowdate(), -90)
    elif period == "last_6_months":
        period_filter = frappe.utils.add_days(frappe.utils.nowdate(), -180)

    # Base query conditions
    base_conditions = [
        Ticket.feedback_rating > 0,
        Function("JSON_SEARCH", Ticket._assign, "one", agent).isnotnull(),
    ]
    if period_filter:
        base_conditions.append(Ticket.creation >= period_filter)
    if period_end_filter:
        to_date_plus_one = Function(
            "DATE_ADD",
            period_end_filter,
            frappe.qb.terms.PseudoColumn("INTERVAL 1 DAY"),
        )
        base_conditions.append(Ticket.creation < to_date_plus_one)

    # Get average rating and total feedbacks
    avg_query = frappe.qb.from_(Ticket).select(
        (Avg(Ticket.feedback_rating) * 5).as_("average"),
        Count(Ticket.name).as_("total_feedbacks"),
    )
    for condition in base_conditions:
        avg_query = avg_query.where(condition)
    avg_result = avg_query.run(as_dict=True)

    average_rating = (
        avg_result[0]["average"]
        if avg_result and avg_result[0]["average"] is not None
        else 0
    )
    total_feedbacks = (
        avg_result[0]["total_feedbacks"]
        if avg_result and avg_result[0]["total_feedbacks"] is not None
        else 0
    )

    # Get rating distribution (1-5 stars)
    rating_dist_query = (
        frappe.qb.from_(Ticket)
        .select(
            Function("ROUND", Ticket.feedback_rating * 5).as_("star_rating"),
            Count(Ticket.name).as_("count"),
        )
        .groupby(Function("ROUND", Ticket.feedback_rating * 5))
    )
    for condition in base_conditions:
        rating_dist_query = rating_dist_query.where(condition)
    rating_dist_result = rating_dist_query.run(as_dict=True)

    # Build rating distribution dict
    rating_distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for row in rating_dist_result:
        star = int(row["star_rating"])
        if 1 <= star <= 5:
            rating_distribution[star] = row["count"]

    # Determine sort order
    if sort_order == "negative_first":
        order_direction = frappe.qb.asc
    else:
        order_direction = frappe.qb.desc

    # Get recent feedbacks
    feedback_query = (
        frappe.qb.from_(Ticket)
        .left_join(Contact)
        .on(Ticket.contact == Contact.name)
        .select(
            Ticket.name,
            Ticket.subject,
            Ticket.feedback_rating,
            Ticket.feedback,
            Ticket.feedback_extra,
            Ticket.contact,
            Ticket.modified,
            Contact.full_name.as_("contact_name"),
            Contact.image.as_("contact_image"),
        )
        .orderby(Ticket.feedback_rating, order=order_direction)
        .orderby(Ticket.modified, order=frappe.qb.desc)
        .limit(20)
    )
    for condition in base_conditions:
        feedback_query = feedback_query.where(condition)
    feedback = feedback_query.run(as_dict=True)

    # Add star rating to each feedback
    for f in feedback:
        f["star_rating"] = round(f["feedback_rating"] * 5, 1)

    return {
        "average_rating": round(average_rating, 1),
        "total_feedbacks": total_feedbacks,
        "rating_distribution": rating_distribution,
        "recent_feedbacks": feedback,
    }


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_avg_time_metrics(
    period: str = "6m", from_date: str = None, to_date: str = None
):
    """The current agent's monthly average first response and resolution times.
    Returns {data: [[month, first, resolution]], averages} in seconds. Counts SLA tickets
    assigned to them, resolution only resolved ones. `period`: "3m", "6m" (default),
    "1y", or "custom_range" with from_date and to_date."""
    periods = {
        "3m": 90,
        "6m": 180,
        "1y": 365,
    }

    agent = frappe.session.user

    if period == "custom_range" and from_date and to_date:
        current_from = from_date
        current_to = to_date
    else:
        days = periods.get(period, 180)
        current_from = frappe.utils.add_days(frappe.utils.nowdate(), -days)
        current_to = frappe.utils.nowdate()

    Ticket = DocType("HD Ticket")
    to_date_plus_one = Function(
        "DATE_ADD", current_to, frappe.qb.terms.PseudoColumn("INTERVAL 1 DAY")
    )

    resolved_statuses = frappe.get_all(
        "HD Ticket Status",
        filters={"category": "Resolved"},
        pluck="name",
    )

    # Monthly aggregation query using query builder. Per-series gating mirrors
    # dashboard.py: both averages require an SLA; first-response also requires
    # first_responded_on, resolution also requires status IN resolved_statuses.
    month_abbr = Function("DATE_FORMAT", Ticket.creation, "%b")
    year_val = Function("YEAR", Ticket.creation)
    month_val = Function("MONTH", Ticket.creation)

    has_sla = Ticket.sla.isnotnull()
    first_response_value = (
        Case()
        .when(
            has_sla & Ticket.first_responded_on.isnotnull(), Ticket.first_response_time
        )
        .else_(None)
    )
    resolution_gate = has_sla
    if resolved_statuses:
        resolution_gate = resolution_gate & Ticket.status.isin(resolved_statuses)
    resolution_value = Case().when(resolution_gate, Ticket.resolution_time).else_(None)

    result = (
        frappe.qb.from_(Ticket)
        .select(
            month_abbr.as_("month"),
            year_val.as_("year"),
            month_val.as_("month_num"),
            Avg(first_response_value).as_("avg_first_response"),
            Avg(resolution_value).as_("avg_resolution"),
        )
        .where(Ticket.creation >= current_from)
        .where(Ticket.creation < to_date_plus_one)
        .where(Function("JSON_SEARCH", Ticket._assign, "one", agent).isnotnull())
        .groupby(year_val, month_val)
        .orderby(year_val)
        .orderby(month_val)
        .run(as_dict=True)
    )

    data_dict = {}
    for row in result:
        key = f"{row['year']}-{row['month_num']:02d}"
        data_dict[key] = {
            "month": row["month"],
            "avg_first": round(row["avg_first_response"] or 0),
            "avg_resolution": round(row["avg_resolution"] or 0),
        }

    current_to_date = frappe.utils.get_datetime(current_to)
    current_from_date = frappe.utils.get_datetime(current_from)

    num_months = (
        (current_to_date.year - current_from_date.year) * 12
        + (current_to_date.month - current_from_date.month)
        + 1
    )

    data = []
    for i in range(num_months - 1, -1, -1):
        month_date = current_to_date - relativedelta(months=i)
        key = f"{month_date.year}-{month_date.month:02d}"
        if key in data_dict:
            data.append(
                [
                    data_dict[key]["month"],
                    data_dict[key]["avg_first"],
                    data_dict[key]["avg_resolution"],
                ]
            )
        else:
            data.append(
                [
                    month_date.strftime("%b"),
                    0,
                    0,
                ]
            )

    # Calculate overall averages for the period using query builder, with the
    # same per-series gating as the monthly aggregation above.
    overall_result = (
        frappe.qb.from_(Ticket)
        .select(
            Avg(first_response_value).as_("avg_first_response"),
            Avg(resolution_value).as_("avg_resolution"),
        )
        .where(Ticket.creation >= current_from)
        .where(Ticket.creation < to_date_plus_one)
        .where(Function("JSON_SEARCH", Ticket._assign, "one", agent).isnotnull())
        .run(as_dict=True)
    )

    overall_avg_first = (
        overall_result[0]["avg_first_response"]
        if overall_result and overall_result[0]["avg_first_response"] is not None
        else 0
    )
    overall_avg_resolution = (
        overall_result[0]["avg_resolution"]
        if overall_result and overall_result[0]["avg_resolution"] is not None
        else 0
    )

    return {
        "data": data,
        "averages": {
            "first_response": overall_avg_first,
            "resolution": overall_avg_resolution,
        },
    }


def _get_upcoming_sla_tickets(limit=10):
    filters = [
        ["sla", "is", "set"],
        ["agreement_status", "in", ["First Response Due", "Resolution Due"]],
        ["status_category", "=", "Open"],
        ["_assign", "like", f"%{frappe.session.user}%"],
        ["creation", "between", [add_months(today(), -6), today()]],
    ]

    tickets = frappe.get_list(
        "HD Ticket",
        fields=[
            "name",
            "subject",
            "status",
            "priority",
            "agent_group",
            "response_by",
            "resolution_by",
            "agreement_status",
            "creation",
        ],
        filters=filters,
        order_by="response_by asc",
        limit=limit,
    )

    for ticket in tickets:
        agreement_status = ticket.get("agreement_status", "")
        if agreement_status == "Resolution Due":
            due_time = ticket.get("resolution_by")
            time_until = format_time_difference(due_time, context="until")
            reason_text = (
                f"Resolution due in {time_until}"
                if time_until != "overdue"
                else "Resolution overdue"
            )
        else:
            due_time = ticket.get("response_by")
            time_until = format_time_difference(due_time, context="until")
            reason_text = (
                f"Response due in {time_until}"
                if time_until != "overdue"
                else "Response overdue"
            )

        # Calculate seconds until due for frontend urgency coloring
        seconds_until_due = None
        if due_time:
            now = frappe.utils.now_datetime()
            if isinstance(due_time, str):
                due_time = frappe.utils.get_datetime(due_time)
            seconds_until_due = (due_time - now).total_seconds()

        ticket["reason"] = {
            "type": "upcoming_sla",
            "text": reason_text,
            "seconds_until_due": seconds_until_due,
        }

    total_count = get_ticket_count(filters)

    return tickets, total_count


def _get_new_tickets(limit=10):
    one_week_ago = frappe.utils.add_to_date(frappe.utils.now_datetime(), days=-7)

    ToDo = DocType("ToDo")
    assigned_tickets = (
        frappe.qb.from_(ToDo)
        .select(ToDo.reference_name)
        .distinct()
        .where(ToDo.reference_type == "HD Ticket")
        .where(ToDo.allocated_to == frappe.session.user)
        .where(ToDo.creation >= one_week_ago)
        .where(ToDo.status == "Open")
        .run(as_dict=False)
    )
    ticket_names = [row[0] for row in assigned_tickets]

    if not ticket_names:
        return [], 0

    filters = [
        ["name", "in", ticket_names],
        ["_assign", "like", f"%{frappe.session.user}%"],
        ["status_category", "=", "Open"],
        ["creation", "between", [add_months(today(), -6), today()]],
    ]

    tickets = frappe.get_list(
        "HD Ticket",
        fields=[
            "name",
            "subject",
            "status",
            "priority",
            "agent_group",
            "creation",
        ],
        filters=filters,
        order_by="creation desc",
        limit=limit,
    )

    for ticket in tickets:
        ticket["reason"] = {
            "type": "new_tickets",
            "text": "Recently assigned",
        }

    total_count = get_ticket_count(filters=filters)

    return tickets, total_count


def _get_pending_response_tickets(limit=10):
    filters = [
        ["_assign", "like", f"%{frappe.session.user}%"],
        ["status_category", "=", "Open"],
        ["last_customer_response", "is", "set"],
        ["creation", "between", [add_months(today(), -6), today()]],
    ]

    tickets = frappe.get_list(
        "HD Ticket",
        fields=[
            "name",
            "subject",
            "status",
            "priority",
            "agent_group",
            "creation",
            "last_customer_response",
        ],
        filters=filters,
        order_by="last_customer_response asc",
        limit=limit,
    )

    total_count = get_ticket_count(filters)

    for t in tickets:
        time_ago = format_time_difference(t.get("last_customer_response"))
        t["reason"] = {
            "type": "pending",
            "text": f"Pending for {time_ago}",
        }

    return tickets, total_count


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_pending_tickets(ticket_type: str = "upcoming_sla"):
    """Up to 6 open tickets the current agent should act on, with reasons, and the total.
    Only tickets created in the last 6 months. `ticket_type`: "upcoming_sla" (response
    or resolution due), "new_tickets" (assigned in the last 7 days) or "pending"
    (customer replied, longest waiting first)."""
    if ticket_type == "upcoming_sla":
        tickets, total_count = _get_upcoming_sla_tickets(limit=6)
    elif ticket_type == "new_tickets":
        tickets, total_count = _get_new_tickets(limit=6)
    elif ticket_type == "pending":
        tickets, total_count = _get_pending_response_tickets(limit=6)

    return {
        "tickets": tickets,
        "total_pending_tickets": total_count,
    }


RECENT_ACTIVITY_LIMIT = 20
RECENT_ACTIVITY_DAYS = 3

# (doctype, user_field, ticket_field, activity_type, extra_filters)
ACTIVITY_SOURCES = [
    (
        "Communication",
        "owner",
        "reference_name",
        "replied",
        {"reference_doctype": "HD Ticket", "sent_or_received": "Sent"},
    ),
    (
        "Comment",
        "owner",
        "reference_name",
        "commented",
        {"reference_doctype": "HD Ticket", "comment_type": "Comment"},
    ),
    ("Version", "owner", "docname", "updated", {"ref_doctype": "HD Ticket"}),
    (
        "View Log",
        "viewed_by",
        "reference_name",
        "viewed",
        {"reference_doctype": "HD Ticket"},
    ),
    (
        "ToDo",
        "assigned_by",
        "reference_name",
        "assigned",
        {"reference_type": "HD Ticket"},
    ),
]


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_recent_activity() -> list[dict]:
    """The current agent's latest action on each ticket, newest first.
    One row per ticket over the last few days: replied, commented, updated, viewed
    or assigned."""
    user = frappe.session.user
    cutoff = frappe.utils.add_days(frappe.utils.nowdate(), -RECENT_ACTIVITY_DAYS)

    events = []
    for (
        doctype,
        user_field,
        ticket_field,
        activity_type,
        extra_filters,
    ) in ACTIVITY_SOURCES:
        filters = {**extra_filters, user_field: user, "creation": [">=", cutoff]}
        events += _activity_events(doctype, filters, ticket_field, activity_type)

    # One row per ticket: keep only its most recent event across all sources.
    latest_per_ticket: dict[str, dict] = {}
    for event in sorted(events, key=lambda e: e["creation"]):
        latest_per_ticket[event["ticket"]] = event
    if not latest_per_ticket:
        return []

    # get_list respects permissions, so tickets the agent can't access drop out
    # here — before the cap, so they can't leave the card underfilled.
    accessible_tickets = frappe.get_list(
        "HD Ticket",
        filters=[["name", "in", list(latest_per_ticket)]],
        fields=["name", "subject"],
    )
    subject_by_ticket = {t.name: t.subject for t in accessible_tickets}

    recent = sorted(
        (e for e in latest_per_ticket.values() if e["ticket"] in subject_by_ticket),
        key=lambda e: e["creation"],
        reverse=True,
    )[:RECENT_ACTIVITY_LIMIT]

    return [
        {
            "name": e["ticket"],
            "subject": subject_by_ticket[e["ticket"]],
            "activity_type": e["type"],
            "text": e["text"],
            "timestamp": format_time_difference(e["creation"]),
            "creation": e["creation"],
        }
        for e in recent
    ]


def _activity_events(
    doctype: str, filters: dict, ticket_field: str, activity_type: str
) -> list[dict]:
    """Every event of one type the agent performed in the window, tagged with its
    ticket. Deduping to one row per ticket happens in get_recent_activity."""
    fields = [f"{ticket_field} as ticket", "creation"]
    if activity_type == "updated":
        fields.append("data")
    return [
        {
            "ticket": row.ticket,
            "type": activity_type,
            "text": _updated_label(row.data) if activity_type == "updated" else None,
            "creation": row.creation,
        }
        for row in frappe.get_all(doctype, filters=filters, fields=fields)
        if row.ticket
    ]


# significance order decides which change to show, not the DocType field order
FEED_FIELD_LABELS = {
    "status": "status",
    "priority": "priority",
    "agent_group": "team",
    "ticket_type": "type",
}


def _updated_label(data: str | None) -> str | None:
    """Most significant tracked field change in a Version row as display text
    ('Set status to Resolved')."""
    try:
        changes = json.loads(data).get("changed") or []
    except (ValueError, TypeError):
        return None
    changed = {field: new for field, _old, new in changes}
    for field, label in FEED_FIELD_LABELS.items():
        if field not in changed:
            continue
        new = changed[field]
        text = f"set {label} to {new}" if new else f"cleared {label}"
        return text[:1].upper() + text[1:]
    return None

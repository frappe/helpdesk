from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.query_builder.functions import Count, Function
from frappe.utils import add_days, nowdate

from helpdesk.api.agent_home.utils import calculate_percentage_change
from helpdesk.api.analytics_utils import _apply_scope, get_avg_time_metric
from helpdesk.api.dashboard import HelpdeskDashboard
from helpdesk.utils import agent_only

Scope = str  # Literal["agent", "customer", "contact"]

DT_FIELD_MAP = {
    "HD Customer": "customer",
    "Contact": "contact",
}


periods = {"last week": 7, "last month": 30, "last 3 months": 90, "last 6 months": 180}


def _resolve_scope(dt: str) -> str:
    if dt not in DT_FIELD_MAP:
        frappe.throw(_("Unsupported doctype '{0}' for ticket stats.").format(dt))
    return DT_FIELD_MAP[dt]


def validate_agent_access(scope: Scope, value: str) -> None:
    """Only the agent themselves or an Agent Manager may read an agent's stats."""
    viewing_other_agent = scope == "agent" and value and value != frappe.session.user
    if viewing_other_agent and "Agent Manager" not in frappe.get_roles():
        frappe.throw(
            _("You are not allowed to view another agent's stats."),
            frappe.PermissionError,
        )


def _fill_date_series(from_date_str, to_date_str, rows: list) -> list:
    """Return a {date, count} list for every day in the range, filling 0 for missing days."""
    date_dict: dict[str, int] = {}
    cur = date.fromisoformat(str(from_date_str))
    end = date.fromisoformat(str(to_date_str))
    while cur <= end:
        date_dict[cur.isoformat()] = 0
        cur += timedelta(days=1)
    for row in rows:
        date_dict[str(row["date"])] = row["count"]
    return [{"date": d, "count": c} for d, c in sorted(date_dict.items())]


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_feedback_received(
    scope: Scope,
    value: str,
) -> dict:
    """All-time feedback star counts and average for an agent, customer or contact.
    `scope` is "agent" (assigned tickets), "customer" or "contact", `value` its name.
    Returns {"data": {1-5: count}, "average", "total"}. Agents may read only their
    own; Agent Managers anyone's."""
    validate_agent_access(scope, value)
    Ticket = DocType("HD Ticket")

    # Rating distribution grouped by star (1–5)
    rows = (
        frappe.qb.from_(Ticket)
        .select(Ticket.feedback_rating.as_("rating"), Count(Ticket.name).as_("count"))
        .where(Ticket.feedback_rating > 0)
        .groupby(Ticket.feedback_rating)
        .orderby(Ticket.feedback_rating)
    )
    rows = _apply_scope(rows, Ticket, scope, value)
    rows = rows.run(as_dict=True)

    # Build {1:n, 2:n, 3:n, 4:n, 5:n} — fill missing stars with 0
    distribution: dict[int, int] = dict.fromkeys(range(1, 6), 0)
    total_reviews = 0
    weighted_sum = 0
    for row in rows:
        star = int(round(float(row["rating"]) * 5))
        star = max(1, min(5, star))
        distribution[star] = distribution.get(star, 0) + int(row["count"])
        total_reviews += int(row["count"])
        weighted_sum += star * int(row["count"])

    average_rating = round(weighted_sum / total_reviews, 1) if total_reviews else 0.0

    return {
        "data": distribution,
        "average": average_rating,
        "total": total_reviews,
    }


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_sla_violations(
    dt: str,
    dn: str,
    period: str = "last month",
) -> dict:
    """Count a customer's or contact's tickets that failed their SLA, over a period.
    `dt` is HD Customer or Contact, `dn` its name; `period` is last week, last month,
    last 3 months or last 6 months. Returns data ({date, count} daily, weekly or
    monthly), total and percentage_change (None when the last period had 0). Agents
    only."""
    return _get_sla_violations(_resolve_scope(dt), dn, period)


def _get_sla_violations(
    scope: Scope,
    value: str,
    period: str = "last month",
) -> dict:
    from datetime import datetime

    from dateutil.relativedelta import relativedelta

    days = periods.get(period, 7)

    # Option B: adaptive bucketing
    #   last week (7d)       → daily   → 7 bars
    #   last month (30d)     → weekly  → ~4 bars
    #   last 3 months (90d)  → weekly  → ~13 bars
    #   last 6 months (180d) → monthly → 6 bars
    if days <= 7:
        bucket = "daily"
    elif days <= 90:
        bucket = "weekly"
    else:
        bucket = "monthly"

    current_from = add_days(nowdate(), -(days - 1))
    current_to = nowdate()
    previous_from = add_days(nowdate(), -(2 * days - 1))
    previous_to = add_days(nowdate(), -days)

    def _query(from_date, to_date, grouped=False):
        Ticket = DocType("HD Ticket")
        to_date_plus_one = Function(
            "DATE_ADD", to_date, frappe.qb.terms.PseudoColumn("INTERVAL 1 DAY")
        )
        if grouped:
            if bucket == "daily":
                key = Function("DATE", Ticket.creation)
                sort = key
            elif bucket == "weekly":
                # ISO year-week e.g. "2026-12"
                key = Function("DATE_FORMAT", Ticket.creation, "%x-%v")
                sort = key
            else:  # monthly
                key = Function("DATE_FORMAT", Ticket.creation, "%b %Y")
                sort = Function("DATE_FORMAT", Ticket.creation, "%Y%m")
            q = (
                frappe.qb.from_(Ticket)
                .select(key.as_("date"), Count(Ticket.name).as_("count"))
                .groupby(sort)
                .orderby(sort)
            )
        else:
            q = frappe.qb.from_(Ticket).select(Count(Ticket.name).as_("count"))

        q = (
            q.where(Ticket.creation >= from_date)
            .where(Ticket.creation < to_date_plus_one)
            .where(Ticket.agreement_status == "Failed")
        )
        q = _apply_scope(q, Ticket, scope, value)
        return q.run(as_dict=True)

    current_rows = _query(current_from, current_to, grouped=True)
    current_total = sum(row["count"] for row in current_rows)
    previous_total = (_query(previous_from, previous_to) or [{"count": 0}])[0]["count"]

    # Build filled series with 0s for missing buckets
    now = datetime.now()
    if bucket == "daily":
        data = _fill_date_series(current_from, current_to, current_rows)
    elif bucket == "weekly":
        # Build ~4 week buckets: label "Mar 2 – Mar 8"
        week_dict: dict[str, dict] = {}
        cur = date.fromisoformat(str(current_from))
        end = date.fromisoformat(str(current_to))
        # Align to Monday of the first week
        cur -= timedelta(days=cur.weekday())
        while cur <= end:
            iso = cur.strftime("%G-%V")  # matches %x-%v from MySQL
            label = f"{cur.strftime('%b %-d')} – {(cur + timedelta(days=6)).strftime('%b %-d')}"
            week_dict[iso] = {"label": label, "count": 0}
            cur += timedelta(weeks=1)
        for row in current_rows:
            key = str(row["date"])
            if key in week_dict:
                week_dict[key]["count"] = row["count"]
        data = [{"date": v["label"], "count": v["count"]} for v in week_dict.values()]
    else:  # monthly
        num_months = days // 30
        month_dict: dict[str, int] = {}
        for i in range(num_months - 1, -1, -1):
            m = now - relativedelta(months=i)
            month_dict[m.strftime("%b %Y")] = 0
        for row in current_rows:
            key = str(row["date"])
            if key in month_dict:
                month_dict[key] = row["count"]
        data = [{"date": label, "count": count} for label, count in month_dict.items()]

    return {
        "data": data,
        "total": current_total,
        "percentage_change": calculate_percentage_change(current_total, previous_total),
    }


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_avg_first_response_time(
    dt: str,
    dn: str,
    period: str = "last month",
) -> dict:
    """Average first response time of a customer's or contact's tickets, over a period.
    In seconds, SLA tickets only. `dt`, `dn` and `period` as in get_sla_violations.
    Returns daily {date, avg_time}, average and percentage_change. Agents only."""
    return get_avg_time_metric(period, "first_response_time", _resolve_scope(dt), dn)


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_avg_resolution_time(
    dt: str,
    dn: str,
    period: str = "last month",
) -> dict:
    """Average resolution time of a customer's or contact's tickets, over a period.
    In seconds, resolved SLA tickets only. `dt`, `dn` and `period` as in
    get_sla_violations. Returns daily {date, avg_time}, average and percentage_change.
    Agents only."""
    return get_avg_time_metric(period, "resolution_time", _resolve_scope(dt), dn)


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_ticket_stats(
    dt: str,
    dn: str,
    period: str = "last month",
) -> dict:
    """A customer's or contact's feedback, SLA violations and average times in one call.
    Keys feedback_received (all time), sla_violations, avg_first_response_time and
    avg_resolution_time, as those methods return them. Agents only."""
    scope = _resolve_scope(dt)

    stats: dict = {}
    stats["feedback_received"] = get_feedback_received(scope, dn)

    stats["sla_violations"] = _get_sla_violations(scope, dn, period)
    stats["avg_first_response_time"] = get_avg_time_metric(
        period, "first_response_time", scope, dn
    )
    stats["avg_resolution_time"] = get_avg_time_metric(
        period, "resolution_time", scope, dn
    )

    return stats


@frappe.whitelist()
@agent_only
def get_agent_performance(
    team: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> list[dict]:
    """The dashboard's numbers for each agent, so an Agent Manager can compare them.
    For the members of `team`, counting only its tickets, or every active agent.
    Agents are credited by `_assign`, as the dashboard does. Defaults to the last
    30 days."""
    if "Agent Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only an Agent Manager can compare agents."), frappe.PermissionError
        )

    to_date = to_date or nowdate()
    from_date = from_date or add_days(to_date, -29)
    if team:
        agents = frappe.get_all(
            "HD Team Member",
            filters={"parent": team, "parenttype": "HD Team"},
            pluck="user",
        )
    else:
        agents = frappe.get_all("HD Agent", filters={"is_active": 1}, pluck="user")
    names = dict(
        frappe.get_all(
            "HD Agent",
            filters={"user": ["in", agents]},
            fields=["user", "agent_name"],
            as_list=True,
        )
    )

    # ponytail: one dashboard pass per agent; group by agent in SQL if teams pass ~50
    rows = []
    for agent in agents:
        dashboard = HelpdeskDashboard(
            frappe._dict(from_date=from_date, to_date=to_date, team=team, agent=agent)
        )
        rows.append(
            {
                "agent": agent,
                "agent_name": names.get(agent),
                "tickets": dashboard.get_ticket_count()["value"],
                "sla_fulfilled_percent": dashboard.get_sla_fulfilled_count()["value"],
                "avg_first_response_hours": dashboard.get_avg_first_response_time()[
                    "value"
                ],
                "avg_resolution_days": dashboard.get_avg_resolution_time()["value"],
                "avg_feedback_stars": dashboard.get_avg_feedback_score()["value"],
            }
        )
    return rows

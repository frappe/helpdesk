# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from collections import defaultdict
from datetime import datetime

import frappe
from frappe import _
from frappe.desk.form import assign_to
from frappe.utils import get_datetime, now_datetime

from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
    is_working,
    next_start,
    without_breaks,
)
from helpdesk.overrides.assignment_rule import (
    LAST_STEP,
    POOL_FIELDS,
    get_steps,
    shifts_enabled,
)

# Steps 1-4 of the ranked list: works now or any time, and not Unavailable.
LAST_HANDOVER_STEP = 4


def move_tickets_due_before_next_shift():
    """
    Scheduler job: move the open tickets of agents who are off shift now when the SLA
    falls due before their next shift. It reads the state now, so a missed run is caught by the next.
    """
    if not shifts_enabled():
        return
    now = now_datetime()
    back_at = get_off_shift_agents(now)
    if not back_at:
        return

    # Scans every open assignment of the off-shift agents on each run.
    todos = frappe.get_all(
        "ToDo",
        filters={
            "reference_type": "HD Ticket",
            "allocated_to": ["in", list(back_at)],
            "status": "Open",
        },
        fields=["reference_name", "allocated_to"],
    )
    tickets = {
        ticket.name: ticket
        for ticket in frappe.get_all(
            "HD Ticket",
            filters={
                "name": ["in", [todo.reference_name for todo in todos]],
                # Paused and resolved tickets have no clock running
                "status_category": "Open",
            },
            fields=[
                "name",
                "agent_group",
                "first_responded_on",
                "response_by",
                "resolution_by",
            ],
        )
    }

    for todo in todos:
        ticket = tickets.get(todo.reference_name)
        if not ticket:
            continue
        due = ticket.resolution_by if ticket.first_responded_on else ticket.response_by
        returns = back_at[todo.allocated_to]
        if not due or (returns and get_datetime(due) >= returns):
            continue
        # Another assignee who works now (or any time, or is on a break) keeps the ticket, unless deactivated or Unavailable.
        # Read now, as an earlier move may have added one.
        others = open_assignees(ticket.name)
        steps = get_steps(others)
        if any(user not in back_at and steps[user] < LAST_STEP for user in others):
            continue

        # one failing ticket must not stop the others
        frappe.db.savepoint("shift_end_move")
        try:
            move_ticket(ticket, todo.allocated_to)
        except Exception:
            frappe.db.rollback(save_point="shift_end_move")
            frappe.log_error(
                title="Shift-end ticket move failed",
                reference_doctype="HD Ticket",
                reference_name=ticket.name,
            )
            continue
        # A move locks the Assignment Rule row; commit so new tickets of the rule do not wait for the whole run.
        if not frappe.flags.in_test:
            frappe.db.commit()  # nosemgrep


def get_off_shift_agents(at: datetime) -> dict[str, datetime | None]:
    """Agents with Working Hours who are off shift at `at`, with their next shift start."""
    rows = frappe.get_all(
        "HD Agent Working Hours",
        filters={"parenttype": "HD Agent"},
        fields=["parent", "working_hours"],
    )
    shifts = {
        name: without_breaks(name) for name in {row.working_hours for row in rows}
    }
    records = defaultdict(list)
    for row in rows:
        records[row.parent].append(shifts[row.working_hours])
    return {
        agent: next_start(linked, at)
        for agent, linked in records.items()
        if not is_working(linked, at)
    }


def open_assignees(ticket: str) -> list[str]:
    return frappe.get_all(
        "ToDo",
        filters={
            "reference_type": "HD Ticket",
            "reference_name": ticket,
            "status": "Open",
        },
        pluck="allocated_to",
    )


def move_ticket(ticket, agent: str):
    """Hand `ticket` from `agent` to a teammate in steps 1-4, picked by the rule that assigned it, else the team's rule. No teammate: it stays."""
    doc = frappe.get_doc("HD Ticket", ticket.name)
    rule_name = todo_rule(ticket.name, agent)
    rule = rule_name and frappe.get_doc("Assignment Rule", rule_name)
    # A changed team fails the old team rule's condition, so the current team's rule picks.
    if (
        not rule
        or rule.disabled
        or not rule.safe_eval("assign_condition", doc.as_dict())
    ):
        rule_name = ticket.agent_group and frappe.db.get_value(
            "HD Team", ticket.agent_group, "assignment_rule"
        )
        if not rule_name:
            return
        rule = frappe.get_doc("Assignment Rule", rule_name)
    fieldname = POOL_FIELDS.get(rule.rule)
    if rule.disabled or not fieldname or rule.is_rule_not_applicable_today():
        return

    pool = [row for row in rule.get(fieldname) if row.user != agent]
    steps = get_steps([row.user for row in pool])
    pool = [row for row in pool if steps[row.user] <= LAST_HANDOVER_STEP]
    if not pool:
        return
    setattr(rule, fieldname, pool)
    teammate = rule.get_user(ticket)
    if not teammate:
        return

    assign_to.set_status(
        "HD Ticket", ticket.name, assign_to=agent, ignore_permissions=True
    )
    assign_to._add(
        {
            "assign_to": [teammate],
            "doctype": "HD Ticket",
            "name": ticket.name,
            "assignment_rule": rule.name,
            "notify": True,
        },
        ignore_permissions=True,
    )
    # round robin continues after the teammate, as after a normal assignment
    rule.db_set("last_user", teammate)

    names = dict(
        frappe.get_all(
            "HD Agent",
            filters={"name": ["in", [agent, teammate]]},
            fields=["name", "agent_name"],
            as_list=True,
        )
    )
    old, new = names.get(agent) or agent, names.get(teammate) or teammate
    doc.add_comment(
        "Info",
        _(
            "moved from {0} to {1}: {0}'s shift ended and the ticket is due before their next shift."
        ).format(old, new),
    )


def todo_rule(ticket: str, agent: str) -> str | None:
    """The rule that assigned the ticket to `agent`; a manual assignment has none."""
    # Deleting a rule keeps its name on old ToDos, so a missing rule counts as none.
    rule_name = frappe.db.get_value(
        "ToDo",
        {
            "reference_type": "HD Ticket",
            "reference_name": ticket,
            "allocated_to": agent,
            "status": "Open",
        },
        "assignment_rule",
    )
    if rule_name and frappe.db.exists("Assignment Rule", rule_name):
        return rule_name

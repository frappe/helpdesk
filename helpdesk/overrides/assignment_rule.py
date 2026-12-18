import time
from datetime import timedelta

import frappe
from frappe.automation.doctype.assignment_rule.assignment_rule import (
    AssignmentRule,
    apply,
)
from frappe.utils import now_datetime

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import (
    get_agent_working_hours,
    get_shift_states,
)

# (on shift now: True, no Working Hours: None; status category) -> step.
# Off shift and Unavailable have no step: with agent shifts on, they get no new ticket.
STEPS = {
    (True, "Active"): 1,
    (None, "Active"): 1,
    (True, "Away"): 2,
    (None, "Away"): 2,
}
# Agent shifts off: Unavailable agents are the last step, so a ticket always gets an agent, as before.
UNAVAILABLE_STEP = 3
# The waiting-tickets job also counts agents whose shift starts this soon, so their tickets are ready.
SHIFT_LOOKAHEAD = timedelta(minutes=10)
# Cron jobs run on the default queue (5 minute timeout): stop before it, the next run goes on.
JOB_SECONDS = 4 * 60

# "Based on Field" assigns through the document field, so it has no pool to rank.
POOL_FIELDS = {
    "Round Robin": "users",
    "Load Balancing": "users",
    "Weighted Distribution": "weighted_users",
}


class HelpdeskAssignmentRule(AssignmentRule):
    def get_user(self, doc):
        """
        Pick from the first step in STEPS that has agents of the rule, in the rule's normal order.
        None when no agent can take a ticket now: the ticket waits in its team.
        """
        # Frappe's round robin indexes the user list, so a rule left without
        # users would fail every save of a matching ticket.
        if self.rule == "Round Robin" and not self.users:
            return None

        fieldname = POOL_FIELDS.get(self.rule)
        original_pool = getattr(self, fieldname) if fieldname else None
        if not original_pool:
            return super().get_user(doc)

        steps = get_steps([row.user for row in original_pool])
        if not steps:
            return None
        first_step = min(steps.values())
        preferred_pool = [
            row for row in original_pool if steps.get(row.user) == first_step
        ]
        if len(preferred_pool) == len(original_pool):
            return super().get_user(doc)

        setattr(self, fieldname, preferred_pool)
        try:
            return super().get_user(doc)
        finally:
            setattr(self, fieldname, original_pool)


def get_steps(users: list[str]) -> dict[str, int]:
    """
    The STEPS step of each user who can take a ticket now; the others are left out.
    A user with no HD Agent counts as Active, any time. Deactivated agents never get a ticket.
    """
    categories = dict(
        frappe.get_all("HD Agent Status", fields=["name", "category"], as_list=True)
    )
    agents = {
        agent.user: agent
        for agent in frappe.get_all(
            "HD Agent",
            filters={"user": ["in", users]},
            fields=["name", "user", "availability", "is_active"],
        )
    }
    shifts_on = shifts_enabled()
    shifts = get_on_shift(get_agent_working_hours(users)) if shifts_on else {}
    steps = {}
    for user in users:
        agent = agents.get(user)
        if not agent:
            steps[user] = STEPS[(None, "Active")]
            continue
        if not agent.is_active:
            continue
        category = categories.get(agent.availability) or "Active"
        step = STEPS.get((shifts.get(agent.name), category))
        if step is None and not shifts_on:
            step = UNAVAILABLE_STEP
        if step is not None:
            steps[user] = step
    return steps


def get_on_shift(hours: dict[str, list[str]]) -> dict[str, bool]:
    """Who of `hours` is on shift now; in the waiting-tickets job, also who starts within SHIFT_LOOKAHEAD."""
    now = now_datetime()
    states = get_shift_states(hours, now)
    if frappe.flags.assigning_waiting_tickets:
        soon = get_shift_states(hours, now + SHIFT_LOOKAHEAD)
        states = {agent: on or soon[agent] for agent, on in states.items()}
    return states


def assign_waiting_tickets():
    """
    Scheduler job: run the assignment rules again on open team tickets with no agent,
    first due first, so they go out when an agent's shift starts or an agent becomes available.
    """
    if not shifts_enabled():
        return
    stop_at = time.monotonic() + JOB_SECONDS
    frappe.flags.assigning_waiting_tickets = True
    try:
        for ticket in get_waiting_tickets():
            if time.monotonic() > stop_at:
                break
            assign_waiting_ticket(ticket)
    finally:
        frappe.flags.assigning_waiting_tickets = False


def get_waiting_tickets() -> list[str]:
    """Open tickets of a team with no agent, first due first; tickets with no due date last."""
    tickets = frappe.get_all(
        "HD Ticket",
        filters={"status_category": "Open", "agent_group": ["is", "set"]},
        or_filters=[["_assign", "is", "not set"], ["_assign", "=", "[]"]],
        fields=[
            "name",
            "response_by",
            "resolution_by",
            "first_responded_on",
            "creation",
        ],
    )
    tickets.sort(
        key=lambda t: (get_due(t) is None, get_due(t) or t.creation, t.creation)
    )
    return [ticket.name for ticket in tickets]


def get_due(ticket: dict):
    """The next deadline: the response, or once answered, the resolution."""
    return ticket.resolution_by if ticket.first_responded_on else ticket.response_by


def assign_waiting_ticket(ticket: str):
    """
    Commit after each ticket: round robin locks the rule until the commit, so a long run
    would block every new ticket, and a timeout keeps the tickets already done.
    """
    try:
        apply(doctype="HD Ticket", name=ticket)
        frappe.db.commit()  # nosemgrep
    except Exception:
        frappe.db.rollback()
        frappe.log_error(
            title="Could not assign a waiting ticket",
            reference_doctype="HD Ticket",
            reference_name=ticket,
        )


def shifts_enabled() -> bool:
    return bool(frappe.db.get_single_value("HD Settings", "enable_agent_shifts"))

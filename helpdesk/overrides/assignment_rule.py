import frappe
from frappe.automation.doctype.assignment_rule.assignment_rule import AssignmentRule
from frappe.utils import get_datetime, now_datetime

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import (
    get_agent_working_hours,
    get_shift_states,
)
from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
    next_start,
    shift_end,
    without_breaks,
)

# (on shift now: True, off shift: False, no Working Hours: None; status category) -> step
STEPS = {
    (True, "Active"): 1,
    (True, "Away"): 2,
    (None, "Active"): 3,
    (None, "Away"): 4,
    (False, "Active"): 5,
    (False, "Away"): 6,
}
# Steps of agents with Working Hours: inside them, agents the shift-end job would keep come first
SHIFT_STEPS = (1, 2, 5, 6)
# Unavailable: the whole pool is this step only when every agent is Unavailable
LAST_STEP = 7
# Deactivated agents (HD Agent is_active = 0) never get a ticket
INACTIVE_STEP = 8

# "Based on Field" assigns through the document field, so it has no pool to rank.
POOL_FIELDS = {
    "Round Robin": "users",
    "Load Balancing": "users",
    "Weighted Distribution": "weighted_users",
}


class HelpdeskAssignmentRule(AssignmentRule):
    def get_user(self, doc):
        """Pick from the first step in STEPS that has agents of the rule, in the rule's normal order.
        Only deactivated agents are left out, so a ticket is assigned unless all are deactivated.
        """
        # Frappe's round robin indexes the user list, so a rule left without
        # users would fail every save of a matching ticket.
        if self.rule == "Round Robin" and not self.users:
            return None

        fieldname = POOL_FIELDS.get(self.rule)
        original_pool = getattr(self, fieldname) if fieldname else None
        if not original_pool:
            return super().get_user(doc)

        users = [row.user for row in original_pool]
        hours = get_agent_working_hours(users) if shifts_enabled() else {}
        steps = get_steps(users, hours)
        first_step = min(steps.values())
        if first_step == INACTIVE_STEP:
            return None
        preferred_pool = [row for row in original_pool if steps[row.user] == first_step]
        if first_step in SHIFT_STEPS:
            preferred_pool = job_keeps(preferred_pool, doc, hours) or preferred_pool
        if len(preferred_pool) == len(original_pool):
            return super().get_user(doc)

        setattr(self, fieldname, preferred_pool)
        try:
            return super().get_user(doc)
        finally:
            setattr(self, fieldname, original_pool)


def get_steps(
    users: list[str], hours: dict[str, list[str]] | None = None
) -> dict[str, int]:
    """
    The ranked-list step of each user now. A user with no HD Agent counts as Active, any time.
    `hours` is `get_agent_working_hours` of the users when the caller read it already.
    """
    categories = dict(
        frappe.get_all("HD Agent Status", fields=["name", "category"], as_list=True)
    )
    agents = frappe.get_all(
        "HD Agent",
        filters={"user": ["in", users]},
        fields=["name", "user", "availability", "is_active"],
    )
    # Off: every agent counts as "Any time", so the order is Active → Away → all.
    if hours is None:
        hours = get_agent_working_hours(users) if shifts_enabled() else {}
    shifts = get_shift_states(hours, now_datetime())
    steps = {}
    for agent in agents:
        if not agent.is_active:
            steps[agent.user] = INACTIVE_STEP
            continue
        category = categories.get(agent.availability) or "Active"
        steps[agent.user] = STEPS.get((shifts.get(agent.name), category), LAST_STEP)
    return {user: steps.get(user, STEPS[(None, "Active")]) for user in users}


def job_keeps(pool: list, doc, hours: dict[str, list[str]]) -> list:
    """
    Rows the shift-end job would leave the ticket with: the shift lasts until it is due,
    or the next shift starts by then. Rows of SHIFT_STEPS always have Working Hours.
    """
    due = sla_due(doc)
    if not due:
        return pool
    due, now = get_datetime(due), now_datetime()
    kept = []
    for row in pool:
        records = [without_breaks(name) for name in hours[row.user]]
        end, start = shift_end(records, now), next_start(records, now)
        if (end and end >= due) or (start and start <= due):
            kept.append(row)
    return kept


def sla_due(ticket):
    """The ticket's next SLA date: response_by, or resolution_by once responded."""
    return (
        ticket.get("resolution_by")
        if ticket.get("first_responded_on")
        else ticket.get("response_by")
    )


def shifts_enabled() -> bool:
    return bool(frappe.db.get_single_value("HD Settings", "enable_agent_shifts"))

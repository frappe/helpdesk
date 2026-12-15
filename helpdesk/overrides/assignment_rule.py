from collections import defaultdict
from datetime import datetime

import frappe
from frappe.automation.doctype.assignment_rule.assignment_rule import AssignmentRule
from frappe.utils import get_datetime, now_datetime

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import get_shift_states
from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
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
# Steps whose agents work now: inside them, who stays until the ticket is due comes first
ON_SHIFT_STEPS = (1, 2)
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

        steps = get_steps([row.user for row in original_pool])
        first_step = min(steps.values())
        if first_step == INACTIVE_STEP:
            return None
        preferred_pool = [row for row in original_pool if steps[row.user] == first_step]
        if first_step in ON_SHIFT_STEPS:
            preferred_pool = stay_until_due(preferred_pool, doc) or preferred_pool
        if len(preferred_pool) == len(original_pool):
            return super().get_user(doc)

        setattr(self, fieldname, preferred_pool)
        try:
            return super().get_user(doc)
        finally:
            setattr(self, fieldname, original_pool)


def get_steps(users: list[str]) -> dict[str, int]:
    """The ranked-list step of each user now. A user with no HD Agent counts as Active, any time."""
    categories = dict(
        frappe.get_all("HD Agent Status", fields=["name", "category"], as_list=True)
    )
    agents = frappe.get_all(
        "HD Agent",
        filters={"user": ["in", users]},
        fields=["name", "user", "availability", "is_active"],
    )
    # Off: every agent counts as "Any time", so the order is Active → Away → all.
    shifts = (
        get_shift_states([agent.name for agent in agents], now_datetime())
        if shifts_enabled()
        else {}
    )
    steps = {}
    for agent in agents:
        if not agent.is_active:
            steps[agent.user] = INACTIVE_STEP
            continue
        category = categories.get(agent.availability) or "Active"
        steps[agent.user] = STEPS.get((shifts.get(agent.name), category), LAST_STEP)
    return {user: steps.get(user, STEPS[(None, "Active")]) for user in users}


def stay_until_due(pool: list, doc) -> list:
    """Rows whose agent's shift lasts until the ticket's next SLA date, or who have no Working Hours."""
    due = (
        doc.get("resolution_by")
        if doc.get("first_responded_on")
        else doc.get("response_by")
    )
    if not due:
        return pool
    ends = get_shift_ends([row.user for row in pool], now_datetime())
    return [
        row
        for row in pool
        if not ends.get(row.user) or ends[row.user] >= get_datetime(due)
    ]


def get_shift_ends(agents: list[str], at: datetime) -> dict[str, datetime | None]:
    """End of each agent's current shift: union of their records, breaks ignored as in the shift-end job."""
    rows = frappe.get_all(
        "HD Agent Working Hours",
        filters={"parenttype": "HD Agent", "parent": ["in", agents]},
        fields=["parent", "working_hours"],
    )
    records = defaultdict(list)
    for row in rows:
        records[row.parent].append(without_breaks(row.working_hours))
    return {agent: shift_end(linked, at) for agent, linked in records.items()}


def shifts_enabled() -> bool:
    return bool(frappe.db.get_single_value("HD Settings", "enable_agent_shifts"))

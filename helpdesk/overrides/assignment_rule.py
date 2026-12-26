import time
from datetime import timedelta

import frappe
from frappe.automation.doctype.assignment_rule.assignment_rule import (
    AssignmentRule,
    apply,
)
from frappe.query_builder import Case
from frappe.utils import get_fullname, now_datetime

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import (
    get_agent_working_hours,
    get_shift_states,
)

# (shift, status category) -> step. Shift: True = on shift, False = off shift (no step, so no new ticket),
# None = no shift set on the agent (Any time) or agent shifts off. Unavailable is the last step, as before shifts.
STEPS = {
    (True, "Active"): 1,
    (None, "Active"): 1,
    (True, "Away"): 2,
    (None, "Away"): 2,
    (True, "Unavailable"): 3,
    (None, "Unavailable"): 3,
}
UNAVAILABLE_STEP = 3
# The waiting-tickets job also counts agents whose shift starts this soon, so their tickets are ready.
SHIFT_LOOKAHEAD = timedelta(minutes=30)
# Cron jobs run on the default queue (5 minute timeout): stop before it, the next run goes on.
JOB_SECONDS = 4 * 60
# The job reads this many waiting tickets at a time, so a large backlog does not fill memory.
BATCH_SIZE = 500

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

        steps = self.get_steps([row.user for row in original_pool])
        if not steps:
            return None
        first_step = min(steps.values())
        preferred_pool = [
            row for row in original_pool if steps.get(row.user) == first_step
        ]
        setattr(self, fieldname, preferred_pool)
        try:
            user = super().get_user(doc)
        finally:
            setattr(self, fieldname, original_pool)
        if user and first_step == UNAVAILABLE_STEP and self.uses_shifts():
            self.log_unavailable_pick(doc, user)
        return user

    def uses_shifts(self) -> bool:
        """Shifts apply to ticket rules only; other apps' rules keep the plain status order."""
        return self.document_type == "HD Ticket" and shifts_enabled()

    def get_steps(self, users: list[str]) -> dict[str, int]:
        """
        The STEPS step of each user who can take a ticket now; the others are left out.
        A user with no HD Agent counts as Active, any time; a deactivated agent gets no step.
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
        shifts = (
            self.get_on_shift(get_agent_working_hours(users))
            if self.uses_shifts()
            else {}
        )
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
            if step is not None:
                steps[user] = step
        return steps

    def get_on_shift(self, hours: dict[str, list[str]]) -> dict[str, bool]:
        """Who of `hours` is on shift now; in the waiting-tickets job, also who starts within SHIFT_LOOKAHEAD."""
        now = now_datetime()
        states = get_shift_states(hours, now)
        if frappe.flags.assigning_waiting_tickets:
            soon = get_shift_states(hours, now + SHIFT_LOOKAHEAD)
            states = {agent: on or soon[agent] for agent, on in states.items()}
        return states

    def log_unavailable_pick(self, doc: dict, user: str):
        """An Info line on the ticket that says why an Unavailable agent got it."""
        comment = frappe.get_doc(
            {
                "doctype": "Comment",
                "comment_type": "Info",
                "reference_doctype": doc.get("doctype"),
                "reference_name": doc.get("name"),
                "comment_email": "Administrator",
                "content": f"assigned the ticket to {get_fullname(user)} while Unavailable: "
                f"no Active or Away agent of {doc.get('agent_group')} is on shift",
            }
        )
        # the system says it, not the customer whose portal ticket started the assignment
        comment.owner = "Administrator"
        comment.insert(ignore_permissions=True)


def assign_waiting_tickets():
    """
    Scheduler job: run the assignment rules again on open team tickets with no agent,
    first due first, so they go out when an agent's shift starts or an agent becomes available.
    """
    if not shifts_enabled():
        return
    stop_at = time.monotonic() + JOB_SECONDS
    # a ticket that still has no agent stays in the list, so the next batch leaves it out
    tried = []
    frappe.flags.assigning_waiting_tickets = True
    try:
        while batch := get_waiting_tickets(exclude=tried):
            for ticket in batch:
                if time.monotonic() > stop_at:
                    return
                assign_waiting_ticket(ticket)
                tried.append(ticket)
    finally:
        frappe.flags.assigning_waiting_tickets = False


def get_waiting_tickets(exclude: list[str] | None = None) -> list[str]:
    """The next BATCH_SIZE open team tickets with no agent, first due first; no due date last."""
    ticket = frappe.qb.DocType("HD Ticket")
    # the next deadline: the response, or once answered, the resolution
    due = (
        Case()
        .when(ticket.first_responded_on.isnotnull(), ticket.resolution_by)
        .else_(ticket.response_by)
    )
    query = (
        frappe.qb.from_(ticket)
        .select(ticket.name)
        .where(ticket.status_category == "Open")
        .where(ticket.agent_group.isnotnull() & (ticket.agent_group != ""))
        .where(ticket._assign.isnull() | ticket._assign.isin(["", "[]"]))
        .orderby(due.isnull())
        .orderby(due)
        .orderby(ticket.creation)
        .limit(BATCH_SIZE)
    )
    if exclude:
        query = query.where(ticket.name.notin(exclude))
    return query.run(pluck=True)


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

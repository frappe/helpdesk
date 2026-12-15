# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from datetime import datetime

import frappe
from frappe.cache_manager import clear_doctype_map
from frappe.desk.form import assign_to
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import freeze_time

from helpdesk.helpdesk.shift_assignment import move_tickets_due_before_next_shift
from helpdesk.overrides.test_assignment_rule import (
    WEEKDAYS,
    make_shift,
    set_agent_shifts,
)
from helpdesk.test_utils import (
    make_agent,
    make_team,
    make_ticket,
    set_agent_availability,
    unique_name,
)

MONDAY_23 = datetime(2025, 1, 6, 23)
MONDAY_17 = datetime(2025, 1, 6, 17)
# Nina's next shift starts on Tuesday at 18:00
BEFORE_NEXT_SHIFT = datetime(2025, 1, 7, 10)
AFTER_NEXT_SHIFT = datetime(2025, 1, 7, 19)


class TestShiftEndJob(IntegrationTestCase):
    """The Night example of the final plan: Nina and Omar work 18:00-23:00, Priya and Sam any time."""

    def setUp(self):
        set_agent_shifts(self, 1)
        night = make_night_shift()
        self.nina = make_agent("shift_end_nina@test.com", first_name="Nina")
        self.omar = make_agent("shift_end_omar@test.com", first_name="Omar")
        self.priya = make_agent("shift_end_priya@test.com", first_name="Priya")
        self.sam = make_agent("shift_end_sam@test.com", first_name="Sam")
        for agent in [self.nina, self.omar]:
            link_shift(agent, night)
        for agent in [self.nina, self.omar, self.priya, self.sam]:
            set_agent_availability(agent, "Active")
        self.team = make_team(
            unique_name("Shift End Team"), [self.nina, self.omar, self.priya, self.sam]
        ).name

    def test_ticket_due_before_next_shift_moves_to_an_any_time_teammate(self):
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        new_agent = assignees(ticket)[0]
        self.assertEqual(len(assignees(ticket)), 1)
        self.assertIn(new_agent, [self.priya, self.sam])
        name = "Priya" if new_agent == self.priya else "Sam"
        self.assertIn(
            f"moved from Nina to {name}: Nina's shift ended and the ticket is due before their next shift.",
            frappe.get_all(
                "Comment",
                filters={"reference_name": ticket, "comment_type": "Info"},
                pluck="content",
            ),
        )

    def test_tickets_that_stay(self):
        cases = {
            "due after the next shift starts": {"response_by": AFTER_NEXT_SHIFT},
            "paused": {"response_by": BEFORE_NEXT_SHIFT, "status_category": "Paused"},
            "no SLA due": {"response_by": None},
            "responded, resolution due after the next shift": {
                "response_by": BEFORE_NEXT_SHIFT,
                "first_responded_on": datetime(2025, 1, 6, 19),
                "resolution_by": AFTER_NEXT_SHIFT,
            },
        }
        for case, values in cases.items():
            with self.subTest(case):
                ticket = self.assigned_ticket(self.nina, **values)
                run_job()
                self.assertEqual(assignees(ticket), [self.nina])

    def test_no_teammate_on_shift_keeps_the_ticket(self):
        for agent in [self.priya, self.sam]:
            set_agent_availability(agent, "Unavailable")
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        self.assertEqual(assignees(ticket), [self.nina])

    def test_agent_with_no_working_hours_keeps_tickets(self):
        ticket = self.assigned_ticket(self.priya, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        self.assertEqual(assignees(ticket), [self.priya])

    def test_a_break_is_not_a_shift_end(self):
        link_shift(self.nina, make_night_shift(break_start="20:00", break_end="21:00"))
        ticket = self.assigned_ticket(
            self.nina, response_by=datetime(2025, 1, 6, 20, 40)
        )

        run_job(datetime(2025, 1, 6, 20, 10))

        self.assertEqual(assignees(ticket), [self.nina])

    def test_switch_off_moves_nothing(self):
        set_agent_shifts(self, 0)
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        self.assertEqual(assignees(ticket), [self.nina])

    def test_never_moves_to_a_deactivated_agent(self):
        for agent in [self.priya, self.sam]:
            frappe.db.set_value("HD Agent", agent, "is_active", 0)
            # the class shares one transaction, so later tests would see them deactivated
            self.addCleanup(frappe.db.set_value, "HD Agent", agent, "is_active", 1)
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        self.assertEqual(assignees(ticket), [self.nina])

    def test_another_assignee_who_works_keeps_the_ticket(self):
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)
        assign_to.add(
            {"assign_to": [self.priya], "doctype": "HD Ticket", "name": ticket}
        )

        run_job()

        self.assertCountEqual(assignees(ticket), [self.nina, self.priya])

    def test_a_co_assignee_who_cannot_take_tickets_does_not_keep_it(self):
        """The handover pool skips deactivated and Unavailable agents, so they do not keep the ticket either."""
        self.addCleanup(set_agent_availability, self.priya, "Active")
        self.addCleanup(frappe.db.set_value, "HD Agent", self.priya, "is_active", 1)
        cases = {
            "deactivated": lambda: frappe.db.set_value(
                "HD Agent", self.priya, "is_active", 0
            ),
            "Unavailable": lambda: set_agent_availability(self.priya, "Unavailable"),
        }
        for case, make_unable in cases.items():
            with self.subTest(case):
                make_unable()
                ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)
                assign_to.add(
                    {"assign_to": [self.priya], "doctype": "HD Ticket", "name": ticket}
                )

                run_job()

                self.assertCountEqual(assignees(ticket), [self.priya, self.sam])
                frappe.db.set_value("HD Agent", self.priya, "is_active", 1)
                set_agent_availability(self.priya, "Active")

    def test_a_co_assignee_on_a_break_keeps_the_ticket(self):
        link_shift(self.nina, make_shift("08:00", "17:00", WEEKDAYS))
        link_shift(self.omar, make_night_shift(break_start="20:00", break_end="21:00"))
        ticket = self.assigned_ticket(self.nina, response_by=datetime(2025, 1, 6, 22))
        assign_to.add(
            {"assign_to": [self.omar], "doctype": "HD Ticket", "name": ticket}
        )

        run_job(datetime(2025, 1, 6, 20, 10))

        self.assertCountEqual(assignees(ticket), [self.nina, self.omar])

    def test_two_off_shift_assignees_get_one_teammate(self):
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)
        assign_to.add(
            {"assign_to": [self.omar], "doctype": "HD Ticket", "name": ticket}
        )

        run_job()

        on_shift = [
            agent for agent in assignees(ticket) if agent in [self.priya, self.sam]
        ]
        self.assertEqual(len(on_shift), 1)
        self.assertEqual(len(assignees(ticket)), 2)

    def test_rule_off_today_moves_nothing(self):
        rule = frappe.get_doc(
            "Assignment Rule",
            frappe.db.get_value("HD Team", self.team, "assignment_rule"),
        )
        rule.set("assignment_days", [{"day": "Tuesday"}])
        rule.save(ignore_permissions=True)
        ticket = self.assigned_ticket(self.nina, response_by=BEFORE_NEXT_SHIFT)

        run_job()

        self.assertEqual(assignees(ticket), [self.nina])

    def test_prefers_an_on_shift_teammate_over_an_any_time_one(self):
        asha, ravi = self.asha_and_ravi_team()
        ticket = self.assigned_ticket(asha, response_by=datetime(2025, 1, 7, 7))

        run_job(MONDAY_17)

        self.assertEqual(assignees(ticket), [ravi])

    def test_agent_with_two_records_returns_at_the_earliest_start(self):
        asha, ravi = self.asha_and_ravi_team()
        early = make_shift("06:00", "07:00", ("Tuesday",))
        # Morning first, so a check of only the first record would see 08:00
        link_shift(asha, self.morning, early)
        stays = self.assigned_ticket(asha, response_by=datetime(2025, 1, 7, 6, 30))
        moves = self.assigned_ticket(asha, response_by=datetime(2025, 1, 7, 5, 30))

        run_job(MONDAY_17)

        self.assertEqual(assignees(stays), [asha])
        self.assertEqual(assignees(moves), [ravi])

    def test_ticket_with_no_team_moves_by_the_rule_on_its_todo(self):
        rule = self.standalone_rule([self.nina, self.priya], subject="No team")
        ticket = self.assigned_ticket(
            self.nina,
            response_by=BEFORE_NEXT_SHIFT,
            agent_group=None,
            rule=rule,
            subject="No team",
        )

        run_job()

        # Sam is in the team of setUp but not in the rule
        self.assertEqual(assignees(ticket), [self.priya])

    def test_ticket_with_no_team_and_no_rule_on_its_todo_stays(self):
        self.standalone_rule([self.nina, self.priya])
        ticket = self.assigned_ticket(
            self.nina, response_by=BEFORE_NEXT_SHIFT, agent_group=None
        )

        run_job()

        self.assertEqual(assignees(ticket), [self.nina])

    def test_team_ticket_moves_by_the_current_team_rule(self):
        old_team_rule = frappe.db.get_value("HD Team", self.team, "assignment_rule")
        bo = make_agent("shift_end_bo@test.com", first_name="Bo")
        set_agent_availability(bo, "Active")
        new_team = make_team(unique_name("Shift End New Team"), [self.nina, bo]).name
        disabled_rule = self.standalone_rule([self.nina, self.priya])
        frappe.db.set_value("Assignment Rule", disabled_rule, "disabled", 1)
        # Bo has no working hours and is not in self.team
        vip_rule = self.standalone_rule([self.nina, bo], subject="VIP")
        cases = {
            "team changed after the old team's rule assigned it": (
                old_team_rule,
                new_team,
                [bo],
            ),
            "the rule that assigned it is now disabled": (
                disabled_rule,
                self.team,
                [self.priya, self.sam],
            ),
            "a standalone rule assigned the team ticket and still applies": (
                vip_rule,
                self.team,
                [bo],
            ),
        }
        for case, (rule, team, expected) in cases.items():
            with self.subTest(case):
                ticket = self.assigned_ticket(
                    self.nina,
                    response_by=BEFORE_NEXT_SHIFT,
                    agent_group=team,
                    rule=rule,
                    subject="VIP",
                )
                run_job()
                self.assertIn(assignees(ticket)[0], expected)

    def standalone_rule(self, users: list[str], subject: str = "never matches") -> str:
        """An HD Ticket Round Robin rule tied to no team, as Settings › Assignment Rules makes it."""
        frappe.db.after_rollback.add(
            lambda: clear_doctype_map("Assignment Rule", "HD Ticket")
        )
        return (
            frappe.get_doc(
                {
                    "doctype": "Assignment Rule",
                    "name": unique_name("No Team Rule"),
                    "document_type": "HD Ticket",
                    "description": "Not tied to a team",
                    # make_ticket uses another subject, so the rule assigns only in the test's own call
                    "assign_condition": f"subject == '{subject}'",
                    "rule": "Round Robin",
                    "priority": 0,
                    "assignment_days": [{"day": day} for day in WEEKDAYS],
                    "users": [{"user": user} for user in users],
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def asha_and_ravi_team(self) -> tuple[str, str]:
        """Asha works Morning 08-17, Ravi Evening 16-24, Priya any time; Priya first in the rule."""
        asha = make_agent("shift_end_asha@test.com", first_name="Asha")
        ravi = make_agent("shift_end_ravi@test.com", first_name="Ravi")
        self.morning = make_shift("08:00", "17:00", WEEKDAYS)
        link_shift(asha, self.morning)
        link_shift(ravi, make_shift("16:00", "00:00", WEEKDAYS))
        for agent in [asha, ravi]:
            set_agent_availability(agent, "Active")
        self.team = make_team(
            unique_name("Asha Ravi Team"), [self.priya, asha, ravi]
        ).name
        return asha, ravi

    def assigned_ticket(self, agent: str, rule: str | None = None, **values) -> str:
        """A team ticket assigned only to `agent` (by `rule`, else by hand), with the SLA fields in `values`."""
        ticket = make_ticket(subject="Shift end").name
        assign_to.clear("HD Ticket", ticket, ignore_permissions=True)
        assign_to.add(
            {
                "assign_to": [agent],
                "doctype": "HD Ticket",
                "name": ticket,
                "assignment_rule": rule,
            }
        )
        # set in the database: a save would apply the team rule and the SLA again
        frappe.db.set_value(
            "HD Ticket",
            ticket,
            {"agent_group": self.team, "first_responded_on": None, **values},
        )
        return ticket


class TestOvernightHandover(IntegrationTestCase):
    """The user's case: Morning 08-17 and Evening 16-24 on weekdays, so nobody works from 00:00 to 08:00."""

    assigned_ticket = TestShiftEndJob.assigned_ticket

    def setUp(self):
        set_agent_shifts(self, 1)
        morning = make_shift("08:00", "17:00", WEEKDAYS)
        self.morning_agents = [
            make_agent(f"overnight_morning_{n}@test.com", first_name=f"Morning{n}")
            for n in range(1, 4)
        ]
        self.eve = make_agent("overnight_eve@test.com", first_name="Eve")
        for agent in self.morning_agents:
            link_shift(agent, morning)
        link_shift(self.eve, make_shift("16:00", "00:00", WEEKDAYS))
        for agent in [*self.morning_agents, self.eve]:
            set_agent_availability(agent, "Active")
        self.team = make_team(
            unique_name("Overnight Team"), [*self.morning_agents, self.eve]
        ).name

    def test_ticket_moves_when_the_morning_shift_starts(self):
        due_in_morning = self.assigned_ticket(
            self.eve, response_by=datetime(2025, 1, 7, 9)
        )
        # Eve is back at 16:00, before it is due
        due_in_evening = self.assigned_ticket(
            self.eve, response_by=datetime(2025, 1, 7, 18)
        )

        run_job(datetime(2025, 1, 7, 0, 5))

        self.assertEqual(assignees(due_in_morning), [self.eve])
        self.assertEqual(assignees(due_in_evening), [self.eve])

        run_job(datetime(2025, 1, 7, 8, 5))

        self.assert_moved_to_a_morning_agent(due_in_morning)
        self.assertEqual(assignees(due_in_evening), [self.eve])

    def test_friday_night_ticket_moves_on_monday_morning(self):
        ticket = self.assigned_ticket(self.eve, response_by=datetime(2025, 1, 13, 9))

        # right after Eve's Friday shift, and at Saturday noon: nobody of the team works
        for moment in [datetime(2025, 1, 11, 0, 5), datetime(2025, 1, 11, 12)]:
            run_job(moment)
            self.assertEqual(assignees(ticket), [self.eve])

        run_job(datetime(2025, 1, 13, 8, 5))

        self.assert_moved_to_a_morning_agent(ticket)

    def assert_moved_to_a_morning_agent(self, ticket: str):
        new_agent = assignees(ticket)
        self.assertEqual(len(new_agent), 1)
        self.assertIn(new_agent[0], self.morning_agents)
        name = frappe.db.get_value("HD Agent", new_agent[0], "agent_name")
        self.assertIn(
            f"moved from Eve to {name}: Eve's shift ended and the ticket is due before their next shift.",
            frappe.get_all(
                "Comment",
                filters={"reference_name": ticket, "comment_type": "Info"},
                pluck="content",
            ),
        )


def run_job(at: datetime = MONDAY_23):
    with freeze_time(at):
        move_tickets_due_before_next_shift()


def assignees(ticket: str) -> list[str]:
    return frappe.get_all(
        "ToDo",
        filters={"reference_name": ticket, "status": "Open"},
        pluck="allocated_to",
    )


def make_night_shift(**row) -> str:
    hours = [
        {"workday": day, "start_time": "18:00", "end_time": "23:00", **row}
        for day in ["Monday", "Tuesday"]
    ]
    return (
        frappe.get_doc(
            {
                "doctype": "HD Working Hours",
                "working_hours_name": unique_name("Night"),
                "hours": hours,
            }
        )
        .insert()
        .name
    )


def link_shift(agent: str, *shifts: str):
    doc = frappe.get_doc("HD Agent", agent)
    doc.set("working_hours", [{"working_hours": shift} for shift in shifts])
    doc.save(ignore_permissions=True)

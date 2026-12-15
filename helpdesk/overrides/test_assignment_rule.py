# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from datetime import datetime

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import freeze_time

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import get_agent_working_hours
from helpdesk.test_utils import (
    make_agent,
    make_team,
    make_ticket,
    set_agent_availability,
    unique_name,
)


def at(hour: int, minute: int = 0) -> datetime:
    """A moment on Monday 2025-01-06, the only workday of the shifts below."""
    return datetime(2025, 1, 6, hour, minute)


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
WEEK = (*WEEKDAYS, "Saturday", "Sunday")


def make_shift(start: str, end: str, days: tuple[str, ...] = ("Monday",)) -> str:
    return (
        frappe.get_doc(
            {
                "doctype": "HD Working Hours",
                "working_hours_name": unique_name("Shift"),
                "hours": [
                    {"workday": day, "start_time": start, "end_time": end}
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


def team_of(rule) -> str:
    return frappe.db.get_value("HD Team", {"assignment_rule": rule.name})


class TestShiftAssignment(IntegrationTestCase):
    """The ranked list of the final plan: each row of both example tables is a subtest."""

    def setUp(self):
        set_agent_shifts(self, 1)

    def test_asha_and_ravi(self):
        asha = make_agent("shift_asha@test.com", first_name="Asha")
        ravi = make_agent("shift_ravi@test.com", first_name="Ravi")
        link_shifts(asha, make_shift("08:00", "17:00"))
        link_shifts(ravi, make_shift("16:00", "00:00"))
        # Ravi first, so the rule's plain order alone would pick him
        rule = self.make_rule([ravi, asha])

        rows = [
            (at(10), "Active", "Active", asha),
            (at(10), "Away", "Active", asha),
            (at(10), "Unavailable", "Active", ravi),
            (at(20), "Active", "Away", ravi),
            (at(3), "Active", "Unavailable", asha),
        ]
        for moment, asha_status, ravi_status, expected in rows:
            with self.subTest(at=moment, asha=asha_status, ravi=ravi_status):
                set_agent_availability(asha, asha_status)
                set_agent_availability(ravi, ravi_status)
                with freeze_time(moment):
                    self.assertEqual(
                        rule.get_user(make_ticket(subject="Shift")), expected
                    )

    def test_any_time_agents(self):
        nina = make_agent("shift_nina@test.com", first_name="Nina")
        omar = make_agent("shift_omar@test.com", first_name="Omar")
        priya = make_agent("shift_priya@test.com", first_name="Priya")
        sam = make_agent("shift_sam@test.com", first_name="Sam")
        night = make_shift("18:00", "23:00")
        link_shifts(nina, night)
        link_shifts(omar, night)
        night_agents, any_time = [nina, omar], [priya, sam]

        rows = [
            (at(10), "Active", any_time),
            (at(20), "Active", night_agents),
            (at(20), "Unavailable", any_time),
            (at(23, 30), "Active", any_time),
        ]
        for moment, night_status, expected in rows:
            with self.subTest(at=moment, night=night_status):
                for agent in [nina, omar, priya, sam]:
                    set_agent_availability(agent, "Active")
                for agent in night_agents:
                    set_agent_availability(agent, night_status)
                others = [
                    agent for agent in [nina, omar, priya, sam] if agent not in expected
                ]
                # the other agents first, so the rule's plain order alone would pick one of them
                rule = self.make_rule(others + expected)
                with freeze_time(moment):
                    self.assertIn(rule.get_user(make_ticket(subject="Shift")), expected)

    def test_switch_off_assigns_as_today_even_with_working_hours(self):
        asha = make_agent("shift_off_asha@test.com", first_name="Asha")
        ravi = make_agent("shift_off_ravi@test.com", first_name="Ravi")
        link_shifts(asha, make_shift("08:00", "17:00"))
        link_shifts(ravi, make_shift("16:00", "00:00"))
        rule = self.make_rule([ravi, asha])
        set_agent_shifts(self, 0)

        # with shifts on, each row would pick the other agent
        rows = [
            (at(10), "Active", "Active", ravi),
            (at(20), "Active", "Away", asha),
        ]
        for moment, asha_status, ravi_status, expected in rows:
            with self.subTest(at=moment, asha=asha_status, ravi=ravi_status):
                set_agent_availability(asha, asha_status)
                set_agent_availability(ravi, ravi_status)
                with freeze_time(moment):
                    self.assertEqual(
                        rule.get_user(make_ticket(subject="Shifts off")), expected
                    )

    def test_agent_works_in_the_union_of_their_shifts(self):
        split = make_agent("shift_split@test.com", first_name="Split")
        other = make_agent("shift_other@test.com", first_name="Other")
        link_shifts(split, make_shift("08:00", "10:00"), make_shift("18:00", "20:00"))
        link_shifts(other, make_shift("10:00", "18:00"))
        rule = self.make_rule([other, split])

        for moment, expected in [(at(9), split), (at(12), other), (at(19), split)]:
            with self.subTest(at=moment), freeze_time(moment):
                self.assertEqual(rule.get_user(make_ticket(subject="Union")), expected)

    def test_deactivated_agent_gets_no_ticket(self):
        on_shift = make_agent("shift_inactive_on@test.com", first_name="On")
        off_shift = make_agent("shift_inactive_off@test.com", first_name="Off")
        link_shifts(on_shift, make_shift("08:00", "17:00"))
        link_shifts(off_shift, make_shift("18:00", "20:00"))
        rule = self.make_rule([on_shift, off_shift])
        frappe.db.set_value("HD Agent", on_shift, "is_active", 0)

        with freeze_time(at(10)):
            self.assertEqual(rule.get_user(make_ticket(subject="Inactive")), off_shift)
            frappe.db.set_value("HD Agent", off_shift, "is_active", 0)
            self.assertIsNone(rule.get_user(make_ticket(subject="Inactive")))

    def test_load_balancing_ranks_the_pool_too(self):
        on_shift = make_agent("shift_lb_on@test.com", first_name="LB On")
        off_shift = make_agent("shift_lb_off@test.com", first_name="LB Off")
        link_shifts(on_shift, make_shift("08:00", "17:00"))
        link_shifts(off_shift, make_shift("17:00", "23:00"))
        rule = self.make_rule([off_shift, on_shift], "Load Balancing")

        with freeze_time(at(10)):
            self.assertEqual(rule.get_user(make_ticket(subject="LB")), on_shift)

    def test_no_working_hours_anywhere_assigns_as_today(self):
        active = make_agent("shift_none_active@test.com", first_name="None Active")
        away = make_agent("shift_none_away@test.com", first_name="None Away")
        frappe.db.delete("HD Agent Working Hours")
        rule = self.make_rule([away, active])

        rows = [
            ("Active", "Active", away),
            ("Away", "Active", active),
            ("Away", "Away", away),
            ("Unavailable", "Away", active),
            ("Unavailable", "Unavailable", away),
        ]
        for away_status, active_status, expected in rows:
            with self.subTest(away=away_status, active=active_status):
                set_agent_availability(away, away_status)
                set_agent_availability(active, active_status)
                self.assertEqual(rule.get_user(make_ticket(subject="Plain")), expected)

    def test_agent_inserted_with_working_hours_is_on_shift(self):
        user = make_agent("shift_insert@test.com", first_name="Insert")
        frappe.delete_doc("HD Agent", user)
        shift = make_shift("08:00", "17:00")
        frappe.get_doc(
            {
                "doctype": "HD Agent",
                "user": user,
                "agent_name": "Insert",
                "working_hours": [{"working_hours": shift}],
            }
        ).insert(ignore_permissions=True)

        self.assertEqual(get_agent_working_hours([user]), {user: [shift]})

    def test_only_managers_change_working_hours(self):
        agent = make_agent("shift_self@test.com", first_name="Self")
        shift = make_shift("08:00", "17:00")

        frappe.set_user(agent)
        doc = frappe.get_doc("HD Agent", agent)
        doc.append("working_hours", {"working_hours": shift})
        doc.save()
        frappe.set_user("Administrator")

        self.assertEqual(get_agent_working_hours([agent]), {})

    def test_two_teams_morning_and_evening(self):
        """The user's case: Team A has 3 Morning agents and 1 Evening agent, Team B is all Morning."""
        morning = make_shift("08:00", "17:00", WEEKDAYS)
        evening = make_shift("16:00", "00:00", WEEKDAYS)
        team_a_morning = [
            make_agent(f"two_teams_a{i}@test.com", first_name=f"A Morning {i}")
            for i in range(1, 4)
        ]
        team_a_evening = make_agent("two_teams_a4@test.com", first_name="A Evening")
        team_b = [
            make_agent(f"two_teams_b{i}@test.com", first_name=f"B Morning {i}")
            for i in range(1, 3)
        ]
        for agent in team_a_morning + team_b:
            link_shifts(agent, morning)
        link_shifts(team_a_evening, evening)
        team_a_agents = team_a_morning + [team_a_evening]
        for agent in team_a_agents + team_b:
            set_agent_availability(agent, "Active")
        # Evening last: plain round robin would give it the 11:30 ticket and a Morning agent the 17:30 one
        team_a = team_of(self.make_rule(team_a_morning + [team_a_evening]))
        team_b_team = team_of(self.make_rule(team_b))

        # Nobody works before 08:00. The default SLA makes these due 18:00, when only Evening
        # works, so the shift-end job would move them off a Morning agent at 17:00.
        early = [
            self.assigned_agent(team_a, at(5, 30)),
            self.assigned_agent(team_a, at(6, 10)),
            self.assigned_agent(team_a, at(6, 30)),
        ]
        self.assertEqual(early, [team_a_evening] * 3)

        self.assertIn(self.assigned_agent(team_a, at(11, 30)), team_a_morning)
        self.assertEqual(self.assigned_agent(team_a, at(17, 30)), team_a_evening)
        self.assertEqual(self.assigned_agent(team_a, at(18, 30)), team_a_evening)
        # Team B has nobody on shift at 18:30, so it assigns normally
        self.assertIn(self.assigned_agent(team_b_team, at(18, 30)), team_b)

    def test_weighted_distribution_uses_weights_inside_the_first_step(self):
        light = make_agent("shift_wd_light@test.com", first_name="WD Light")
        heavy = make_agent("shift_wd_heavy@test.com", first_name="WD Heavy")
        off_shift = make_agent("shift_wd_off@test.com", first_name="WD Off")
        morning = make_shift("08:00", "17:00")
        link_shifts(light, morning)
        link_shifts(heavy, morning)
        link_shifts(off_shift, make_shift("17:00", "23:00"))
        for agent in [light, heavy, off_shift]:
            set_agent_availability(agent, "Active")
        rule = self.make_rule([off_shift, light, heavy], "Weighted Distribution")
        weights = {off_shift: 10, light: 1, heavy: 3}
        for row in rule.weighted_users:
            row.weight = weights[row.user]
        rule.save(ignore_permissions=True)
        rule.db_set("current_index", 0)

        with freeze_time(at(10)):
            picks = [rule.get_user(make_ticket(subject="WD")) for _ in range(8)]

        # 1:3 inside step 1; the heavier off-shift agent gets nothing
        self.assertEqual(picks.count(light), 2)
        self.assertEqual(picks.count(heavy), 6)

    def assigned_agent(self, team: str, moment: datetime) -> str:
        """Raise a ticket for `team` at `moment` and return who the team rule gave it to."""
        with freeze_time(moment):
            ticket = make_ticket(subject="Two teams", agent_group=team).name
        return frappe.get_all(
            "ToDo",
            filters={"reference_name": ticket, "status": "Open"},
            pluck="allocated_to",
        )[0]

    def make_rule(self, members: list[str], rule: str = "Round Robin"):
        team = make_team(unique_name("Shift Team"), members)
        assignment_rule = frappe.get_doc("Assignment Rule", team.assignment_rule)
        if assignment_rule.rule != rule:
            assignment_rule.rule = rule
            assignment_rule.save(ignore_permissions=True)
            team.reload()
            team.save(ignore_permissions=True)
            assignment_rule.reload()
        assignment_rule.db_set("last_user", None)
        return assignment_rule


class TestOverlapHour(IntegrationTestCase):
    """16:00-17:00: Morning and Evening are both on shift, so the ticket's SLA date picks."""

    def setUp(self):
        set_agent_shifts(self, 1)
        self.morning = make_agent("overlap_morning@test.com", first_name="Morning")
        self.evening = make_agent("overlap_evening@test.com", first_name="Evening")
        link_shifts(self.morning, make_shift("08:00", "17:00"))
        link_shifts(self.evening, make_shift("16:00", "00:00"))
        for agent in [self.morning, self.evening]:
            set_agent_availability(agent, "Active")

    def test_agent_on_shift_until_due_comes_first(self):
        # Morning first, so plain round robin picks Morning
        rows = [
            ({"response_by": at(18)}, self.evening),
            ({"response_by": at(16, 45)}, self.morning),
            # once responded, the resolution date counts
            (
                {
                    "first_responded_on": at(16),
                    "response_by": at(16, 45),
                    "resolution_by": at(18),
                },
                self.evening,
            ),
            (
                {
                    "first_responded_on": at(16),
                    "response_by": at(18),
                    "resolution_by": at(16, 45),
                },
                self.morning,
            ),
        ]
        for dates, expected in rows:
            with self.subTest(**dates):
                rule = self.make_rule()
                self.assertEqual(self.pick(rule, dates), expected)

    def test_switch_off_assigns_as_today(self):
        rule = self.make_rule()
        set_agent_shifts(self, 0)
        self.assertEqual(self.pick(rule, {"response_by": at(18)}), self.morning)

    def test_a_break_at_the_due_time_still_counts_as_work(self):
        link_shifts(
            self.evening,
            frappe.get_doc(
                {
                    "doctype": "HD Working Hours",
                    "working_hours_name": unique_name("Shift"),
                    "hours": [
                        {
                            "workday": "Monday",
                            "start_time": "16:00",
                            "end_time": "00:00",
                            "break_start": "18:00",
                            "break_end": "19:00",
                        }
                    ],
                }
            )
            .insert()
            .name,
        )
        rule = self.make_rule()
        self.assertEqual(self.pick(rule, {"response_by": at(18, 30)}), self.evening)

    def make_rule(self):
        return TestShiftAssignment.make_rule(self, [self.morning, self.evening])

    def pick(self, rule, dates: dict) -> str:
        with freeze_time(at(16, 30)):
            ticket = make_ticket(subject="Overlap")
            ticket.update(dates)
            return rule.get_user(ticket)


class TestJobKeepsRule(IntegrationTestCase):
    """
    Morning 08-17 and Eve 16-24 on weekdays, Eve first in round robin.
    The pick goes to an agent the shift-end job would leave the ticket with.
    """

    def setUp(self):
        set_agent_shifts(self, 1)
        self.morning = make_agent("keeps_morning@test.com", first_name="Morning")
        self.eve = make_agent("keeps_eve@test.com", first_name="Eve")
        link_shifts(self.morning, make_shift("08:00", "17:00", WEEKDAYS))
        link_shifts(self.eve, make_shift("16:00", "00:00", WEEKDAYS))
        for agent in [self.morning, self.eve]:
            set_agent_availability(agent, "Active")
        self.rule = TestShiftAssignment.make_rule(self, [self.eve, self.morning])

    def test_nobody_on_shift_goes_to_the_agent_back_before_due(self):
        # Tuesday 03:00: both off shift. Morning is back at 08:00, Eve at 16:00.
        self.assertEqual(self.pick(TUESDAY_3, datetime(2025, 1, 7, 9)), self.morning)

    def test_on_shift_goes_to_the_agent_back_before_due(self):
        # Monday 16:30: both on shift, both end before 08:30, only Morning is back by then.
        self.assertEqual(
            self.pick(at(16, 30), datetime(2025, 1, 7, 8, 30)), self.morning
        )

    def test_nobody_the_job_keeps_leaves_the_step_as_it_is(self):
        self.assertEqual(self.pick(TUESDAY_3, datetime(2025, 1, 7, 7)), self.eve)

    def test_agent_off_shift_again_before_due_is_left_out(self):
        # Morning first in round robin, but Morning is off shift at 20:00, so a later run would move it
        for now, resolution_by in [
            (at(16, 30), datetime(2025, 1, 7, 20)),
            (TUESDAY_3, datetime(2025, 1, 8, 20)),
        ]:
            with self.subTest(now=now):
                rule = TestShiftAssignment.make_rule(self, [self.morning, self.eve])
                self.assertEqual(
                    self.pick(now, resolution_by, rule, responded=True), self.eve
                )

    def test_switch_off_assigns_as_today(self):
        set_agent_shifts(self, 0)
        self.assertEqual(self.pick(TUESDAY_3, datetime(2025, 1, 7, 9)), self.eve)

    def test_overdue_ticket_leaves_the_step_as_it_is(self):
        # Morning worked at 10:00, but the job moves an overdue ticket from either agent.
        self.assertEqual(self.pick(at(16, 30), at(10, 0)), self.eve)

    def pick(self, now: datetime, due: datetime, rule=None, responded=False) -> str:
        with freeze_time(now):
            ticket = make_ticket(subject="Job keeps")
            if responded:
                ticket.first_responded_on = now
                ticket.resolution_by = due
            else:
                ticket.response_by = due
            return (rule or self.rule).get_user(ticket)


TUESDAY_3 = datetime(2025, 1, 7, 3)

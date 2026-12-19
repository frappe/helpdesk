# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import freeze_time

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import get_agent_working_hours
from helpdesk.overrides.assignment_rule import (
    assign_waiting_ticket,
    assign_waiting_tickets,
    get_waiting_tickets,
)
from helpdesk.test_utils import (
    link_shifts,
    make_agent,
    make_shift,
    make_team,
    make_ticket,
)
from helpdesk.test_utils import open_assignee as assignee
from helpdesk.test_utils import set_agent_availability, set_agent_shifts
from helpdesk.test_utils import shift_monday_at as at
from helpdesk.test_utils import team_of_rule as team_of
from helpdesk.test_utils import unique_name

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
WEEK = (*WEEKDAYS, "Saturday", "Sunday")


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

        # None: nobody can take it now, so the ticket waits in its team
        rows = [
            (at(10), "Active", "Active", asha),
            (at(10), "Away", "Active", asha),
            (at(10), "Unavailable", "Active", asha),
            (at(20), "Active", "Away", ravi),
            (at(3), "Active", "Active", None),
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

        # on shift and Any time are one step
        rows = [
            (at(10), "Active", any_time),
            (at(20), "Active", night_agents + any_time),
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

    def test_rules_of_other_doctypes_ignore_shifts(self):
        night = make_agent("shift_other_night@test.com", first_name="Night")
        link_shifts(night, make_shift("18:00", "23:00"))
        set_agent_availability(night, "Unavailable")
        rule = self.make_rule([night])
        # another app's rule runs through this class too, e.g. CRM leads
        rule.document_type = "Contact"
        contact = frappe._dict(doctype="Contact", name=unique_name("Shift Contact"))

        with freeze_time(at(10)):
            self.assertEqual(rule.get_user(contact), night)
        self.assertFalse(frappe.db.exists("Comment", {"reference_name": contact.name}))

    def test_deactivated_agent_gets_no_ticket(self):
        on_shift = make_agent("shift_inactive_on@test.com", first_name="On")
        any_time = make_agent("shift_inactive_any@test.com", first_name="Any")
        link_shifts(on_shift, make_shift("08:00", "17:00"))
        link_shifts(any_time)
        rule = self.make_rule([on_shift, any_time])
        frappe.db.set_value("HD Agent", on_shift, "is_active", 0)

        with freeze_time(at(10)):
            self.assertEqual(rule.get_user(make_ticket(subject="Inactive")), any_time)
            frappe.db.set_value("HD Agent", any_time, "is_active", 0)
            self.assertIsNone(rule.get_user(make_ticket(subject="Inactive")))

    def test_a_break_does_not_stop_assignment(self):
        lunch = make_agent("shift_lunch@test.com", first_name="Lunch")
        other = make_agent("shift_lunch_other@test.com", first_name="Other")
        link_shifts(
            lunch,
            make_shift("08:00", "17:00", break_start="13:00", break_end="14:00"),
        )
        link_shifts(other, make_shift("17:00", "23:00"))
        rule = self.make_rule([other, lunch])

        with freeze_time(at(13, 30)):
            self.assertEqual(rule.get_user(make_ticket(subject="Lunch")), lunch)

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

        # an Unavailable agent is the last choice, so a ticket always gets an agent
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
        for agent in team_a_morning + [team_a_evening] + team_b:
            set_agent_availability(agent, "Active")
        # Evening last: plain round robin would give it the 11:30 ticket and a Morning agent the 17:30 one
        team_a = team_of(self.make_rule(team_a_morning + [team_a_evening]))
        team_b_team = team_of(self.make_rule(team_b))

        # nobody works before 08:00, so these wait in the team
        self.assertIsNone(self.assigned_agent(team_a, at(5, 30)))
        self.assertIn(self.assigned_agent(team_a, at(11, 30)), team_a_morning)
        self.assertEqual(self.assigned_agent(team_a, at(17, 30)), team_a_evening)
        self.assertEqual(self.assigned_agent(team_a, at(18, 30)), team_a_evening)
        self.assertIsNone(self.assigned_agent(team_b_team, at(18, 30)))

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

    def assigned_agent(self, team: str, moment: datetime) -> str | None:
        """Raise a ticket for `team` at `moment` and return who the team rule gave it to."""
        with freeze_time(moment):
            ticket = make_ticket(subject="Two teams", agent_group=team).name
        return assignee(ticket)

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


class TestAssignWaitingTickets(IntegrationTestCase):
    """
    The 5-minute job: Umair works 08-16 and Sanjay 16-24 on weekdays.
    Tickets raised while nobody works wait in the team, and go out first due first.
    """

    def setUp(self):
        set_agent_shifts(self, 1)
        self.umair = make_agent("waiting_umair@test.com", first_name="Umair")
        self.priyanshi = make_agent(
            "waiting_priyanshi@test.com", first_name="Priyanshi"
        )
        self.sanjay = make_agent("waiting_sanjay@test.com", first_name="Sanjay")
        morning = make_shift("08:00", "16:00", WEEKDAYS)
        link_shifts(self.umair, morning)
        link_shifts(self.priyanshi, morning)
        link_shifts(self.sanjay, make_shift("16:00", "00:00", WEEKDAYS))
        for agent in [self.umair, self.priyanshi, self.sanjay]:
            set_agent_availability(agent, "Active")
        self.team = team_of(
            TestShiftAssignment.make_rule(
                self, [self.sanjay, self.umair, self.priyanshi]
            )
        )

    def test_waiting_tickets_go_out_thirty_minutes_before_the_shift(self):
        with freeze_time(TUESDAY_2):
            ticket = make_ticket(subject="Night", agent_group=self.team).name
        self.assertIsNone(assignee(ticket))

        self.run_job(datetime(2025, 1, 7, 7, 25))
        self.assertIsNone(assignee(ticket))

        self.run_job(datetime(2025, 1, 7, 7, 30))
        self.assertIn(assignee(ticket), [self.umair, self.priyanshi])

    def test_first_due_goes_first_in_the_rule_order(self):
        with freeze_time(TUESDAY_2):
            tickets = [
                make_ticket(subject=f"Due {hour}", agent_group=self.team)
                for hour in (11, 9, 10)
            ]
        for ticket, hour in zip(tickets, (11, 9, 10)):
            ticket.db_set("response_by", datetime(2025, 1, 7, hour))

        self.run_job(datetime(2025, 1, 7, 8))

        # round robin after Sanjay: Umair, Priyanshi, Umair
        due_9, due_10, due_11 = tickets[1].name, tickets[2].name, tickets[0].name
        self.assertEqual(
            [assignee(due_9), assignee(due_10), assignee(due_11)],
            [self.umair, self.priyanshi, self.umair],
        )

    def test_an_answered_ticket_waits_by_its_resolution_time(self):
        with freeze_time(TUESDAY_2):
            answered, new = [
                make_ticket(subject=subject, agent_group=self.team)
                for subject in ("Answered", "New")
            ]
        answered.db_set(
            {
                "response_by": datetime(2025, 1, 7, 6),
                "first_responded_on": datetime(2025, 1, 7, 5),
                "resolution_by": datetime(2025, 1, 7, 12),
            }
        )
        new.db_set("response_by", datetime(2025, 1, 7, 9))

        waiting = get_waiting_tickets()
        self.assertLess(waiting.index(new.name), waiting.index(answered.name))

    def test_the_job_tries_each_waiting_ticket_once_across_batches(self):
        with freeze_time(TUESDAY_2):
            tickets = [
                make_ticket(subject=f"Batch {n}", agent_group=self.team).name
                for n in range(3)
            ]
        # nobody works at 03:00, so every ticket stays in the list after its try
        with (
            patch("helpdesk.overrides.assignment_rule.BATCH_SIZE", 1),
            patch(
                "helpdesk.overrides.assignment_rule.assign_waiting_ticket",
                wraps=assign_waiting_ticket,
            ) as tried,
        ):
            self.run_job(datetime(2025, 1, 7, 3))
        names = [call.args[0] for call in tried.call_args_list]
        self.assertEqual([names.count(name) for name in tickets], [1, 1, 1])

    def test_unavailable_agent_on_shift_gets_the_ticket_when_alone(self):
        set_agent_availability(self.sanjay, "Unavailable")
        with freeze_time(at(20)):
            ticket = make_ticket(subject="Evening", agent_group=self.team).name
        self.assertEqual(assignee(ticket), self.sanjay)
        # the timeline says why an Unavailable agent got it
        (line,) = frappe.get_all(
            "Comment",
            filters={"reference_name": ticket, "comment_type": "Info"},
            fields=["content", "owner"],
        )
        self.assertIn("while Unavailable", line.content)
        self.assertEqual(line.owner, "Administrator")

        set_agent_availability(self.sanjay, "Active")
        with freeze_time(at(20)):
            ticket = make_ticket(subject="Evening", agent_group=self.team).name
        self.assertFalse(
            frappe.db.exists(
                "Comment", {"reference_name": ticket, "comment_type": "Info"}
            )
        )

    def test_switch_off_leaves_nothing_to_wait(self):
        set_agent_shifts(self, 0)
        with freeze_time(TUESDAY_2):
            ticket = make_ticket(subject="Shifts off", agent_group=self.team).name
        self.assertIsNotNone(assignee(ticket))

    def run_job(self, moment: datetime):
        # the job commits after each ticket; the test keeps its rollback
        with freeze_time(moment), patch("frappe.db.commit"):
            assign_waiting_tickets()


TUESDAY_2 = datetime(2025, 1, 7, 2)

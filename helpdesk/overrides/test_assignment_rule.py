# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from datetime import datetime

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import freeze_time

from helpdesk.helpdesk.doctype.hd_agent.hd_agent import get_shift_states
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


def make_shift(start: str, end: str) -> str:
    return (
        frappe.get_doc(
            {
                "doctype": "HD Working Hours",
                "working_hours_name": unique_name("Shift"),
                "hours": [{"workday": "Monday", "start_time": start, "end_time": end}],
            }
        )
        .insert()
        .name
    )


def link_shifts(agent: str, *shifts: str):
    doc = frappe.get_doc("HD Agent", {"user": agent})
    doc.set("working_hours", [{"working_hours": shift} for shift in shifts])
    doc.save(ignore_permissions=True)


def disable_agent_shifts(test: IntegrationTestCase):
    frappe.db.set_single_value("HD Settings", "enable_agent_shifts", 0)
    test.addCleanup(frappe.db.set_single_value, "HD Settings", "enable_agent_shifts", 1)


class TestShiftAssignment(IntegrationTestCase):
    """The ranked list of the final plan: each row of both example tables is a subtest."""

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
        disable_agent_shifts(self)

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

        self.assertEqual(get_shift_states([user], at(10)), {user: True})

    def test_only_managers_change_working_hours(self):
        agent = make_agent("shift_self@test.com", first_name="Self")
        shift = make_shift("08:00", "17:00")

        frappe.set_user(agent)
        doc = frappe.get_doc("HD Agent", agent)
        doc.append("working_hours", {"working_hours": shift})
        doc.save()
        frappe.set_user("Administrator")

        self.assertEqual(get_shift_states([agent], at(10)), {})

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

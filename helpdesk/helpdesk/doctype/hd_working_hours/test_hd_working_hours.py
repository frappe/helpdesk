# Copyright (c) 2026, Frappe Technologies and contributors
# See license.txt

from datetime import date, datetime

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
    get_working_hours,
    next_start,
)
from helpdesk.test_utils import create_agent, make_agent_manager, unique_name

DOCTYPE = "HD Working Hours"
MONDAY = date(2025, 1, 6)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def make_working_hours(rows: list[tuple], insert: bool = True):
    """rows: (workday, start, end) or (workday, start, end, break_start, break_end)."""
    keys = ("workday", "start_time", "end_time", "break_start", "break_end")
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "working_hours_name": unique_name("Shift"),
            "hours": [dict(zip(keys, row)) for row in rows],
        }
    )
    return doc.insert() if insert else doc


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment `day` days after MONDAY."""
    return datetime(2025, 1, 6 + day, hour, minute)


class TestHDWorkingHours(IntegrationTestCase):
    def test_validation(self):
        invalid = {
            "no row": ([], "at least one workday"),
            "repeated day": (
                [("Monday", "08:00", "12:00"), ("Monday", "13:00", "17:00")],
                "Repeated: Monday",
            ),
            "end before start": ([("Monday", "17:00", "08:00")], "row <u>1</u>"),
            "crosses midnight": ([("Monday", "22:00", "06:00")], "cross midnight"),
            "no start time": ([("Monday", None, "17:00")], "start_time"),
            "half a break": ([("Monday", "08:00", "17:00", "13:00")], "both Break"),
            "break outside": (
                [("Monday", "08:00", "17:00", "16:00", "18:00")],
                "Break must start",
            ),
        }
        for case, (rows, message) in invalid.items():
            with self.subTest(case):
                with self.assertRaisesRegex(frappe.ValidationError, message):
                    make_working_hours(rows)

    def test_midnight_end(self):
        evening = make_working_hours([("Monday", "16:00", "00:00")])
        self.assertEqual(evening.get_working_hours(MONDAY), [(at(0, 16), at(1, 0))])
        self.assertTrue(evening.is_working(at(0, 23, 59)))
        self.assertFalse(evening.is_working(at(1, 0)))

    def test_break_is_not_working_time(self):
        morning = make_working_hours([("Monday", "08:00", "17:00", "13:00", "14:00")])
        self.assertEqual(
            morning.get_working_hours(MONDAY),
            [(at(0, 8), at(0, 13)), (at(0, 14), at(0, 17))],
        )
        self.assertFalse(morning.is_working(at(0, 13, 30)))
        self.assertTrue(morning.is_working(at(0, 14)))
        self.assertEqual(morning.next_start(at(0, 13)), at(0, 14))

    def test_union_of_overlapping_records(self):
        morning = make_working_hours([(day, "08:00", "17:00") for day in WEEKDAYS])
        evening = make_working_hours([(day, "16:00", "00:00") for day in WEEKDAYS])
        self.assertEqual(
            get_working_hours([morning, evening], MONDAY), [(at(0, 8), at(1, 0))]
        )
        # 16:00 is inside the union, so the next start is the next morning
        self.assertEqual(next_start([morning, evening], at(0, 12)), at(1, 8))

    def test_next_start_across_weekend(self):
        weekdays = make_working_hours([(day, "08:00", "17:00") for day in WEEKDAYS])
        self.assertEqual(weekdays.next_start(at(4, 18)), at(7, 8))
        self.assertEqual(weekdays.next_start(at(0, 8)), at(1, 8))
        # Tuesday 00:00 continues Monday's stretch, so it is not a start
        overnight = make_working_hours(
            [("Monday", "16:00", "00:00"), ("Tuesday", "00:00", "06:00")]
        )
        self.assertEqual(overnight.next_start(at(0, 17)), at(7, 16))

    def test_permissions(self):
        manager = make_agent_manager()
        agent = create_agent(f"{unique_name('agent')}@example.com").name
        for ptype in ("create", "write", "delete", "read"):
            self.assertTrue(frappe.has_permission(DOCTYPE, ptype, user=manager))
        self.assertTrue(frappe.has_permission(DOCTYPE, "read", user=agent))
        for ptype in ("create", "write", "delete"):
            self.assertFalse(frappe.has_permission(DOCTYPE, ptype, user=agent))

    def test_delete_is_blocked_while_linked(self):
        record = make_working_hours([("Monday", "08:00", "17:00")])
        sla = frappe.get_last_doc("HD Service Level Agreement")
        frappe.get_doc(
            {
                "doctype": "HD SLA Working Hours",
                "parent": sla.name,
                "parenttype": sla.doctype,
                "parentfield": "working_hours",
                "working_hours": record.name,
            }
        ).db_insert()
        with self.assertRaises(frappe.LinkExistsError):
            record.delete()

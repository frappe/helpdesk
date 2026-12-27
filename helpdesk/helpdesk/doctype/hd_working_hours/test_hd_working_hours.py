# Copyright (c) 2026, Frappe Technologies and contributors
# See license.txt

from datetime import date, timedelta

import frappe
from frappe.model.rename_doc import rename_doc
from frappe.tests import IntegrationTestCase

from helpdesk.api.working_hours import agent_counts, get_agents, update_agents
from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
    get_working_hours,
)
from helpdesk.test_utils import (
    create_agent,
    linked_hours,
    make_agent_manager,
    make_working_hours,
    unique_name,
)
from helpdesk.test_utils import week_moment as at

DOCTYPE = "HD Working Hours"
MONDAY = date(2025, 1, 6)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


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
            "half a break at 00:00 as loaded": (
                [("Monday", "08:00", "17:00", timedelta(0))],
                "both Break",
            ),
            "break outside, 00:00 start as loaded": (
                [("Monday", timedelta(0), "17:00", "16:00", "18:00")],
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

    def test_union_of_overlapping_records(self):
        morning = make_working_hours([(day, "08:00", "17:00") for day in WEEKDAYS])
        evening = make_working_hours([(day, "16:00", "00:00") for day in WEEKDAYS])
        self.assertEqual(
            get_working_hours([morning, evening], MONDAY), [(at(0, 8), at(1, 0))]
        )

    def test_holiday_stops_only_its_record(self):
        """India is off on Monday 6 January, so only UK works that day."""
        holidays = frappe.get_doc(
            {
                "doctype": "HD Service Holiday List",
                "holiday_list_name": unique_name("India"),
                "from_date": "2025-01-01",
                "to_date": "2025-12-31",
                "holidays": [{"holiday_date": MONDAY, "description": "Test"}],
            }
        ).insert()
        india = make_working_hours([("Monday", "08:00", "12:00")], insert=False)
        india.holiday_list = holidays.name
        india.insert()
        uk = make_working_hours([("Monday", "14:00", "18:00")])

        self.assertEqual(india.get_working_hours(MONDAY), [])
        self.assertFalse(india.is_working(at(0, 9)))
        self.assertEqual(
            get_working_hours([india, uk], MONDAY), [(at(0, 14), at(0, 18))]
        )
        # the next Monday is no holiday
        self.assertTrue(india.is_working(at(7, 9)))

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

    def test_update_agents_keeps_other_hours(self):
        morning = make_working_hours([("Monday", "08:00", "17:00")])
        evening = make_working_hours([("Monday", "16:00", "00:00")])
        ravi = create_agent(f"{unique_name('ravi')}@example.com").name
        asha = create_agent(f"{unique_name('asha')}@example.com").name
        agent = frappe.get_doc("HD Agent", ravi)
        agent.append("working_hours", {"working_hours": evening.name})
        agent.save()

        frappe.set_user(make_agent_manager())
        update_agents(morning.name, add=[ravi, asha, ravi])
        self.assertEqual(linked_hours(ravi), [evening.name, morning.name])
        self.assertEqual(linked_hours(asha), [morning.name])

        update_agents(morning.name, remove=[ravi])
        self.assertEqual(linked_hours(ravi), [evening.name])

        frappe.set_user(asha)
        with self.assertRaises(frappe.PermissionError):
            update_agents(evening.name, add=[asha])
        self.assertEqual(linked_hours(asha), [morning.name])

    def test_update_agents_with_custom_agent_permissions(self):
        """Custom DocPerm rows replace the standard ones, so no role writes permlevel 1."""
        morning = make_working_hours([("Monday", "08:00", "17:00")])
        ravi = create_agent(f"{unique_name('ravi')}@example.com").name
        for role in ["System Manager", "Agent Manager", "Agent"]:
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": "HD Agent",
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": role,
                    "read": 1,
                    "write": 1,
                }
            ).insert()
        self.addCleanup(frappe.clear_cache, doctype="HD Agent")
        self.addCleanup(frappe.db.delete, "Custom DocPerm", {"parent": "HD Agent"})
        frappe.clear_cache(doctype="HD Agent")

        frappe.set_user(make_agent_manager())
        update_agents(morning.name, add=[ravi])
        self.assertEqual(linked_hours(ravi), [morning.name])

        update_agents(morning.name, remove=[ravi])
        self.assertEqual(linked_hours(ravi), [])

    def test_agent_counts_leave_out_inactive_agents(self):
        morning = make_working_hours([("Monday", "08:00", "17:00")])
        unused = make_working_hours([("Monday", "16:00", "00:00")])
        agents = [
            create_agent(f"{unique_name('agent')}@example.com").name for _ in range(3)
        ]
        update_agents(morning.name, add=agents)
        frappe.db.set_value("HD Agent", agents[0], "is_active", 0)

        counts = agent_counts()
        self.assertEqual(counts[morning.name], 2)
        self.assertNotIn(unused.name, counts)

    def test_get_agents_pages_on_and_off_the_hours(self):
        morning = make_working_hours([("Monday", "08:00", "17:00")])
        evening = make_working_hours([("Monday", "16:00", "00:00")])
        prefix = unique_name("pager")
        on_hours = [create_agent(f"{prefix}-{n}@example.com").name for n in range(3)]
        off_hours = create_agent(f"{prefix}-off@example.com").name
        update_agents(morning.name, add=on_hours)
        update_agents(evening.name, add=[on_hours[0], off_hours])
        frappe.db.set_value("HD Agent", on_hours[2], "is_active", 0)

        def names(**kwargs):
            return [a.name for a in get_agents(morning.name, search=prefix, **kwargs)]

        self.assertEqual(names(), on_hours[:2])
        self.assertEqual(names(limit=1), on_hours[:1])
        self.assertEqual(names(on_hours=False), [off_hours])
        self.assertEqual(
            [a.name for a in get_agents(morning.name, search="no such agent")], []
        )
        first = get_agents(morning.name, search=f"{prefix}-0@")[0]
        self.assertEqual(
            first.working_hours,
            [{"working_hours": morning.name}, {"working_hours": evening.name}],
        )

    def test_merge_rename_keeps_one_link_per_parent(self):
        first = make_working_hours([("Monday", "08:00", "17:00")])
        second = make_working_hours([("Monday", "16:00", "00:00")])
        sla = frappe.get_last_doc("HD Service Level Agreement")
        for record in (first, second):
            sla.append("working_hours", {"working_hours": record.name})
        sla.save()
        ravi = create_agent(f"{unique_name('ravi')}@example.com").name
        update_agents(first.name, add=[ravi])
        update_agents(second.name, add=[ravi])

        rename_doc(DOCTYPE, first.name, second.name, merge=True)
        sla_hours = [
            row.working_hours
            for row in frappe.get_doc(sla.doctype, sla.name).working_hours
        ]
        self.assertEqual(sla_hours.count(second.name), 1)
        self.assertEqual(linked_hours(ravi), [second.name])

    def tearDown(self):
        frappe.set_user("Administrator")

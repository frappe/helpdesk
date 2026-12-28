# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

import frappe
from frappe.model.document import Document
from frappe.tests import IntegrationTestCase, change_settings
from frappe.utils import add_to_date, now_datetime

from helpdesk.api.task import (
    cancel_open_tasks_and_set_status,
    complete_task,
    create_task,
    get_tasks,
    move_task,
)
from helpdesk.helpdesk.doctype.hd_ticket.api import merge_ticket
from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import close_tickets_after_n_days
from helpdesk.helpdesk.doctype.hd_ticket_task.exceptions import (
    OpenSubtasksError,
    OpenTasksError,
    ResolvedTicketError,
)
from helpdesk.helpdesk.doctype.hd_ticket_task.hd_ticket_task import has_permission
from helpdesk.test_utils import (
    create_agent,
    make_agent,
    make_team,
    make_ticket,
    make_ticket_task,
    resolve_ticket,
    set_ticket_status_and_communication_date,
)

TASK_AGENT = "task-agent@example.com"


class TestHDTicketTask(IntegrationTestCase):
    def setUp(self) -> None:
        self.ticket = make_ticket(subject="Ticket with tasks")

    def test_parent_from_another_ticket_is_rejected(self) -> None:
        other = make_ticket(subject="Another ticket")
        foreign_parent = make_ticket_task(other.name, "Foreign parent")
        with self.assertRaises(frappe.ValidationError):
            make_ticket_task(self.ticket.name, parent_task=foreign_parent.name)

    def test_cycle_is_rejected(self) -> None:
        parent = make_ticket_task(self.ticket.name, "Parent")
        child = make_ticket_task(self.ticket.name, "Child", parent_task=parent.name)
        parent.parent_task = child.name
        with self.assertRaises(frappe.ValidationError):
            parent.save()

    def test_tasks_nest_without_a_depth_limit(self) -> None:
        parent = make_ticket_task(self.ticket.name, "Level 1")
        for level in range(2, 6):
            parent = make_ticket_task(
                self.ticket.name, f"Level {level}", parent_task=parent.name
            )
        node = get_tasks(self.ticket.name)[0]
        while node["children"]:
            node = node["children"][0]
        self.assertEqual((node["title"], node["depth"]), ("Level 5", 4))

    def test_moving_a_subtree_under_a_deep_task(self) -> None:
        target_root = make_ticket_task(self.ticket.name, "Target root")
        target = make_ticket_task(
            self.ticket.name, "Target", parent_task=target_root.name
        )
        moved = make_ticket_task(self.ticket.name, "Moved")
        make_ticket_task(self.ticket.name, "Moved child", parent_task=moved.name)
        move_task(moved.name, new_parent=target.name)
        node = get_tasks(self.ticket.name)[0]["children"][0]["children"][0]
        self.assertEqual(node["children"][0]["depth"], 3)

    def test_move_updates_subtree_depths_and_order(self) -> None:
        first = make_ticket_task(self.ticket.name, "First")
        second = make_ticket_task(self.ticket.name, "Second")
        child = make_ticket_task(self.ticket.name, "Child", parent_task=second.name)

        move_task(second.name, new_parent=first.name, index=0)
        moved = get_tasks(self.ticket.name)[0]["children"][0]
        self.assertEqual(moved["children"][0]["name"], child.name)
        self.assertEqual(moved["children"][0]["depth"], 2)

        third = make_ticket_task(self.ticket.name, "Third")
        move_task(third.name, new_parent=None, index=0)
        roots = [t["title"] for t in get_tasks(self.ticket.name)]
        self.assertEqual(roots, ["Third", "First"])

    def test_new_subtask_goes_after_its_siblings(self) -> None:
        parent = make_ticket_task(self.ticket.name, "Parent")
        first = make_ticket_task(self.ticket.name, "First", parent_task=parent.name)
        second = make_ticket_task(self.ticket.name, "Second", parent_task=parent.name)
        self.assertGreater(second.position, first.position)

    def test_create_after_keeps_a_zero_position(self) -> None:
        first = make_ticket_task(self.ticket.name, "First", position=-1)
        make_ticket_task(self.ticket.name, "Last", position=1)
        create_task(self.ticket.name, {"title": "Middle"}, after=first.name)
        roots = [t["title"] for t in get_tasks(self.ticket.name)]
        self.assertEqual(roots, ["First", "Middle", "Last"])

    def test_completion_is_stamped_and_cleared(self) -> None:
        task = make_ticket_task(self.ticket.name)
        task.status = "Done"
        task.save()
        self.assertTrue(task.completed_on)
        self.assertEqual(task.completed_by, frappe.session.user)

        task.status = "Open"
        task.save()
        self.assertIsNone(task.completed_on)
        self.assertIsNone(task.completed_by)

    def test_parent_cannot_be_done_with_open_subtasks(self) -> None:
        parent = make_ticket_task(self.ticket.name, "Parent")
        child = make_ticket_task(self.ticket.name, "Child", parent_task=parent.name)
        parent.status = "Done"
        with self.assertRaises(OpenSubtasksError):
            parent.save()

        complete_task(parent.name, include_subtasks=1)
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", child.name, "status"), "Done"
        )
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", parent.name, "status"), "Done"
        )

    def test_assignment_follows_the_assignee(self) -> None:
        first = make_agent(TASK_AGENT, "Task Agent")
        second = make_agent("task-agent-2@example.com", "Task Agent 2")
        task = make_ticket_task(self.ticket.name, assigned_to=first)
        self.assertEqual(self.open_todo_users(task), [first])

        task.reload()
        task.assigned_to = second
        task.save()
        self.assertEqual(self.open_todo_users(task), [second])

    def test_assignee_must_be_an_active_agent(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            make_ticket_task(self.ticket.name, assigned_to="Guest")

    def test_deleting_a_task_deletes_its_subtasks(self) -> None:
        parent = make_ticket_task(self.ticket.name, "Parent")
        child = make_ticket_task(self.ticket.name, "Child", parent_task=parent.name)
        parent.delete()
        self.assertFalse(frappe.db.exists("HD Ticket Task", child.name))

    def test_deleting_the_ticket_deletes_its_tasks(self) -> None:
        task = make_ticket_task(self.ticket.name)
        frappe.delete_doc("HD Ticket", self.ticket.name)
        self.assertFalse(frappe.db.exists("HD Ticket Task", task.name))

    @change_settings("HD Settings", {"allow_resolution_with_open_tasks": 0})
    def test_guard_blocks_resolving_with_open_tasks(self) -> None:
        make_ticket_task(self.ticket.name)
        self.ticket.reload()
        self.ticket.status = "Resolved"
        with self.assertRaises(OpenTasksError):
            self.ticket.save()

    def test_guard_passes_when_tasks_are_closed(self) -> None:
        make_ticket_task(self.ticket.name, status="Done")
        make_ticket_task(self.ticket.name, status="Canceled")
        self.ticket.reload()
        self.ticket.status = "Resolved"
        self.ticket.save()
        self.assertEqual(self.ticket.status_category, "Resolved")

    @change_settings("HD Settings", {"allow_resolution_with_open_tasks": 1})
    def test_guard_passes_when_the_setting_allows_it(self) -> None:
        make_ticket_task(self.ticket.name)
        self.ticket.reload()
        self.ticket.status = "Resolved"
        self.ticket.save()
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "status"), "Resolved"
        )

    def test_guard_skips_moves_within_the_resolved_category(self) -> None:
        make_ticket_task(self.ticket.name)
        resolve_ticket(self.ticket)
        self.ticket.reload()
        self.ticket.status = "Closed"
        self.ticket.save()
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "status"), "Closed"
        )

    def test_resolved_ticket_blocks_new_tasks(self) -> None:
        resolve_ticket(self.ticket)
        with self.assertRaises(ResolvedTicketError):
            make_ticket_task(self.ticket.name)

    def test_resolved_ticket_blocks_task_changes(self) -> None:
        task = make_ticket_task(self.ticket.name)
        resolve_ticket(self.ticket)
        task.reload()
        task.status = "Done"
        with self.assertRaises(ResolvedTicketError):
            task.save()

    def test_resolved_ticket_blocks_task_deletion(self) -> None:
        task = make_ticket_task(self.ticket.name)
        resolve_ticket(self.ticket)
        with self.assertRaises(ResolvedTicketError):
            frappe.delete_doc("HD Ticket Task", task.name)
        self.assertTrue(frappe.db.exists("HD Ticket Task", task.name))

    def test_reopened_ticket_unlocks_tasks(self) -> None:
        task = make_ticket_task(self.ticket.name)
        resolve_ticket(self.ticket)
        self.ticket.reload()
        self.ticket.status = "Open"
        self.ticket.save()
        task.reload()
        task.status = "Done"
        task.save()
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", task.name, "status"), "Done"
        )

    def test_deleting_a_resolved_ticket_deletes_its_tasks(self) -> None:
        parent = make_ticket_task(self.ticket.name)
        child = make_ticket_task(self.ticket.name, parent_task=parent.name)
        resolve_ticket(self.ticket)
        frappe.delete_doc("HD Ticket", self.ticket.name)
        self.assertFalse(
            frappe.db.exists(
                "HD Ticket Task", {"name": ["in", [parent.name, child.name]]}
            )
        )

    def test_merge_moves_tasks_to_the_target(self) -> None:
        target = make_ticket(subject="Merge target")
        task = make_ticket_task(self.ticket.name)
        merge_ticket(source=self.ticket.name, target=target.name)
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", task.name, "ticket"), target.name
        )

    def test_merge_into_a_resolved_ticket_with_open_tasks_is_rejected(self) -> None:
        target = make_ticket(subject="Resolved target")
        resolve_ticket(target)
        task = make_ticket_task(self.ticket.name)
        with self.assertRaises(frappe.ValidationError):
            merge_ticket(source=self.ticket.name, target=target.name)
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", task.name, "ticket"),
            self.ticket.name,
        )

    def test_cancel_open_tasks_and_set_status(self) -> None:
        task = make_ticket_task(self.ticket.name)
        cancel_open_tasks_and_set_status(self.ticket.name, "Resolved")
        self.assertEqual(
            frappe.db.get_value("HD Ticket Task", task.name, "status"), "Canceled"
        )
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "status"), "Resolved"
        )

    def test_auto_close_skips_tickets_with_open_tasks(self) -> None:
        days = 5
        stale = add_to_date(now_datetime(), days=-(days + 1))
        with_tasks = self.ticket
        without_tasks = make_ticket(subject="No tasks")
        make_ticket_task(with_tasks.name)
        for name in (with_tasks.name, without_tasks.name):
            set_ticket_status_and_communication_date(name, "Replied", stale)

        settings = {
            "allow_resolution_with_open_tasks": 0,
            "auto_close_tickets": 1,
            "auto_close_status": "Replied",
            "auto_close_after_days": days,
        }
        with change_settings("HD Settings", settings):
            close_tickets_after_n_days()

        status = lambda name: frappe.db.get_value(
            "HD Ticket", name, "status"
        )  # noqa: E731
        self.assertEqual(status(with_tasks.name), "Replied")
        self.assertEqual(status(without_tasks.name), "Closed")

    @change_settings(
        "HD Settings",
        {
            "restrict_tickets_by_agent_group": 1,
            "do_not_restrict_tickets_without_an_agent_group": 0,
        },
    )
    def test_agent_outside_the_team_cannot_read_tasks(self) -> None:
        outsider = create_agent("task-outsider@example.com").name
        member = create_agent(TASK_AGENT).name
        team = make_team("Task Team", members=[member])
        ticket = make_ticket(subject="Team ticket", agent_group=team.name)
        task = make_ticket_task(ticket.name)
        self.assertFalse(has_permission(task, "read", user=outsider))
        self.assertTrue(has_permission(task, "read", user=member))

    def open_todo_users(self, task: Document) -> list[str]:
        return frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "HD Ticket Task",
                "reference_name": str(task.name),
                "status": "Open",
            },
            pluck="allocated_to",
        )

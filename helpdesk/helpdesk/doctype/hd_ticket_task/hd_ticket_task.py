# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.desk.form.assign_to import _add as add_assignment
from frappe.desk.form.assign_to import clear as clear_assignments
from frappe.model.document import Document
from frappe.query_builder.functions import Max
from frappe.utils import now_datetime

from helpdesk.utils import get_doc_room, is_admin, is_agent, publish_event

from .exceptions import OpenSubtasksError, ResolvedTicketError

CLOSED_STATUSES = ("Done", "Canceled")
TASKS_UPDATE_EVENT = "helpdesk:ticket-tasks-update"
READ_PTYPES = ("read", "select", "report", "export", "print")


class HDTicketTask(Document):
    def before_insert(self) -> None:
        self.set_default_position()

    def before_validate(self) -> None:
        self.reset_ticket_tasks()

    def validate(self) -> None:
        self.validate_ticket_not_resolved()
        self.validate_parent()
        self.validate_assignee()
        self.validate_completion()
        self.set_completion_stamps()

    def after_insert(self) -> None:
        self.log_activity(_("added task “{0}”").format(self.title))

    def on_update(self) -> None:
        self.sync_assignment()
        self.log_status_change()
        self.publish_update()

    def on_trash(self) -> None:
        self.validate_ticket_not_resolved()
        self.reset_ticket_tasks()
        self.log_deletion()
        self.delete_subtasks()
        clear_assignments(self.doctype, self.name, ignore_permissions=True)
        self.publish_update()

    def reset_ticket_tasks(self) -> None:
        self.flags.ticket_tasks = None

    def validate_ticket_not_resolved(self) -> None:
        """A resolved ticket's tasks are frozen; reopening the ticket unlocks them."""
        if self.flags.ignore_ticket_lock or not is_ticket_resolved(self.ticket):
            return
        frappe.throw(
            _("Reopen ticket #{0} to change its tasks.").format(self.ticket),
            ResolvedTicketError,
            title=_("Ticket is resolved"),
        )

    def get_ticket_tasks(self) -> dict[str, frappe._dict]:
        """Every task on this ticket as stored, keyed by name; read once per save."""
        if self.flags.ticket_tasks is None:
            # the caller already passed this task's (so the ticket's) permission check
            rows = frappe.get_all(
                "HD Ticket Task",
                filters={"ticket": self.ticket},
                fields=["name", "title", "parent_task", "status", "position"],
            )
            self.flags.ticket_tasks = {str(r.name): r for r in rows}
        return self.flags.ticket_tasks

    def get_children_map(self) -> dict[str, list[frappe._dict]]:
        children = defaultdict(list)
        for task in self.get_ticket_tasks().values():
            if task.parent_task:
                children[str(task.parent_task)].append(task)
        return children

    def get_descendants(self) -> list[frappe._dict]:
        """Every task below this one, each listed before its own subtasks."""
        if self.is_new():
            return []
        children = self.get_children_map()
        result, stack = [], list(children.get(str(self.name), []))
        while stack:
            task = stack.pop()
            result.append(task)
            stack.extend(children.get(str(task.name), []))
        return result

    def set_default_position(self) -> None:
        # a computed position can be 0 or below, so a flag marks it as set
        if self.flags.keep_position or self.position:
            return
        siblings = [
            t.position
            for t in self.get_ticket_tasks().values()
            # stored links are strings; a parent passed in can be an int
            if str(t.parent_task or "") == str(self.parent_task or "")
        ]
        self.position = max(siblings, default=0) + 1

    def validate_parent(self) -> None:
        if self.parent_task:
            self.validate_no_cycle(self.get_parent_row())

    def get_parent_row(self) -> frappe._dict:
        parent = self.get_ticket_tasks().get(str(self.parent_task))
        if parent:
            return parent
        if frappe.db.exists("HD Ticket Task", self.parent_task):
            frappe.throw(_("The parent task must belong to the same ticket."))
        frappe.throw(_("Parent task {0} not found.").format(self.parent_task))

    def validate_no_cycle(self, parent: frappe._dict) -> None:
        if self.is_new():
            return
        tasks = self.get_ticket_tasks()
        node, hops = parent, 0
        while node and hops <= len(tasks):
            if str(node.name) == str(self.name):
                frappe.throw(_("A task cannot be placed under itself or its subtasks."))
            node = tasks.get(str(node.parent_task)) if node.parent_task else None
            hops += 1

    def validate_assignee(self) -> None:
        if not self.assigned_to or not self.has_value_changed("assigned_to"):
            return
        if not frappe.db.exists("HD Agent", {"user": self.assigned_to, "is_active": 1}):
            frappe.throw(_("{0} is not an active agent.").format(self.assigned_to))
        self.validate_assignee_team()

    def validate_assignee_team(self) -> None:
        settings = frappe.get_cached_doc("HD Settings")
        if not (
            settings.restrict_tickets_by_agent_group and settings.assign_within_team
        ):
            return
        team = frappe.db.get_value("HD Ticket", self.ticket, "agent_group")
        if team and not frappe.db.exists(
            "HD Team Member", {"parent": team, "user": self.assigned_to}
        ):
            frappe.throw(
                _("{0} is not a member of the ticket's team {1}.").format(
                    self.assigned_to, team
                )
            )

    def validate_completion(self) -> None:
        if self.status != "Done" or not self.has_value_changed("status"):
            return
        open_subtasks = [
            t for t in self.get_descendants() if t.status not in CLOSED_STATUSES
        ]
        if open_subtasks:
            frappe.throw(
                _("Complete or cancel its {0} open subtasks first.").format(
                    len(open_subtasks)
                ),
                OpenSubtasksError,
                title=_("Open subtasks"),
            )

    def set_completion_stamps(self) -> None:
        if self.status != "Done":
            self.completed_on = None
            self.completed_by = None
        elif self.has_value_changed("status") or not self.completed_on:
            self.completed_on = now_datetime()
            self.completed_by = frappe.session.user

    def sync_assignment(self) -> None:
        if not self.has_value_changed("assigned_to"):
            return
        before = self.get_doc_before_save()
        if before and before.assigned_to:
            self.cancel_todo(before.assigned_to)
        if self.assigned_to:
            add_assignment(
                {
                    "assign_to": [self.assigned_to],
                    "doctype": self.doctype,
                    "name": self.name,
                    "description": self.title,
                },
                ignore_permissions=True,
            )

    def cancel_todo(self, user: str) -> None:
        # not assign_to.remove: it also blanks our `assigned_to` field
        todo = frappe.db.get_value(
            "ToDo",
            {
                "reference_type": self.doctype,
                "reference_name": str(self.name),
                "allocated_to": user,
                "status": "Open",
            },
        )
        if not todo:
            return
        todo = frappe.get_doc("ToDo", todo)
        todo.status = "Cancelled"
        todo.save(ignore_permissions=True)

    def log_status_change(self) -> None:
        before = self.get_doc_before_save()
        if not before or before.status == self.status:
            return
        if self.status == "Done":
            self.log_activity(_("completed task “{0}”").format(self.title))
        elif self.status == "Canceled":
            self.log_activity(_("canceled task “{0}”").format(self.title))
        elif before.status in CLOSED_STATUSES:
            self.log_activity(_("reopened task “{0}”").format(self.title))

    def log_deletion(self) -> None:
        count = len(self.get_descendants())
        if count:
            message = _("deleted task “{0}” and {1} subtasks").format(self.title, count)
        else:
            message = _("deleted task “{0}”").format(self.title)
        self.log_activity(message)

    def delete_subtasks(self) -> None:
        for child in self.get_children_map().get(str(self.name), []):
            doc = frappe.get_doc("HD Ticket Task", child.name)
            # subtasks go with their parent, also when the ticket itself is deleted
            doc.flags.ignore_ticket_lock = self.flags.ignore_ticket_lock
            doc.flags.skip_activity = True
            doc.flags.skip_publish = True
            doc.delete(ignore_permissions=True)

    def log_activity(self, message: str) -> None:
        if self.flags.skip_activity:
            return
        log_ticket_activity(self.ticket, message)

    def publish_update(self) -> None:
        if self.flags.skip_publish:
            return
        publish_event(
            TASKS_UPDATE_EVENT,
            room=get_doc_room("HD Ticket", self.ticket),
            data={"ticket_id": self.ticket},
        )


def on_doctype_update() -> None:
    frappe.db.add_index("HD Ticket Task", ["ticket", "status"])
    frappe.db.add_index("HD Ticket Task", ["ticket", "parent_task", "position"])
    frappe.db.add_index("HD Ticket Task", ["assigned_to", "status"])


def log_ticket_activity(ticket: str, message: str) -> None:
    """An Info comment on the ticket, shown in its Activity timeline."""
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "content": message,
        }
    ).insert(ignore_permissions=True)


def is_ticket_resolved(ticket: str) -> bool:
    # from the status: the ticket's stored status_category can be stale
    status = frappe.db.get_value("HD Ticket", ticket, "status")
    return (
        frappe.get_cached_value("HD Ticket Status", status, "category") == "Resolved"
    )


def get_depth(task: frappe._dict, tasks: dict[str, frappe._dict]) -> int:
    """Levels above `task` (0 for a root), from the ticket's tasks keyed by name."""
    depth = 0
    while task.parent_task and (task := tasks.get(str(task.parent_task))):
        depth += 1
        if depth > len(tasks):
            break  # a cycle; validate_no_cycle rejects saving one
    return depth


def get_open_tasks(ticket: str) -> list[dict]:
    """Open tasks with their `depth`, shallowest first, then by position."""
    # callers check access to `ticket` themselves
    rows = frappe.get_all(
        "HD Ticket Task",
        filters={"ticket": ticket},
        fields=[
            "name",
            "title",
            "status",
            "assigned_to",
            "due_date",
            "parent_task",
            "position",
        ],
    )
    tasks = {str(r.name): r for r in rows}
    open_tasks = []
    for row in rows:
        if row.status in CLOSED_STATUSES:
            continue
        row.depth = get_depth(row, tasks)
        open_tasks.append(row)
    open_tasks.sort(key=lambda t: (t.depth, t.position))
    for row in open_tasks:
        del row["parent_task"], row["position"]
    return open_tasks


def delete_ticket_tasks(ticket: str) -> None:
    roots = frappe.get_all(
        "HD Ticket Task",
        filters={"ticket": ticket, "parent_task": ["is", "not set"]},
        pluck="name",
    )
    for name in roots:
        doc = frappe.get_doc("HD Ticket Task", name)
        # the ticket is being deleted, so its tasks go whatever its status
        doc.flags.ignore_ticket_lock = True
        doc.flags.skip_activity = True
        doc.flags.skip_publish = True
        doc.delete(ignore_permissions=True)


def move_tasks_to_ticket(source: str, target: str) -> None:
    """Move every task of `source` to `target`, its roots after the target's own."""
    Task = frappe.qb.DocType("HD Ticket Task")
    is_root = Task.parent_task.isnull() | (Task.parent_task == "")
    offset = (
        frappe.qb.from_(Task)
        .select(Max(Task.position))
        .where((Task.ticket == target) & is_root)
        .run()[0][0]
        or 0
    )
    (
        frappe.qb.update(Task)
        .set(Task.position, Task.position + offset)
        .where((Task.ticket == source) & is_root)
        .run()
    )
    frappe.qb.update(Task).set(Task.ticket, target).where(Task.ticket == source).run()
    for ticket in (source, target):
        publish_event(
            TASKS_UPDATE_EVENT,
            room=get_doc_room("HD Ticket", ticket),
            data={"ticket_id": ticket},
        )


def has_permission(doc: Document, ptype: str = "read", user: str | None = None) -> bool:
    """Tasks follow their ticket: read on the ticket to read, write to change."""
    user = user or frappe.session.user
    if is_admin(user):
        return True
    if not is_agent(user):
        return False
    if not doc.ticket:
        return True
    ticket_ptype = "read" if ptype in READ_PTYPES else "write"
    return frappe.has_permission("HD Ticket", ticket_ptype, doc=doc.ticket, user=user)


def permission_query(user: str | None = None) -> str:
    from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import (
        permission_query as ticket_permission_query,
    )

    user = user or frappe.session.user
    if is_admin(user):
        return ""
    if not is_agent(user):
        return "1=0"
    ticket_condition = ticket_permission_query(user)
    if not ticket_condition:
        return ""
    return f"`tabHD Ticket Task`.ticket in (select `tabHD Ticket`.name from `tabHD Ticket` where {ticket_condition})"

import frappe
from frappe.utils import cint

from helpdesk.helpdesk.doctype.hd_ticket_task.hd_ticket_task import (
    CLOSED_STATUSES,
    TASKS_UPDATE_EVENT,
    HDTicketTask,
    get_open_tasks,
)
from helpdesk.utils import agent_only, get_doc_room, publish_event

EDITABLE_FIELDS = (
    "title",
    "description",
    "status",
    "priority",
    "assigned_to",
    "due_date",
    "parent_task",
)
TASK_FIELDS = [
    "name",
    "title",
    "description",
    "status",
    "priority",
    "assigned_to",
    "due_date",
    "parent_task",
    "position",
    "completed_on",
    "completed_by",
]
# below this gap between neighbours, sibling positions are renumbered
MIN_POSITION_GAP = 1e-6


@frappe.whitelist()
@agent_only
def get_tasks(ticket: str | int) -> list[dict]:
    """The ticket's tasks as a tree; each node carries its `children`, its `depth`
    and counts of its subtasks (`descendants`, `open_descendants`)."""
    check_ticket_access(ticket, "read")
    rows = frappe.get_list(
        "HD Ticket Task",
        filters={"ticket": ticket},
        fields=TASK_FIELDS,
        order_by="position asc",
        limit_page_length=0,
    )
    return build_tree(rows)


@frappe.whitelist()
@agent_only
def get_task_summary(ticket: str | int) -> dict:
    """Counts for the tab badge and progress bar, and the open tasks the resolve
    dialogs list."""
    check_ticket_access(ticket, "read")
    statuses = frappe.get_list(
        "HD Ticket Task",
        filters={"ticket": ticket},
        pluck="status",
        limit_page_length=0,
    )
    done = sum(1 for status in statuses if status in CLOSED_STATUSES)
    return {
        "total": len(statuses),
        "done": done,
        "open": len(statuses) - done,
        "open_tasks": get_open_tasks(ticket),
    }


@frappe.whitelist()
@agent_only
def create_task(
    ticket: str | int,
    fields: dict | str,
    parent_task: str | int | None = None,
    after: str | int | None = None,
) -> dict:
    check_ticket_access(ticket)
    task = frappe.new_doc("HD Ticket Task")
    task.update(clean_fields(fields))
    task.ticket = ticket
    if parent_task:
        task.parent_task = parent_task
    if after:
        siblings = get_siblings(ticket, task.parent_task)
        index = next(
            (i + 1 for i, s in enumerate(siblings) if str(s.name) == str(after)),
            len(siblings),
        )
        task.position = position_at(siblings, index)
        task.flags.keep_position = True
    task.insert()
    return task.as_dict()


@frappe.whitelist()
@agent_only
def update_task(name: str | int, fields: dict | str) -> dict:
    task = get_task(name)
    values = clean_fields(fields)
    if "parent_task" in values:
        values["parent_task"] = values["parent_task"] or None
        if str(values["parent_task"] or "") != str(task.parent_task or ""):
            siblings = get_siblings(task.ticket, values["parent_task"], task.name)
            task.position = position_at(siblings, len(siblings))
    task.update(values)
    task.save()
    return task.as_dict()


@frappe.whitelist()
@agent_only
def move_task(
    name: str | int, new_parent: str | int | None = None, index: int | None = None
) -> dict:
    """Reparent and/or reorder: `index` is the task's place among its new siblings."""
    task = get_task(name)
    new_parent = new_parent or None
    siblings = get_siblings(task.ticket, new_parent, task.name)
    task.parent_task = new_parent
    task.position = position_at(
        siblings, len(siblings) if index is None else cint(index)
    )
    task.save()
    return task.as_dict()


@frappe.whitelist()
@agent_only
def complete_task(name: str | int, include_subtasks: bool | int = False) -> dict:
    """Mark Done; with `include_subtasks`, first every open subtask too."""
    task = get_task(name)
    if cint(include_subtasks):
        open_subtasks = [
            t for t in task.get_descendants() if t.status not in CLOSED_STATUSES
        ]
        for row in reversed(open_subtasks):
            subtask = frappe.get_doc("HD Ticket Task", row.name)
            subtask.status = "Done"
            subtask.flags.skip_publish = True
            subtask.save()
    task.status = "Done"
    task.save()
    return task.as_dict()


@frappe.whitelist()
@agent_only
def delete_task(name: str | int) -> dict:
    """Delete the task and its subtasks; returns how many went."""
    task = get_task(name)
    count = len(task.get_descendants()) + 1
    task.delete()
    return {"deleted": count}


@frappe.whitelist()
@agent_only
def cancel_open_tasks_and_set_status(ticket: str | int, status: str) -> dict:
    """Cancel every open task on the ticket, then set its `status`; used when
    resolving it anyway. One request, so if the status fails the tasks stay open."""
    check_ticket_access(ticket)
    open_tasks = get_open_tasks(ticket)
    for row in open_tasks:
        task = frappe.get_doc("HD Ticket Task", row.name)
        task.status = "Canceled"
        task.flags.skip_publish = True
        task.save()
    doc = frappe.get_doc("HD Ticket", ticket)
    doc.status = status
    doc.save()
    if open_tasks:
        publish_event(
            TASKS_UPDATE_EVENT,
            room=get_doc_room("HD Ticket", ticket),
            data={"ticket_id": ticket},
        )
    return {"canceled": len(open_tasks)}


def check_ticket_access(ticket: str, ptype: str = "write") -> None:
    frappe.has_permission("HD Ticket", ptype, doc=ticket, throw=True)


def get_task(name: str | int) -> HDTicketTask:
    task = frappe.get_doc("HD Ticket Task", name)
    check_ticket_access(task.ticket)
    return task


def clean_fields(fields: dict | str) -> dict:
    values = frappe.parse_json(fields) or {}
    return {key: values[key] for key in EDITABLE_FIELDS if key in values}


def build_tree(rows: list[dict]) -> list[dict]:
    """Nest rows already ordered by position."""
    by_name, roots = {}, []
    for row in rows:
        row["children"] = []
        by_name[str(row["name"])] = row
    for row in rows:
        parent = by_name.get(str(row.parent_task)) if row.parent_task else None
        (parent["children"] if parent else roots).append(row)
    for root in roots:
        count_descendants(root)
    return roots


def count_descendants(node: dict, depth: int = 0) -> tuple[int, int]:
    """Set `depth` and the subtask counts on `node` and every task below it."""
    node["depth"] = depth
    total = open_count = 0
    for child in node["children"]:
        child_total, child_open = count_descendants(child, depth + 1)
        total += 1 + child_total
        open_count += (child.status not in CLOSED_STATUSES) + child_open
    node["descendants"], node["open_descendants"] = total, open_count
    return total, open_count


def get_siblings(
    ticket: str, parent_task: str | None, exclude: str | None = None
) -> list[frappe._dict]:
    filters = {
        "ticket": ticket,
        "parent_task": parent_task if parent_task else ["is", "not set"],
    }
    if exclude:
        filters["name"] = ["!=", exclude]
    # the caller checked access to `ticket`
    return frappe.get_all(
        "HD Ticket Task",
        filters=filters,
        fields=["name", "position"],
        order_by="position asc",
    )


def position_at(siblings: list[frappe._dict], index: int) -> float:
    """A position that puts a task at `index` among `siblings` (ordered by position)."""
    index = max(0, min(index, len(siblings)))
    before = siblings[index - 1].position if index > 0 else None
    after = siblings[index].position if index < len(siblings) else None
    if before is None and after is None:
        return 1
    if before is None:
        return after - 1
    if after is None:
        return before + 1
    if after - before < MIN_POSITION_GAP:
        renumber(siblings)
        return position_at(siblings, index)
    return (before + after) / 2


def renumber(siblings: list[frappe._dict]) -> None:
    for i, sibling in enumerate(siblings, start=1):
        sibling.position = i
        frappe.db.set_value(
            "HD Ticket Task", sibling.name, "position", i, update_modified=False
        )

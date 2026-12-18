# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from collections import Counter
from datetime import date, datetime, time

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count
from frappe.utils import get_weekdays, getdate


class HDWorkingHours(Document):
    """
    Weekly hours that SLA policies and agents link to, in the site's time zone.
    The helpers below work on one record; the module functions take several.
    """

    def validate(self):
        self.validate_hours()
        self.validate_unique_workdays()

    def after_rename(self, old: str, new: str, merge: bool = False):
        if merge:
            self.remove_duplicate_links()

    def validate_hours(self):
        if not self.hours:
            frappe.throw(_("Add at least one workday."))
        for row in self.hours:
            row.validate_hours()

    def validate_unique_workdays(self):
        workdays = Counter(row.workday for row in self.hours)
        repeated = [workday for workday, count in workdays.items() if count > 1]
        if repeated:
            frappe.throw(
                _("A workday can have only one row. Repeated: {0}.").format(
                    ", ".join(repeated)
                )
            )

    def remove_duplicate_links(self):
        """A merge relinks the old record's rows to this one, so a parent that had both lists it twice."""
        for child in ("HD SLA Working Hours", "HD Agent Working Hours"):
            seen = set()
            for row in frappe.get_all(
                child,
                filters={"working_hours": self.name},
                fields=["name", "parenttype", "parent"],
                order_by="parent, idx",
            ):
                if (row.parenttype, row.parent) in seen:
                    frappe.db.delete(child, row.name)
                seen.add((row.parenttype, row.parent))

    def get_working_hours(self, day: date) -> list[tuple[datetime, datetime]]:
        return get_working_hours([self], day)

    def is_working(self, at: datetime) -> bool:
        return is_working([self], at)

    def get_intervals(self, day: date) -> list[tuple[datetime, datetime]]:
        """This record's intervals on `day` without the break, not merged."""
        midnight = datetime.combine(day, time())
        weekday = get_weekdays()[day.weekday()]
        return [
            (midnight + start, midnight + end)
            for row in self.hours
            if row.workday == weekday
            for start, end in row.get_working_intervals()
        ]


def get_working_hours(
    records: list[HDWorkingHours], day: date
) -> list[tuple[datetime, datetime]]:
    """Union of the records' working intervals on `day`: sorted, overlaps and touching ends merged."""
    intervals = sorted(
        interval for record in records for interval in record.get_intervals(day)
    )
    merged = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def is_working(records: list[HDWorkingHours], at: datetime) -> bool:
    """True when any record works at `at`."""
    return any(
        start <= at < end for start, end in get_working_hours(records, getdate(at))
    )


def without_breaks(name: str) -> HDWorkingHours:
    """A copy of the record with no breaks, so a break counts as work."""
    doc = frappe.copy_doc(frappe.get_cached_doc("HD Working Hours", name))
    for row in doc.hours:
        row.break_start = row.break_end = None
    return doc


@frappe.whitelist()
def agent_counts() -> dict[str, int]:
    """Active agents linked to each record, by record name; records with none are left out."""
    frappe.has_permission("HD Agent", "read", throw=True)
    link = frappe.qb.DocType("HD Agent Working Hours")
    agent = frappe.qb.DocType("HD Agent")
    rows = (
        frappe.qb.from_(link)
        .join(agent)
        .on(link.parent == agent.name)
        .where((link.parenttype == "HD Agent") & (agent.is_active == 1))
        .groupby(link.working_hours)
        .select(link.working_hours, Count(link.parent))
        .run()
    )
    return dict(rows)


@frappe.whitelist(methods=["POST"])
def update_agents(
    working_hours: str, add: list[str] | None = None, remove: list[str] | None = None
) -> None:
    """Link or unlink agents; each agent keeps their other working hours."""
    frappe.get_doc("HD Working Hours", working_hours).check_permission("write")
    for agent in add or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        if working_hours not in {row.working_hours for row in doc.working_hours}:
            doc.append("working_hours", {"working_hours": working_hours})
            doc.save()
    for agent in remove or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        doc.working_hours = [
            row for row in doc.working_hours if row.working_hours != working_hours
        ]
        doc.save()

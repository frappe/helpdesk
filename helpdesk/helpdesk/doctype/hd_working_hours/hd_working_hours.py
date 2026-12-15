# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from collections import Counter
from datetime import date, datetime, time, timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_weekdays, getdate


class HDWorkingHours(Document):
    """
    Weekly hours that SLA policies and agents link to, in the site's time zone.
    The helpers below work on one record; the module functions take several.
    """

    def validate(self):
        if not self.hours:
            frappe.throw(_("Add at least one workday."))
        for row in self.hours:
            row.validate_hours()
        workdays = Counter(row.workday for row in self.hours)
        repeated = [workday for workday, count in workdays.items() if count > 1]
        if repeated:
            frappe.throw(
                _("A workday can have only one row. Repeated: {0}.").format(
                    ", ".join(repeated)
                )
            )

    def after_rename(self, old: str, new: str, merge: bool = False):
        if not merge:
            return
        # a merge relinks old's rows to `new`, so a parent that had both lists it twice
        for child in ("HD SLA Working Hours", "HD Agent Working Hours"):
            seen = set()
            for row in frappe.get_all(
                child,
                filters={"working_hours": new},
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

    def next_start(self, after: datetime) -> datetime | None:
        return next_start([self], after)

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


def next_start(records: list[HDWorkingHours], after: datetime) -> datetime | None:
    """
    Start of the first working stretch strictly after `after`, or None with no hours.
    A stretch that runs on past midnight does not start again at 00:00.
    """
    previous_end = None
    yesterday = getdate(after) - timedelta(days=1)
    # yesterday shows if 00:00 continues a stretch; 7 days more reach every weekday
    for offset in range(9):
        for start, end in get_working_hours(
            records, yesterday + timedelta(days=offset)
        ):
            if start > after and start != previous_end:
                return start
            previous_end = end
    return None


def shift_end(records: list[HDWorkingHours], at: datetime) -> datetime | None:
    """
    End of the working stretch that holds `at`, run on past midnight; None when off at `at`.
    A stretch with no gap in 8 days works every hour of the week, so it never ends: datetime.max.
    """
    end = None
    for offset in range(8):
        for start, stop in get_working_hours(
            records, getdate(at) + timedelta(days=offset)
        ):
            if end is None:
                if start <= at < stop:
                    end = stop
            elif start == end:
                end = stop
            elif start > end:
                return end
    return end and datetime.max


def without_breaks(name: str) -> HDWorkingHours:
    """A copy of the record with no breaks: a break is not a shift end."""
    doc = frappe.copy_doc(frappe.get_cached_doc("HD Working Hours", name))
    for row in doc.hours:
        row.break_start = row.break_end = None
    return doc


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

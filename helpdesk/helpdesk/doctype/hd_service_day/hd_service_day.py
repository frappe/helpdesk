# Copyright (c) 2019, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from datetime import timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import to_timedelta


class HDServiceDay(Document):
    """One weekday's hours, shared by SLA day tables and HD Working Hours."""

    def validate_hours(self):
        """End after start (00:00 ends at midnight); a break needs both ends and sits inside."""
        if not (is_set(self.start_time) and is_set(self.end_time)):
            # validate runs before the mandatory check, which reports the missing time
            return
        start, end = self.get_start_and_end()
        if start >= end:
            frappe.throw(
                _(
                    "End Time must be after Start Time in row <u>{0}</u>. A row cannot cross midnight: end it at 00:00 and add the rest to the next day."
                ).format(self.idx)
            )
        if not self.has_break(any):
            return
        if not self.has_break(all):
            frappe.throw(
                _(
                    "Set both Break Start and Break End in row <u>{0}</u>, or neither."
                ).format(self.idx)
            )
        times = [
            start,
            to_timedelta(self.break_start),
            to_timedelta(self.break_end),
            end,
        ]
        if not all(earlier < later for earlier, later in zip(times, times[1:])):
            frappe.throw(
                _(
                    "Break must start after Start Time, end after it starts and end before End Time in row <u>{0}</u>."
                ).format(self.idx)
            )

    def get_working_intervals(self) -> list[tuple[timedelta, timedelta]]:
        """
        Working time as (start, end) offsets from midnight: one interval, or two
        around the break. The only place that reads a row's hours.
        """
        start, end = self.get_start_and_end()
        if not self.has_break(all):
            return [(start, end)]
        return [
            (start, to_timedelta(self.break_start)),
            (to_timedelta(self.break_end), end),
        ]

    def has_break(self, check=all) -> bool:
        return check(is_set(value) for value in (self.break_start, self.break_end))

    def get_start_and_end(self) -> tuple[timedelta, timedelta]:
        start, end = to_timedelta(self.start_time), to_timedelta(self.end_time)
        # 00:00 as an end means the following midnight, since a row never crosses it
        return start, end or timedelta(days=1)


def is_set(value) -> bool:
    """00:00 loads as a falsy timedelta(0), so only None or "" is empty."""
    return value not in (None, "")

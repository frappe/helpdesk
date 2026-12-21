# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt


import json

import frappe
from frappe import _, throw
from frappe.model.document import Document
from frappe.utils import cint, formatdate, getdate, today


class OverlapError(frappe.ValidationError):
    pass


class HDServiceHolidayList(Document):
    def validate(self):
        self.validate_days()
        self.total_holidays = len(self.holidays)

    @frappe.whitelist()
    def get_weekly_off_dates(self):
        """Add each `weekly_off` day in the list's date range to its holidays table.
        Skips dates already in it. Does not save; throws if no weekly off day is set."""
        self.validate_values()
        date_list = self.get_weekly_off_date_list(self.from_date, self.to_date)
        last_idx = max(
            [cint(d.idx) for d in self.get("holidays")]
            or [
                0,
            ]
        )
        for i, d in enumerate(date_list):
            ch = self.append("holidays", {})
            ch.description = _(self.weekly_off)
            ch.holiday_date = d
            ch.weekly_off = 1
            ch.idx = last_idx + i + 1

    def validate_values(self):
        if not self.weekly_off:
            throw(_("Please select weekly off day"))

    def validate_days(self):
        if getdate(self.from_date) > getdate(self.to_date):
            throw(_("To Date cannot be before From Date"))

        for day in self.get("holidays"):
            if not (
                getdate(self.from_date)
                <= getdate(day.holiday_date)
                <= getdate(self.to_date)
            ):
                frappe.throw(
                    _("The holiday on {0} is not between From Date and To Date").format(
                        formatdate(day.holiday_date)
                    )
                )

    def get_weekly_off_date_list(self, start_date, end_date):
        start_date, end_date = getdate(start_date), getdate(end_date)

        import calendar
        from datetime import timedelta

        from dateutil import relativedelta

        date_list = []
        existing_date_list = []
        weekday = getattr(calendar, (self.weekly_off).upper())
        reference_date = start_date + relativedelta.relativedelta(weekday=weekday)

        existing_date_list = [
            getdate(holiday.holiday_date) for holiday in self.get("holidays")
        ]

        while reference_date <= end_date:
            if reference_date not in existing_date_list:
                date_list.append(reference_date)
            reference_date += timedelta(days=7)

        return date_list

    def on_update(self):
        self.recalculate_sla()

    def recalculate_sla(self):
        if self.is_new():
            return
        linked_sla = self.get_linked_slas()
        previous = frappe.flags.ignore_validation
        frappe.flags.ignore_validation = True
        # a failing ticket save must not leave validation off for the rest of the request
        try:
            for sla in linked_sla:
                linked_tickets = frappe.get_all(
                    "HD Ticket",
                    filters={"sla": sla, "status_category": ["in", ["Open"]]},
                    pluck="name",
                )

                for ticket in linked_tickets:
                    frappe.get_doc("HD Ticket", ticket).save()
        finally:
            frappe.flags.ignore_validation = previous

    def get_linked_slas(self) -> set[str]:
        """SLA policies that link a Working Hours record with this list."""
        hours = frappe.get_all(
            "HD Working Hours", filters={"holiday_list": self.name}, pluck="name"
        )
        if not hours:
            return set()
        return set(
            frappe.get_all(
                "HD SLA Working Hours",
                filters={
                    "parenttype": "HD Service Level Agreement",
                    "working_hours": ["in", hours],
                },
                pluck="parent",
            )
        )

    @frappe.whitelist()
    def clear_table(self):
        """Empty the holidays table. Does not save."""
        self.set("holidays", [])


@frappe.whitelist()
@frappe.read_only()
def get_events(start: str, end: str, filters: str | None = None):
    """Returns events for Gantt / Calendar view rendering.

    :param start: Start date-time.
    :param end: End date-time.
    :param filters: Filters (JSON).
    """
    _filters = []
    if filters:
        _filters = json.loads(filters)
    else:
        _filters = []

    if start:
        _filters.append(["HD Holiday", "holiday_date", ">", getdate(start)])
    if end:
        _filters.append(["HD Holiday", "holiday_date", "<", getdate(end)])

    return frappe.get_list(
        "HD Service Holiday List",
        fields=[
            "name",
            "`tabHD Holiday`.holiday_date",
            "`tabHD Holiday`.description",
            "`tabHD Service Holiday List`.color",
        ],
        filters=_filters,
        update={"allDay": 1},
    )


def is_holiday(hd_service_holiday_list, date=None):
    """Returns true if the given date is a holiday in the given holiday list"""
    if date is None:
        date = today()
    if hd_service_holiday_list:
        return bool(
            frappe.get_all(
                "HD Service Holiday List",
                # flake8: noqa
                dict(name=hd_service_holiday_list, holiday_date=date),
            )
        )
    else:
        return False

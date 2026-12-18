# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

from datetime import timedelta

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from helpdesk.test_utils import make_sla, make_working_hours_from_rows
from helpdesk.test_utils import set_sla_working_hours as link
from helpdesk.test_utils import unique_name, weekday_rows


class TestHDServiceHolidayList(IntegrationTestCase):
    def test_hd_service_holiday_list(self):
        today_date = getdate()
        test_holiday_dates = [
            today_date - timedelta(days=5),
            today_date - timedelta(days=4),
        ]
        hd_service_holiday_list = make_hd_service_holiday_list(
            "test_hd_service_holiday_list",
            holiday_dates=[
                {"holiday_date": test_holiday_dates[0], "description": "test holiday"},
                {"holiday_date": test_holiday_dates[1], "description": "test holiday2"},
            ],
        )
        fetched_hd_service_holiday_list = frappe.get_value(
            "HD Service Holiday List", hd_service_holiday_list.name
        )
        self.assertEqual(hd_service_holiday_list.name, fetched_hd_service_holiday_list)

    def test_linked_slas_come_through_working_hours(self):
        """A list stops the SLAs that link Working Hours with it, so their tickets are recalculated."""
        holidays = make_hd_service_holiday_list("test linked holidays")
        hours = make_working_hours_from_rows(
            weekday_rows("09:00:00", "17:00:00"), holiday_list=holidays.name
        )
        other = make_working_hours_from_rows(weekday_rows("09:00:00", "17:00:00"))
        linked = link(make_sla(unique_name("Holiday SLA")), [hours.name]).save()
        link(make_sla(unique_name("Other SLA")), [other.name]).save()

        self.assertEqual(holidays.get_linked_slas(), {linked.name})
        holidays.save()


def make_hd_service_holiday_list(
    name,
    from_date=getdate() - timedelta(days=10),
    to_date=getdate(),
    holiday_dates=None,
):
    frappe.delete_doc_if_exists("HD Service Holiday List", name, force=1)
    doc = frappe.get_doc(
        {
            "doctype": "HD Service Holiday List",
            "holiday_list_name": name,
            "from_date": from_date,
            "to_date": to_date,
            "holidays": holiday_dates,
        }
    ).insert()
    return doc

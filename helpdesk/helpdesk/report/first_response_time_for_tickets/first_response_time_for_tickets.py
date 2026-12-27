# Copyright (c) 2013, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from __future__ import unicode_literals

import frappe
from frappe.query_builder import DocType
from frappe.query_builder.functions import Avg
from frappe.utils import add_days
from pypika import Order

from helpdesk.api.sql_compat import sql_date


def execute(filters=None):
    columns = [
        {
            "fieldname": "creation_date",
            "label": "Date",
            "fieldtype": "Date",
            "width": 300,
        },
        {
            "fieldname": "first_response_time",
            "fieldtype": "Duration",
            "label": "First Response Time",
            "width": 300,
        },
    ]

    Ticket = DocType("HD Ticket")
    creation_date = sql_date(Ticket.creation)
    data = (
        frappe.qb.from_(Ticket)
        .select(
            creation_date.as_("creation_date"),
            Avg(Ticket.first_response_time).as_("avg_response_time"),
        )
        .where(Ticket.creation >= filters.from_date)
        .where(Ticket.creation < add_days(filters.to_date, 1))
        .where(Ticket.first_response_time > 0)
        .groupby(creation_date)
        .orderby(creation_date, order=Order.desc)
        .run()
    )

    return columns, data

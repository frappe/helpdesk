from unittest.mock import patch

import frappe
from frappe.query_builder import DocType
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime, nowdate

from helpdesk.api.agent_home.utils import get_ticket_count
from helpdesk.api.dashboard import HelpdeskDashboard
from helpdesk.api.sql_compat import (
    assigned_to_cond,
    assigned_to_sql,
    sql_date,
    sql_month,
    sql_year,
)
from helpdesk.helpdesk.report.first_response_time_for_tickets.first_response_time_for_tickets import (
    execute as execute_first_response_report,
)
from helpdesk.setup.install import add_fts_index
from helpdesk.test_utils import create_agent, make_ticket, unique_email


class TestSqlCompat(IntegrationTestCase):
    def test_date_year_month_dialects(self):
        Ticket = DocType("HD Ticket")

        with patch.object(frappe.db, "db_type", "postgres"):
            self.assertIn("CAST(", sql_date(Ticket.creation).get_sql())
            self.assertIn("AS DATE", sql_date(Ticket.creation).get_sql().upper())
            self.assertIn("EXTRACT(YEAR", sql_year(Ticket.creation).get_sql().upper())
            self.assertIn("EXTRACT(MONTH", sql_month(Ticket.creation).get_sql().upper())

        with patch.object(frappe.db, "db_type", "sqlite"):
            self.assertIn("DATE(", sql_date(Ticket.creation).get_sql().upper())
            self.assertIn("strftime('%Y'", sql_year(Ticket.creation).get_sql())
            self.assertIn("strftime('%m'", sql_month(Ticket.creation).get_sql())

        with patch.object(frappe.db, "db_type", "mariadb"):
            self.assertIn("DATE(", sql_date(Ticket.creation).get_sql().upper())
            self.assertIn("YEAR(", sql_year(Ticket.creation).get_sql().upper())
            self.assertIn("MONTH(", sql_month(Ticket.creation).get_sql().upper())

    def test_assigned_to_dialects(self):
        Ticket = DocType("HD Ticket")
        user = "agent@example.com"

        for db_type in ("postgres", "sqlite"):
            with patch.object(frappe.db, "db_type", db_type):
                cond_sql = assigned_to_cond(Ticket._assign, user).get_sql()
                self.assertIn("LIKE", cond_sql.upper())
                self.assertIn('"agent@example.com"', cond_sql)
                self.assertNotIn("JSON_SEARCH", cond_sql.upper())

                raw_sql = assigned_to_sql("`tabHD Ticket`._assign", user)
                self.assertIn("LIKE", raw_sql.upper())
                self.assertNotIn("JSON_SEARCH", raw_sql.upper())

        with patch.object(frappe.db, "db_type", "mariadb"):
            self.assertIn(
                "JSON_SEARCH", assigned_to_cond(Ticket._assign, user).get_sql()
            )
            self.assertIn(
                "JSON_SEARCH", assigned_to_sql("`tabHD Ticket`._assign", user)
            )

    def test_add_fts_index_skips_non_mariadb(self):
        for db_type in ("postgres", "sqlite"):
            with (
                patch.object(frappe.db, "db_type", db_type),
                patch("helpdesk.setup.install.add_index_if_not_exists") as mock_add,
            ):
                add_fts_index()
                mock_add.assert_not_called()

    def test_get_ticket_count_handles_timestamp_is_set_and_between(self):
        ticket = make_ticket(subject="Pending customer reply")
        frappe.db.set_value(
            "HD Ticket", ticket.name, "last_customer_response", now_datetime()
        )
        today = nowdate()
        count = get_ticket_count(
            [
                ["name", "=", ticket.name],
                ["last_customer_response", "is", "set"],
                ["creation", "between", [add_days(today, -1), today]],
            ]
        )
        self.assertEqual(count, 1)

    def test_ticket_trend_handles_zero_sla_resolved_denominator(self):
        agent = create_agent(unique_email("trend-zero-denom")).name
        ticket = make_ticket(subject="Open without resolved SLA")
        ticket.assign_agent(agent)
        frappe.db.set_value("HD Ticket", ticket.name, "creation", "2031-04-10 10:00:00")

        filters = frappe._dict(
            from_date="2031-04-09", to_date="2031-04-11", agent=agent
        )
        rows = HelpdeskDashboard(filters).get_ticket_trend_data()["data"]
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["SLA Fulfilled"])

    def test_first_response_time_report_executes(self):
        ticket = make_ticket(subject="Report ticket")
        frappe.db.set_value("HD Ticket", ticket.name, "first_response_time", 120)
        today = nowdate()
        columns, data = execute_first_response_report(
            frappe._dict(from_date=add_days(today, -1), to_date=today)
        )
        self.assertEqual(len(columns), 2)
        self.assertTrue(len(data) >= 1)

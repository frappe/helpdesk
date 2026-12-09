from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils import get_system_timezone
from frappe.utils.logging import connection_for

from helpdesk.helpdesk.hooks.studio_app import (
    escape_for_shell,
    get_boot,
    send_help_landings,
)
from helpdesk.test_utils import make_contact


class TestPageShell(UnitTestCase):
    def test_a_brand_name_cannot_break_out_of_the_shell(self) -> None:
        # renderer.html prints it in <title> and inside a JS string
        escaped = escape_for_shell('Acme "Help" </title><script>\\\nx')
        for unsafe in ('"', "<", ">", "\\", "\n"):
            self.assertNotIn(unsafe, escaped)

    def test_an_empty_value_stays_empty(self) -> None:
        self.assertEqual(escape_for_shell(None), "")


class TestBoot(IntegrationTestCase):
    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_the_boot_carries_the_customer_timezone(self) -> None:
        customer = make_contact("boot_customer")["user"]
        frappe.db.set_value("User", customer, "time_zone", "Asia/Tokyo")
        frappe.set_user(customer)
        self.assertEqual(get_boot()["user_timezone"], "Asia/Tokyo")

    def test_without_a_timezone_the_boot_carries_the_system_one(self) -> None:
        customer = make_contact("boot_customer_without_zone")["user"]
        frappe.db.set_value("User", customer, "time_zone", None)
        frappe.db.set_value("User", "Guest", "time_zone", "Asia/Tokyo")
        for user in (customer, "Guest"):
            frappe.set_user(user)
            self.assertEqual(get_boot()["user_timezone"], get_system_timezone())


@patch("helpdesk.helpdesk.hooks.studio_app.is_pulse_enabled", return_value=True)
class TestHelpLandings(IntegrationTestCase):
    def setUp(self) -> None:
        connection_for("Web Page View").sql(
            "DELETE FROM `tabWeb Page View` WHERE creation >= %s AND creation < %s",
            ("2026-03-01", "2026-03-03"),
        )

    def test_landings_and_visitors_on_help_are_counted_for_yesterday(self, _) -> None:
        self.log_view("help", "visitor-1", "2026-03-01 09:00:00")
        self.log_view("help/", "visitor-1", "2026-03-01 18:00:00")
        self.log_view("help", "visitor-2", "2026-03-01 23:59:00")
        self.log_view("help/articles/one", "visitor-3", "2026-03-01 10:00:00")
        self.log_view("help", "visitor-4", "2026-03-02 00:01:00")
        properties = self.send("2026-03-02")
        self.assertEqual(properties["day"], "2026-03-01")
        self.assertEqual((properties["landings"], properties["visitors"]), (3, 2))

    def test_nothing_is_sent_with_telemetry_off(self, is_pulse_enabled) -> None:
        is_pulse_enabled.return_value = False
        with patch("helpdesk.helpdesk.hooks.studio_app.capture_event") as capture_event:
            send_help_landings()
        capture_event.assert_not_called()

    def log_view(self, path: str, visitor_id: str, at: str) -> None:
        with self.freeze_time(at):
            frappe.get_doc(
                {"doctype": "Web Page View", "path": path, "visitor_id": visitor_id}
            ).insert(ignore_permissions=True)

    def send(self, day: str) -> dict:
        with (
            self.freeze_time(f"{day} 00:05:00"),
            patch("helpdesk.helpdesk.hooks.studio_app.capture_event") as capture_event,
        ):
            send_help_landings()
        event, properties = capture_event.call_args.args
        self.assertEqual(event, "help_home_daily_landings")
        return properties

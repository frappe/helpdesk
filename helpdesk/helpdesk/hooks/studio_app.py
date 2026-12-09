import frappe
from frappe.utils import add_days, escape_html, get_system_timezone, today
from frappe.utils.logging import connection_for
from frappe.utils.telemetry import is_pulse_enabled
from frappe.website.doctype.web_page_view.web_page_view import is_tracking_enabled
from frappe.website.utils import get_home_page

from helpdesk.api.config import get_favicon
from helpdesk.utils import (
    can_read_knowledge_base,
    capture_customer_event,
    capture_event,
)


def get_boot() -> dict:
    """In boot so the timezone is there before the first date renders."""
    return {
        "system_timezone": get_system_timezone(),
        # The zone the customer picked in Settings, else the system's, as on the desk.
        # Guest has a zone too, set at install, which says nothing about the visitor.
        "user_timezone": (
            frappe.session.user != "Guest"
            and frappe.db.get_value("User", frappe.session.user, "time_zone")
        )
        or get_system_timezone(),
        # Read before the first render, so a private knowledge base never flashes for a guest
        "send_guest_to_login": not can_read_knowledge_base(),
        # Frappe renders the home page at `/` instead of redirecting to it
        "home_page": "/" + get_home_page().lstrip("/"),
        # Pages put it in their tab title before get_config answers
        "brand_name": get_brand_name(),
        "enable_view_tracking": bool(is_tracking_enabled()),
    }


def update_website_context(context):
    """The portal shows the desk's brand name and favicon before its scripts load.
    A favicon set on the Studio app itself wins."""
    doc = context.get("doc")
    if doc and doc.doctype == "Studio App" and doc.name == "helpdesk":
        context.app_title = escape_for_shell(get_brand_name())
        context.favicon = context.favicon or escape_for_shell(get_favicon())
        # Once a day per customer, for daily active customers
        if frappe.session.user != "Guest":
            capture_customer_event("customer_portal_visited", interval="1d")


def escape_for_shell(value: str | None) -> str:
    """Frappe's renderer.html prints these unescaped, inside HTML and a JS string."""
    value = escape_html(value or "").replace("\\", "&#92;")
    return " ".join(value.splitlines())


def get_brand_name() -> str:
    return frappe.db.get_single_value("HD Settings", "brand_name") or "Helpdesk"


def send_help_landings():
    """Daily: yesterday's page loads of /help, counted from Web Page View, which the
    portal fills only when the site turns on view tracking."""
    if not is_pulse_enabled():
        return
    day = add_days(today(), -1)
    landings, visitors = connection_for("Web Page View").sql(
        """SELECT COUNT(*), COUNT(DISTINCT visitor_id) FROM `tabWeb Page View`
        WHERE path IN ('help', 'help/') AND creation >= %s AND creation < %s""",
        (day, today()),
    )[0]
    capture_event(
        "help_home_daily_landings",
        {
            "day": day,
            "landings": landings,
            "visitors": visitors,
            "view_tracking": bool(is_tracking_enabled()),
        },
    )

import frappe
from frappe import _
from frappe.core.doctype.user.user import needs_password_setup
from frappe.desk.page.setup_wizard.setup_wizard import get_setup_wizard_url
from frappe.integrations.frappe_providers.frappecloud_billing import is_fc_site
from frappe.utils import get_system_timezone
from frappe.utils.jinja_globals import is_rtl
from frappe.utils.telemetry import capture

from helpdesk.api.config import get_config
from helpdesk.api.setup import is_setup_pending
from helpdesk.helpdesk.doctype.hd_settings.helpers import get_customer_home_page
from helpdesk.integrations import frappe_cloud
from helpdesk.utils import get_agent_name, is_agent

no_cache = 1


def get_context(context):
    frappe.db.commit()  # nosemgrep
    redirect_to_site_setup()
    redirect_customer_home()
    context.boot = get_boot()

    # telemetry
    if frappe.session.user != "Guest":
        capture("active_site", "helpdesk")
    return context


def redirect_to_site_setup():
    """The site's own setup wizard comes before the app. Only for those who can
    finish it, and not on a site that opted out of the wizard. Helpdesk's first-run
    setup (`setup_pending`) starts once this one is done."""
    if (
        frappe.is_setup_complete()
        or frappe.conf.skip_setup_wizard
        or "System Manager" not in frappe.get_roles()
    ):
        return
    frappe.local.flags.redirect_location = get_setup_wizard_url()
    raise frappe.Redirect(302)


def redirect_customer_home():
    """`/helpdesk` is the home of agents and customers alike (`get_user_home_page`),
    so a user who is both lands on the desk. Customers go on to the portal from here."""
    # as `has_desk_access` in api/auth.py
    if (
        frappe.session.user == "Guest"
        or is_agent()
        or "System Manager" in frappe.get_roles()
    ):
        return
    # Deep links stay with the desk router, which sends customers to the same page on the portal
    if frappe.request.path.rstrip("/") not in ("", "/helpdesk"):
        return
    frappe.local.flags.redirect_location = get_customer_home_page()
    # 302: the target follows HD Settings and the user's roles, so browsers must not cache it
    raise frappe.Redirect(302)


@frappe.whitelist(methods=["POST"], allow_guest=True, rate_limit=None)  # nosemgrep
def get_context_for_dev():
    """The helpdesk app's boot data, for the frontend dev server.
    Session user, agent, site, formats, timezone, CSRF token and installed apps.
    Developer mode only."""
    if not frappe.conf.developer_mode:
        frappe.throw(_("This method is only meant for developer mode"))
    return get_boot()


def get_boot():
    return frappe._dict(
        {
            "default_route": get_default_route(),
            "customer_home_page": get_customer_home_page(),
            "site_name": frappe.local.site,
            "read_only_mode": frappe.flags.read_only,
            "csrf_token": frappe.sessions.get_csrf_token(),
            "setup_complete": frappe.is_setup_complete(),
            "setup_pending": is_setup_pending(),
            "needs_password_setup": frappe.session.user != "Guest"
            and needs_password_setup(),
            "is_fc_site": is_fc_site(),
            "session_user": frappe.session.user,
            "agent": get_agent_name(),
            "date_format": frappe.get_system_settings("date_format"),
            "time_format": frappe.get_system_settings("time_format"),
            "default_country": frappe.db.get_default("country"),
            "timezone": {
                "system": get_system_timezone(),
                "user": frappe.db.get_value("User", frappe.session.user, "time_zone")
                or get_system_timezone(),
            },
            "lang": frappe.local.lang,
            "dir": "rtl" if is_rtl() else "ltr",
            "apps": frappe.get_installed_apps(),
            "cloud_settings": frappe_cloud.get_boot_context(),
            "hd_config": get_config(),
        }
    )


def get_default_route():
    return "/helpdesk"

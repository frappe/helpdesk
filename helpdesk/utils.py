import functools
import json
import re
from urllib.parse import urlparse

import frappe
import phonenumbers
from bs4 import BeautifulSoup
from frappe import _
from frappe.model.document import Document
from frappe.query_builder import Order
from frappe.realtime import get_site_room
from frappe.utils import floor, validate_url
from frappe.utils.safe_exec import get_safe_globals
from frappe.utils.telemetry import capture as _capture
from phonenumbers import NumberParseException
from phonenumbers import PhoneNumberFormat as PNF
from pypika.functions import Replace

CUSTOMER_PORTAL_ROOT = "/help"

# a semicolon inside brackets, as in url(a;b), ends no declaration
STYLE_DECLARATION = re.compile(r"(?:[^;(]|\([^)]*\)?)+")
COLOR_FUNCTION = re.compile(r"\b(?:rgb|hsl)a?\([^()]*\)", re.IGNORECASE)


def check_permissions(doctype, parent, doc=None):
    kwargs = {"user": frappe.session.user, "doc": doc, "parent_doctype": parent}
    if not (
        frappe.has_permission(doctype, "select", **kwargs)
        or frappe.has_permission(doctype, "read", **kwargs)
    ):
        frappe.throw(
            _("Insufficient Permission for {0}").format(doctype), frappe.PermissionError
        )


def is_admin(user: str = None) -> bool:
    """
    Check whether `user` is an admin

    :param user: User to check against, defaults to current user
    :return: Whether `user` is an admin
    """
    user = user or frappe.session.user
    return user == "Administrator"


def is_agent(user: str | None = None) -> bool:
    """
    Check whether `user` is an agent

    :param user: User to check against, defaults to current user
    :return: Whether `user` is an agent
    """
    user = user or frappe.session.user
    if is_admin(user):
        return True
    # a deactivated agent keeps their roles; the record decides when there is one
    active = frappe.db.get_value("HD Agent", user, "is_active")
    if active is not None:
        return bool(active)
    roles = frappe.get_roles(user)
    return "Agent Manager" in roles or "Agent" in roles


def get_agent_name(user: str = None) -> str | None:
    """
    Get the HD Agent name for `user`

    The HD Agent's name is the user (see HD Agent controller), so this
    returns the user when an agent record exists, else None.

    :param user: User to check against, defaults to current user
    :return: HD Agent name, or None if `user` is not an agent
    """
    user = user or frappe.session.user
    return user if frappe.db.exists("HD Agent", user) else None


def publish_event(
    event: str,
    room: str | None = None,
    data: dict | None = None,
    user: str | None = None,
):
    """
    Publish `event` to a room with `data`; without a room, to desk users only
    (the website room reaches guests, and events can name agents).

    :param event: Event name. Example: "refetch_resource"
    :param data: Data to be sent with the event
    :param user: User to send the event to, defaults to current user
    """
    room = room or get_site_room()
    user = user or frappe.session.user
    frappe.publish_realtime(
        event, message=data, room=room, after_commit=True, user=user
    )


def get_doc_room(doctype: str, name: str) -> str:
    return f"open_doc:{doctype}/{name}"


def capture_event(
    event: str, properties: dict | None = None, interval: str | None = None
):
    return _capture(event, "helpdesk", properties=properties, interval=interval)


def capture_customer_event(
    event: str, properties: dict | None = None, interval: str | None = None
):
    """Customer portal success metrics; skipped for agents, who also use the portal."""
    if not is_agent():
        capture_event(event, properties, interval)


def get_user_contact(user: str | None = None) -> str | None:
    return frappe.db.get_value("Contact", {"user": user or frappe.session.user})


def get_customers(user: str = "", contact: str = "", get_roles=False):
    """
    Get `Customer` from `Contact`

    :param contact: Contact which belongs to a customer
    :param user: User to check against, defaults to current user
    :return: Customer `name` if available
    """
    if not contact:
        contact = get_user_contact(user)

    HDCustomer = frappe.qb.DocType("HD Customer")
    HDCustomerMember = frappe.qb.DocType("HD Customer Member")

    query = (
        frappe.qb.from_(HDCustomerMember)
        .where(HDCustomerMember.contact_name == contact)
        .join(HDCustomer)
        .on(HDCustomer.name == HDCustomerMember.parent)
        .select(HDCustomer.name, HDCustomerMember.is_manager)
        .distinct()
    ).run(as_dict=True)
    customers = [d.get("name") for d in query]
    if get_roles:
        customers = [
            {"name": d.get("name"), "is_manager": d.get("is_manager")} for d in query
        ]

    return tuple(customers)


def extract_mentions(html):
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    mentions = []
    for d in soup.find_all("span", attrs={"data-type": "mention"}):
        mentions.append(
            frappe._dict(full_name=d.get("data-label"), email=d.get("data-id"))
        )
    return mentions


def alphanumeric_to_int(s: str) -> int | None:
    """
    Get int from alphanumeric string, using regex
    String example: "foo-123" -> 123


    :param s: Alphanumeric string to be searched for
    :return: Integer if a number is found
    """
    s = re.search(r"\d+", s)

    if not s:
        return

    return int(s.group(0))


def get_context(d: Document) -> dict:
    """
    Get safe context for `safe_eval`

    :param doc: `Document` to add in context
    :return: Context with `doc` and safe variables
    """
    utils = get_safe_globals().get("frappe").get("utils")
    return {
        "doc": d.as_dict(),
        "frappe": frappe._dict(utils=utils),
    }


def agent_only(fn):
    """Decorator to validate if user is an agent."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_agent():
            frappe.throw(
                msg=_("You are not permitted to access this resource."),
                title=_("Not Allowed"),
                exc=frappe.PermissionError,
            )

        return fn(*args, **kwargs)

    return wrapper


def can_read_knowledge_base() -> bool:
    """Signed-in users always can; guests only while the knowledge base is public."""
    return frappe.session.user != "Guest" or bool(
        frappe.db.get_single_value("HD Settings", "public_knowledge_base")
    )


def is_safe_link(url: str) -> bool:
    """A web link with a host, a mailto: link or a path on this site."""
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        return bool(parsed.netloc)
    return validate_url(url, valid_schemes=("mailto", ""))


def get_safe_style(style: str) -> str:
    """The style without url(), image-set() and the like, which load files; colors stay."""
    return ";".join(
        declaration
        for declaration in STYLE_DECLARATION.findall(style)
        if "(" not in COLOR_FUNCTION.sub("", declaration)
    )


def is_agent_manager(user: str | None = None) -> bool:
    """
    Check whether `user` may manage other agents

    :param user: User to check against, defaults to current user
    :return: Whether `user` is an agent manager, system manager or admin
    """
    user = user or frappe.session.user
    # as in is_agent: Administrator is never restricted
    if is_admin(user):
        return True
    # a deactivated agent keeps their roles
    if frappe.db.get_value("HD Agent", user, "is_active") == 0:
        return False
    roles = set(frappe.get_roles(user))
    return bool(roles & {"Administrator", "System Manager", "Agent Manager"})


def agent_manager_only(fn):
    """Decorator to validate if user is an agent manager."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_agent_manager():
            frappe.throw(
                msg=_("You are not permitted to access this resource."),
                title=_("Not Allowed"),
                exc=frappe.PermissionError,
            )

        return fn(*args, **kwargs)

    return wrapper


def get_agents_team(user: str | None = None):
    """Teams the user belongs to. Defaults to the session user."""
    user = user or frappe.session.user
    Team = frappe.qb.DocType("HD Team")
    TeamMember = frappe.qb.DocType("HD Team Member")

    teams = (
        frappe.qb.from_(TeamMember)
        .join(Team)
        .on(Team.name == TeamMember.parent)
        .where(TeamMember.user == user)
        .where(Team.disabled == 0)
        .select(Team.team_name, Team.ignore_restrictions)
        .run(as_dict=True)
    )
    return teams


contact_default_columns = [
    {
        "label": "Name",
        "type": "Data",
        "key": "full_name",
        "width": "17rem",
    },
    {
        "label": "Email",
        "type": "Data",
        "key": "email_id",
        "width": "17rem",
    },
    {
        "label": "Mobile",
        "type": "Data",
        "key": "mobile_no",
        "width": "12rem",
    },
    {
        "label": "Created On",
        "type": "Datetime",
        "key": "creation",
        "width": "8rem",
    },
]

contact_default_rows = ["name", "email_id", "mobile_no", "image", "creation"]

call_log_default_columns = [
    {
        "label": "Name",
        "type": "Data",
        "key": "name",
        "width": "9rem",
    },
    {
        "label": "Caller",
        "type": "Link",
        "key": "caller",
        "options": "User",
        "width": "12rem",
    },
    {
        "label": "Receiver",
        "type": "Link",
        "key": "receiver",
        "options": "User",
        "width": "12rem",
    },
    {
        "label": "Type",
        "type": "Select",
        "key": "type",
        "width": "9rem",
    },
    {
        "label": "Medium",
        "type": "Select",
        "key": "telephony_medium",
        "width": "9rem",
    },
    {
        "label": "Status",
        "type": "Select",
        "key": "status",
        "width": "9rem",
    },
    {
        "label": "Duration",
        "type": "Duration",
        "key": "duration",
        "width": "6rem",
    },
    {
        "label": "From (number)",
        "type": "Data",
        "key": "from",
        "width": "9rem",
    },
    {
        "label": "To (number)",
        "type": "Data",
        "key": "to",
        "width": "9rem",
    },
    {
        "label": "Created On",
        "type": "Datetime",
        "key": "creation",
        "width": "8rem",
    },
]


def seconds_to_duration(seconds):
    if not seconds:
        return "0s"

    hours = floor(seconds // 3600)
    minutes = floor((seconds % 3600) // 60)
    seconds = floor((seconds % 3600) % 60)

    # 1h 0m 0s -> 1h
    # 0h 1m 0s -> 1m
    # 0h 0m 1s -> 1s
    # 1h 1m 0s -> 1h 1m
    # 1h 0m 1s -> 1h 1s
    # 0h 1m 1s -> 1m 1s
    # 1h 1m 1s -> 1h 1m 1s

    if hours and minutes and seconds:
        return f"{hours}h {minutes}m {seconds}s"
    elif hours and minutes:
        return f"{hours}h {minutes}m"
    elif hours and seconds:
        return f"{hours}h {seconds}s"
    elif minutes and seconds:
        return f"{minutes}m {seconds}s"
    elif hours:
        return f"{hours}h"
    elif minutes:
        return f"{minutes}m"
    elif seconds:
        return f"{seconds}s"
    else:
        return "0s"


def parse_phone_number(phone_number, default_country="IN"):
    try:
        # Parse the number
        number = phonenumbers.parse(phone_number, default_country)

        # Get various information about the number
        result = {
            "is_valid": phonenumbers.is_valid_number(number),
            "country_code": number.country_code,
            "national_number": str(number.national_number),
            "formats": {
                "international": phonenumbers.format_number(number, PNF.INTERNATIONAL),
                "national": phonenumbers.format_number(number, PNF.NATIONAL),
                "E164": phonenumbers.format_number(number, PNF.E164),
                "RFC3966": phonenumbers.format_number(number, PNF.RFC3966),
            },
            "type": phonenumbers.number_type(number),
            "country": phonenumbers.region_code_for_number(number),
            "is_possible": phonenumbers.is_possible_number(number),
        }

        return {"success": True, **result}
    except NumberParseException as e:
        return {"success": False, "error": str(e)}


def get_contact(phone_number):
    if not phone_number:
        return {"mobile_no": phone_number}

    cleaned_number = (
        phone_number.strip()
        .replace(" ", "")
        .replace("-", "")
        .replace("(", "")
        .replace(")", "")
        .replace("+", "")
    )

    # Check if the number is associated with a contact
    Contact = frappe.qb.DocType("Contact")
    query = (
        frappe.qb.from_(Contact)
        .select(Contact.name, Contact.full_name, Contact.image, Contact.phone)
        .where(
            normalize_phone_column(Contact.phone).like(f"%{cleaned_number}%")
            | normalize_phone_column(Contact.mobile_no).like(f"%{cleaned_number}%")
        )
        .orderby("modified", order=Order.desc)
    )
    contacts = query.run(as_dict=True)
    return contacts[0] if contacts else {"mobile_no": phone_number}


def normalize_phone_column(column):
    """Strip the separators people type into phone numbers, for matching in SQL."""
    for character in (" ", "-", "(", ")", "+"):
        column = Replace(column, character, "")
    return column


def get_contact_by_phone_number(phone_number):
    """Get contact by phone number."""
    number = parse_phone_number(phone_number)
    if number.get("is_valid"):
        return get_contact(number.get("national_number"))
    else:
        return get_contact(phone_number)


def get_contact_by_international_number(phone_number: str) -> str | None:
    """The latest Contact whose phone or mobile is exactly this number, stored with or without its country code."""
    digits = phone_number.lstrip("+")
    candidates = [digits]
    number = parse_phone_number(f"+{digits}")
    if number.get("is_valid"):
        candidates += [number["national_number"], f"0{number['national_number']}"]
    Contact = frappe.qb.DocType("Contact")
    names = (
        frappe.qb.from_(Contact)
        .select(Contact.name)
        .where(
            normalize_phone_column(Contact.phone).isin(candidates)
            | normalize_phone_column(Contact.mobile_no).isin(candidates)
        )
        .orderby(Contact.modified, order=Order.desc)
        .limit(1)
        .run(pluck=True)
    )
    return names[0] if names else None


def parse_call_log(call):
    call["show_recording"] = False
    call["_duration"] = seconds_to_duration(call.get("duration"))
    if call.get("type") == "Incoming":
        call["activity_type"] = "incoming_call"
        contact = get_contact_by_phone_number(call.get("from"))
        receiver = (
            frappe.db.get_values(
                "User", call.get("receiver"), ["full_name", "user_image"]
            )[0]
            if call.get("receiver")
            else [None, None]
        )
        call["_caller"] = {
            "label": contact.get("full_name", "Unknown"),
            "image": contact.get("image"),
        }
        call["_receiver"] = {
            "label": receiver[0] or "Unknown",
            "image": receiver[1] or "",
        }
    elif call.get("type") == "Outgoing":
        call["activity_type"] = "outgoing_call"
        contact = get_contact_by_phone_number(call.get("to"))
        caller = (
            frappe.db.get_values(
                "User", call.get("caller"), ["full_name", "user_image"]
            )[0]
            if call.get("caller")
            else [None, None]
        )
        call["_caller"] = {
            "label": caller[0] or "Unknown",
            "image": caller[1] or "",
        }
        call["_receiver"] = {
            "label": contact.get("full_name", "Unknown"),
            "image": contact.get("image"),
        }

    return call


def parse_call_logs(calls):
    return [parse_call_log(call) for call in calls] if calls else []


def is_json_valid(json_string):
    try:
        json.loads(json_string)
        return True
    except json.JSONDecodeError:
        return False


def is_frappe_version(version: str, above: bool = False, below: bool = False):
    from frappe.pulse.utils import get_frappe_version

    current_version = get_frappe_version()
    major_version = int(current_version.split(".")[0])
    target_version = int(version.split(".")[0])

    if above:
        return major_version >= target_version
    if below:
        return major_version < target_version
    return major_version == target_version


def format_time_difference(dt, context="ago"):
    if not dt:
        return ""
    now = frappe.utils.now_datetime()
    if isinstance(dt, str):
        dt = frappe.utils.get_datetime(dt)

    if context == "until":
        diff = dt - now
        past_label = "overdue"
    else:
        diff = now - dt
        past_label = "0m"

    total_seconds = diff.total_seconds()

    if total_seconds < 0:
        return past_label

    if total_seconds < 3600:
        return f"{int(total_seconds // 60)}m"
    elif total_seconds < 86400:
        return f"{int(total_seconds // 3600)}h"
    else:
        return f"{int(total_seconds // 86400)}d"


def get_country_from_timezone(time_zone: str):
    country = frappe.db.get_value(
        "Country", {"time_zones": ["like", f"%{time_zone}%"]}, "name"
    )
    return country or None

from datetime import datetime

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import (
    add_permission,
    setup_custom_perms,
    update_permission_property,
)

from helpdesk.consts import DEFAULT_ARTICLE_CATEGORY, DEFAULT_SLA
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import CUSTOMER_ROLES
from helpdesk.helpdesk.doctype.hd_settings.helpers import clear_website_home_page
from helpdesk.patches.link_sla_working_hours import make_working_hours
from helpdesk.setup.comments import setup_comments_and_notifications
from helpdesk.setup.default_views import add_default_views

from .default_template import create_default_template
from .file import create_helpdesk_folder
from .ticket_feedback import create_ticket_feedback_options
from .ticket_type import create_fallback_ticket_type, create_ootb_ticket_types
from .welcome_ticket import create_welcome_ticket


def before_uninstall():
    # The portal's route goes with the app
    clear_website_home_page()
    clear_customer_role_home_page()


def after_install():
    create_custom_fields(get_custom_fields())
    add_default_status()
    add_default_agent_status()
    add_default_categories_and_articles()
    add_default_ticket_priorities()
    add_default_sla()
    add_default_agent_groups()
    update_agent_role_permissions()
    add_agent_manager_permissions()
    grant_own_telephony_agent_access()
    setup_comments_and_notifications()
    setup_customer_role()
    add_default_assignment_rule()
    create_default_template()
    create_fallback_ticket_type()
    create_helpdesk_folder()
    create_ootb_ticket_types()
    create_welcome_ticket()
    create_ticket_feedback_options()
    add_property_setters()
    add_website_settings_permission()
    add_default_views()
    # Always keep this at last, because sql_ddl makes the db commit
    add_fts_index()


def add_default_categories_and_articles():
    category = frappe.db.exists("HD Article Category", DEFAULT_ARTICLE_CATEGORY)
    if not category:
        category = frappe.get_doc(
            {
                "doctype": "HD Article Category",
                "category_name": DEFAULT_ARTICLE_CATEGORY,
            }
        ).insert()
        category = category.name
    # TODO: create 4 articles sharing information about helpdesk
    frappe.get_doc(
        {
            "doctype": "HD Article",
            "title": "Introduction",
            "content": "Content for your Article",
            "category": category,
            "published": False,
        }
    ).insert()


def add_default_sla():
    add_default_ticket_priorities()
    add_default_holiday_list()
    if frappe.db.exists("HD Service Level Agreement", DEFAULT_SLA):
        return
    sla_doc = frappe.new_doc("HD Service Level Agreement")

    sla_doc.service_level = DEFAULT_SLA
    sla_doc.document_type = "HD Ticket"
    sla_doc.default_sla = 1
    sla_doc.enabled = 1

    low_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Low",
            "response_time": 60 * 60 * 24,
            "resolution_time": 60 * 60 * 72,
        }
    )

    medium_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 1,
            "priority": "Medium",
            "response_time": 60 * 60 * 8,
            "resolution_time": 60 * 60 * 24,
        }
    )

    high_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "High",
            "response_time": 60 * 60 * 1,
            "resolution_time": 60 * 60 * 4,
        }
    )

    urgent_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Urgent",
            "response_time": 60 * 30,
            "resolution_time": 60 * 60 * 2,
        }
    )

    sla_doc.append("priorities", low_priority)
    sla_doc.append("priorities", medium_priority)
    sla_doc.append("priorities", high_priority)
    sla_doc.append("priorities", urgent_priority)

    days = [
        {"workday": day, "start_time": "10:00:00", "end_time": "18:00:00"}
        for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    ]
    sla_doc.append(
        "working_hours",
        {"working_hours": make_working_hours(DEFAULT_SLA, days, "Default")},
    )
    sla_doc.insert()


def add_default_holiday_list():
    if frappe.db.exists("HD Service Holiday List", "Default"):
        return
    frappe.get_doc(
        {
            "doctype": "HD Service Holiday List",
            "holiday_list_name": "Default",
            "from_date": datetime.strptime(f"Jan 1 {datetime.now().year}", "%b %d %Y"),
            "to_date": datetime.strptime(
                f"Jan 1 {datetime.now().year + 1}", "%b %d %Y"
            ),
        }
    ).insert()


def add_default_ticket_priorities():
    ticket_priorities = ["Urgent", "High", "Medium", "Low"]

    for priority in ticket_priorities:
        if frappe.db.exists("HD Ticket Priority", priority):
            continue

        doc = frappe.new_doc("HD Ticket Priority")
        doc.name = priority
        doc.level = priority
        doc.insert()


def add_default_agent_groups():
    agent_groups = ["Billing", "Product Experts"]

    for agent_group in agent_groups:
        if not frappe.db.exists("HD Team", agent_group):
            agent_group_doc = frappe.new_doc("HD Team")
            agent_group_doc.team_name = agent_group
            agent_group_doc.insert(ignore_mandatory=True)


def update_agent_role_permissions():
    if frappe.db.exists("Role", "Agent"):
        agent_role_doc = frappe.get_doc("Role", "Agent")
        agent_role_doc.search_bar = True
        agent_role_doc.notifications = True
        agent_role_doc.list_sidebar = True
        agent_role_doc.bulk_actions = True
        agent_role_doc.view_switcher = True
        agent_role_doc.form_sidebar = True
        agent_role_doc.form_sidebar = True
        agent_role_doc.timeline = True
        agent_role_doc.dashboard = True
        agent_role_doc.save()

        add_permission("File", "Agent", 0)
        add_permission("Contact", "Agent", 0)
        add_permission("Email Account", "Agent", 0)
        add_permission("Communication", "Agent", 0)


def add_agent_manager_permissions():
    if not frappe.db.exists("Role", "Agent Manager"):
        return
    doc_to_permissions = {
        "Email Account": ["create", "delete", "write"],
        "File": ["create", "delete", "write"],
        "Contact": ["create", "delete", "write", "select"],
        "Communication": ["create", "delete", "write"],
        "User Invitation": ["create", "write"],
        "Role": [],
        "Assignment Rule": ["create", "delete", "write"],
    }
    for dt in doc_to_permissions.keys():
        # this adds read permission to the role
        add_permission(dt, "Agent Manager")
        for p in doc_to_permissions[dt]:
            update_permission_property(dt, "Agent Manager", 0, p, 1)
    grant_email_domain_read()


def grant_email_domain_read():
    """The email account form looks up the account's Email Domain. Read only:
    domains are still created and edited by a System Manager."""
    add_permission("Email Domain", "Agent Manager")
    # a new permission row exports by default
    update_permission_property("Email Domain", "Agent Manager", 0, "export", 0)


def grant_own_telephony_agent_access():
    """Settings → Telephony loads and saves the user's own TP Telephony Agent, which
    only telephony's roles may open. Agents get the record they created (the page
    creates it for them) and no one else's."""
    doctype = "TP Telephony Agent"
    if not frappe.db.exists("DocType", doctype):
        return
    setup_custom_perms(doctype)
    for role in ("Agent", "Agent Manager"):
        if not frappe.db.exists("Role", role) or frappe.db.exists(
            "Custom DocPerm", {"parent": doctype, "role": role}
        ):
            continue
        frappe.get_doc(
            {
                "doctype": "Custom DocPerm",
                "parent": doctype,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": role,
                "permlevel": 0,
                "if_owner": 1,
                "read": 1,
                "write": 1,
                "export": 0,
            }
        ).insert(ignore_permissions=True)


def setup_customer_role(fresh_install=True):
    """The roles carry no home page: Frappe puts a role's home page above the
    Default App, and Administrator holds every role. `get_user_home_page` sends
    customers to the portal instead."""
    for role_name in CUSTOMER_ROLES:
        if frappe.db.exists("Role", role_name):
            role_doc = frappe.get_doc("Role", role_name)
        else:
            role_doc = frappe.new_doc("Role")
            role_doc.role_name = role_name
        role_doc.desk_access = 0
        role_doc.save()

    if fresh_install:
        set_portal_defaults(overwrite=True)
        # Single defaults aren't stored on install; the home pages assume it
        frappe.db.set_single_value("HD Settings", "prefer_knowledge_base", 1)


def set_portal_defaults(overwrite=False):
    """Writes the Single directly: a save fails on stale menu rows."""
    defaults = {
        "default_role": "HD Customer",
        # agents fall back to it; customers get theirs from their role
        "default_portal_home": "/helpdesk",
    }
    if overwrite:
        to_set = defaults
    else:
        current = frappe.db.get_singles_dict("Portal Settings")
        to_set = {
            field: value for field, value in defaults.items() if not current.get(field)
        }
    if to_set:
        frappe.db.set_single_value("Portal Settings", to_set)


def clear_customer_role_home_page():
    """Only where it is still the one Helpdesk used to set."""
    Role = frappe.qb.DocType("Role")
    (
        frappe.qb.update(Role)
        .set(Role.home_page, None)
        .where(Role.name.isin(CUSTOMER_ROLES))
        .where(Role.home_page.isin(["/helpdesk", "helpdesk"]))
    ).run()
    # home pages are cached per user
    frappe.clear_cache()


def add_website_settings_permission():
    doctype = "Website Settings"
    role = "System Manager"
    permissions = ["create", "write", "delete"]
    add_permission(doctype, role)
    for p in permissions:
        update_permission_property(doctype, role, 0, p, 1)


def add_default_assignment_rule():
    support_settings = frappe.get_doc("HD Settings")
    support_settings.create_base_support_rotation()


def add_property_setters():
    if not frappe.db.exists("Property Setter", {"name": "Contact-main-search_fields"}):
        doc = frappe.new_doc("Property Setter")
        doc.doctype_or_field = "DocType"
        doc.doc_type = "Contact"
        doc.property = "search_fields"
        doc.property_type = "Data"
        doc.value = "email_id"
        doc.insert()

    add_assignment_rule_property_setters()


def get_custom_fields():
    """Helpdesk specific custom fields added to framework DocTypes."""
    return {
        "Assignment Rule": [
            {
                "description": "Autogenerated field by Helpdesk App",
                "fieldname": "assign_condition_json",
                "fieldtype": "Code",
                "label": "Assign Condition JSON",
                "insert_after": "assign_condition",
                "depends_on": "eval: doc.assign_condition_json",
            },
            {
                "description": "Autogenerated field by Helpdesk App",
                "fieldname": "unassign_condition_json",
                "fieldtype": "Code",
                "label": "Unassign Condition JSON",
                "insert_after": "unassign_condition",
                "depends_on": "eval: doc.unassign_condition_json",
            },
        ],
        "User Invitation": [
            {
                "fieldname": "contact",
                "label": "Contact",
                "fieldtype": "Link",
                "options": "Contact",
                "insert_after": "roles",
                "set_only_once": 1,
            },
            {
                "fieldname": "customer",
                "label": "Customer",
                "fieldtype": "Link",
                "options": "HD Customer",
                "insert_after": "contact",
                "set_only_once": 1,
            },
        ],
    }


def add_assignment_rule_property_setters():
    """Add a property setter to the Assignment Rule DocType for assign_condition and unassign_condition."""

    default_fields = {
        "doctype": "Property Setter",
        "doctype_or_field": "DocField",
        "doc_type": "Assignment Rule",
        "property_type": "Data",
        "is_system_generated": 1,
    }

    if not frappe.db.exists(
        "Property Setter", {"name": "Assignment Rule-assign_condition-depends_on"}
    ):
        frappe.get_doc(
            {
                **default_fields,
                "name": "Assignment Rule-assign_condition-depends_on",
                "field_name": "assign_condition",
                "property": "depends_on",
                "value": "eval: !doc.assign_condition_json",
            }
        ).insert()
    else:
        frappe.db.set_value(
            "Property Setter",
            {"name": "Assignment Rule-assign_condition-depends_on"},
            "value",
            "eval: !doc.assign_condition_json",
        )
    if not frappe.db.exists(
        "Property Setter", {"name": "Assignment Rule-unassign_condition-depends_on"}
    ):
        frappe.get_doc(
            {
                **default_fields,
                "name": "Assignment Rule-unassign_condition-depends_on",
                "field_name": "unassign_condition",
                "property": "depends_on",
                "value": "eval: !doc.unassign_condition_json",
            }
        ).insert()
    else:
        frappe.db.set_value(
            "Property Setter",
            {"name": "Assignment Rule-unassign_condition-depends_on"},
            "value",
            "eval: !doc.unassign_condition_json",
        )


def add_default_status():
    statuses = [
        {
            "label_agent": "Open",
            "color": "Red",
            "enabled": 1,
            "category": "Open",
            "order": 1,
        },
        {
            "label_agent": "Replied",
            "color": "Blue",
            "enabled": 1,
            "category": "Paused",
            "different_view": 1,
            "label_customer": "Awaiting Response",
            "order": 2,
        },
        {
            "label_agent": "Resolved",
            "color": "Green",
            "enabled": 1,
            "category": "Resolved",
            "order": 3,
        },
        {
            "label_agent": "Closed",
            "color": "Gray",
            "enabled": 1,
            "category": "Resolved",
            "order": 4,
        },
    ]
    for status in statuses:
        if not frappe.db.exists("HD Ticket Status", status["label_agent"]):
            frappe.get_doc({"doctype": "HD Ticket Status", **status}).insert()

    frappe.db.set_single_value("HD Settings", "default_ticket_status", "Open")
    frappe.db.set_single_value("HD Settings", "ticket_reopen_status", "Open")


def add_default_agent_status():
    statuses = [
        {
            "agent_status": "Active",
            "category": "Active",
            "color": "Green",
            "status_order": 10,
        },
        {
            "agent_status": "Away",
            "category": "Away",
            "color": "Amber",
            "status_order": 20,
        },
        {
            "agent_status": "Unavailable",
            "category": "Unavailable",
            "color": "Red",
            "status_order": 30,
        },
    ]
    for status in statuses:
        if not frappe.db.exists("HD Agent Status", status["agent_status"]):
            frappe.get_doc(
                {"doctype": "HD Agent Status", "enabled": 1, **status}
            ).insert()

    frappe.db.set_single_value("HD Settings", "default_agent_status", "Active")


def add_fts_index():
    indexes = [
        {"table": "tabHD Ticket", "column": "subject", "index_name": "ft_subject"},
        {
            "table": "tabHD Ticket",
            "column": "description",
            "index_name": "ft_description",
        },
    ]

    for i in indexes:
        add_index_if_not_exists(i["table"], i["column"], i["index_name"])


def add_index_if_not_exists(table, column, index_name):
    statistics = frappe.qb.Schema("information_schema").statistics
    index_names = (
        frappe.qb.from_(statistics)
        .select(statistics.index_name)
        .where(statistics.table_schema == frappe.db.cur_db_name)
        .where(statistics.table_name == table)
        .where(statistics.column_name == column)
        .where(statistics.index_type == "FULLTEXT")
        .run(pluck=True)
    )
    if index_names:
        frappe.db.sql_ddl(
            "DROP INDEX `{index_name}` ON `{table}`".format(
                index_name=index_names[0], table=table
            )
        )

    frappe.db.sql_ddl(
        "ALTER TABLE `{table}` ADD FULLTEXT INDEX `{index_name}` (`{column}`)".format(
            table=table, index_name=index_name, column=column
        )
    )

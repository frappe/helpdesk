import frappe
from frappe import _
from frappe.desk.form.assign_to import set_status
from frappe.desk.link_title import get_link_title_field, get_link_titles
from frappe.model import no_value_fields, optional_fields
from frappe.model.document import get_controller
from frappe.query_builder.functions import Date

from helpdesk.api.dashboard import COUNT_NAME
from helpdesk.utils import (
    agent_only,
    call_log_default_columns,
    check_permissions,
    contact_default_columns,
    contact_default_rows,
    parse_call_logs,
)

SLA_ROW_FIELDS = ["sla", "status", "first_responded_on", "resolution_date"]


@frappe.whitelist()
def get_list_data(
    doctype: str,
    # flake8: noqa
    filters: dict | list = {},
    default_filters: dict = {},
    order_by: str = "modified desc",
    page_length: int = 20,
    columns: list = [],
    rows: list = [],
    show_customer_portal_fields: bool = False,
    view: dict | None = None,
    is_default: bool = False,
) -> dict:
    """One page of a list view of any doctype, with columns, rows and total count.
    Also filterable fields for HD Ticket. `is_default` uses the user's default HD View;
    `view` sets grouping. Filters accept "@me" and `__assigned_on`. Respects
    permissions."""
    is_custom = False

    rows = frappe.parse_json(rows or "[]")
    columns = frappe.parse_json(columns or "[]")
    filters = frappe.parse_json(filters or "[]")

    view_type = view.get("view_type") if view else None
    view_name = view.get("name") if view else None

    group_by_field = view.get("group_by_field") if view else None
    label_doc = view.get("label_doc") if view else None
    label_field = view.get("label_field") if view else None
    icon_field = view.get("icon_field") if view else None

    _list = get_controller(doctype)
    default_rows = []
    if hasattr(_list, "default_list_data"):
        default_rows = _list.default_list_data().get("rows")

    if columns or rows:
        is_default = False
        is_custom = True
        columns = frappe.parse_json(columns)
        rows = frappe.parse_json(rows)

    if not columns:
        columns = [
            {"label": "Name", "type": "Data", "key": "name", "width": "16rem"},
            {
                "label": "Last Modified",
                "type": "Datetime",
                "key": "modified",
                "width": "8rem",
            },
        ]

    if not rows:
        rows = ["name"]

    # flake8: noqa
    if is_default:
        default_view = default_view_exists(doctype)
        if not default_view:
            if doctype == "Contact":
                columns = contact_default_columns
                rows = contact_default_rows
            elif doctype == "TP Call Log":
                columns = call_log_default_columns
            elif hasattr(_list, "default_list_data"):
                columns = (
                    _list.default_list_data(show_customer_portal_fields).get("columns")
                    if doctype == "HD Ticket"
                    else _list.default_list_data().get("columns")
                )
                rows = default_rows
        else:
            [columns, rows] = handle_default_view(
                doctype, _list, show_customer_portal_fields
            )
            if default_filters and not filters:
                default_filters = frappe.parse_json(default_filters)
                for key, value in (default_filters or {}).items():
                    if isinstance(value, list):
                        filters.append([key, value[0], value[1]])
                    else:
                        filters.append([key, "=", value])

    handle_at_me_support(filters)
    handle_assigned_on_filter(filters, doctype)
    handle_category_filter(filters, doctype)
    order_by = drop_unknown_fields(doctype, filters, order_by) or "modified desc"

    if rows is None:
        rows = []

    # check if rows has all keys from columns if not add them
    for column in columns:
        if column.get("key") not in rows:
            rows.append(column.get("key"))

    if group_by_field and group_by_field not in rows:
        rows.append(group_by_field)

    rows.append("name") if "name" not in rows else rows
    if doctype == "HD Ticket":
        rows.append("_seen") if "_seen" not in rows else rows
        # the select banner disables bulk reply for WhatsApp tickets
        rows.append("source") if "source" not in rows else rows  # nosemgrep
        # the SLA columns can't tell fulfilled from due without these, and no saved view lists them
        for field in SLA_ROW_FIELDS:
            rows.append(field) if field not in rows else rows
    data = (
        frappe.get_list(
            doctype,
            fields=rows,
            filters=filters,
            order_by=order_by,
            page_length=page_length,
        )
        or []
    )

    if doctype == "TP Call Log":
        data = parse_call_logs(data)

    fields = frappe.get_meta(doctype).fields
    fields = [field for field in fields if field.fieldtype not in no_value_fields]
    fields = [
        {
            "label": field.label,
            "type": field.fieldtype,
            "value": field.fieldname,
            "options": field.options,
        }
        for field in fields
        if field.label and field.fieldname
    ]

    std_fields = [
        {"label": "Name", "type": "Data", "value": "name"},
        {"label": "Created On", "type": "Datetime", "value": "creation"},
        {"label": "Last Modified", "type": "Datetime", "value": "modified"},
        {
            "label": "Modified By",
            "type": "Link",
            "value": "modified_by",
            "options": "User",
        },
        {"label": "Assigned To", "type": "Text", "value": "_assign"},
        {"label": "Owner", "type": "Link", "value": "owner", "options": "User"},
    ]

    for field in std_fields:
        if field.get("value") not in rows:
            rows.append(field.get("value"))
        if field not in fields:
            fields.append(field)

    if show_customer_portal_fields:
        fields = get_customer_portal_fields(doctype, fields)

    if group_by_field and view_type == "group_by":

        def get_options(fieldtype, options):
            if fieldtype == "Select":
                return [option for option in options.split("\n")]
            else:
                has_empty_values = any([not d.get(group_by_field) for d in data])
                options = list(set([d.get(group_by_field) for d in data]))
                options = [u for u in options if u]
                options = [category_name for category_name in options if category_name]
                details = _get_group_by_option_details(
                    label_doc or doctype,
                    options,
                    label_field or group_by_field,
                    icon_field,
                )
                options = [
                    {
                        "label": details.get(option, {}).get("label"),
                        "value": option,
                        "icon": details.get(option, {}).get("icon"),
                    }
                    for option in options
                    if option
                ]
                if has_empty_values:
                    options.append({"label": "", "value": ""})

                if doctype == "HD Article" and group_by_field == "category":
                    # local import: circular via the article controller
                    from helpdesk.api.knowledge_base import get_category_group_options

                    return get_category_group_options(options)

                if order_by and group_by_field in order_by:
                    order_by_fields = order_by.split(",")
                    order_by_fields = [
                        (field.split(" ")[0], field.split(" ")[1])
                        for field in order_by_fields
                    ]
                    if (group_by_field, "asc") in order_by_fields:
                        options.sort(key=lambda x: x.get("label"))
                    elif (group_by_field, "desc") in order_by_fields:
                        options.sort(reverse=True, key=lambda x: x.get("label"))
                else:
                    options.sort(key=lambda x: x.get("label"))

                # general category at first position
                idx = [
                    idx for idx, o in enumerate(options) if o.get("label") == "General"
                ]
                if len(idx) == 0:
                    return options

                idx = idx[0]
                default_category = options[idx]
                options.pop(idx)
                options.insert(0, default_category)
                return options

        for field in fields:
            if field.get("value") == group_by_field:
                options = get_options(field.get("type"), field.get("options"))
                group_by_field = {
                    "label": field.get("label"),
                    "name": field.get("value"),
                    "type": field.get("type"),
                    "options": options,
                }

    return {
        "data": data,
        "columns": columns,
        "rows": rows,
        "fields": fields if doctype == "HD Ticket" else [],
        "total_count": frappe.get_list(doctype, fields=[COUNT_NAME], filters=filters)[
            0
        ].get("count", 0),
        "row_count": len(data),
        "group_by_field": group_by_field,
        "view_type": view_type,
        "link_titles": _get_link_titles(doctype, data),
    }


def _get_link_titles(doctype: str, data: list[dict]) -> dict[str, dict[str, str]]:
    """{linked doctype: {name: title}} for the Link values in `data` whose doctype
    shows its title in links. Only documents the user may read."""
    names_by_doctype = {}
    for field in frappe.get_meta(doctype).get_link_fields():
        names = {row.get(field.fieldname) for row in data} - {None, ""}
        if names:
            names_by_doctype.setdefault(field.options, set()).update(names)

    titles = {}
    for linked_doctype, names in names_by_doctype.items():
        if title_field := get_link_title_field(linked_doctype):
            titles[linked_doctype] = get_link_titles(linked_doctype, title_field, names)
    return titles


def _get_group_by_option_details(
    doctype: str, options: list[str], label_field: str, icon_field: str | None
) -> dict[str, dict]:
    # Fields come from the client: must exist; get_list enforces perms.
    meta = frappe.get_meta(doctype)
    fields = ["name"]
    if _is_plain_field(meta, label_field):
        fields.append(f"{label_field} as label")
    if icon_field and _is_plain_field(meta, icon_field):
        fields.append(f"{icon_field} as icon")
    if not options or len(fields) == 1:
        return {}
    rows = frappe.get_list(doctype, filters={"name": ["in", options]}, fields=fields)
    return {row.name: row for row in rows}


def _is_plain_field(meta, fieldname: str) -> bool:
    if fieldname == "name":
        return True
    field = meta.get_field(fieldname)
    return bool(field) and field.fieldtype not in frappe.model.table_fields


@frappe.whitelist(allow_website_user=True)
def get_filterable_fields(
    doctype: str,
    show_customer_portal_fields: bool = False,
    ignore_team_restrictions: bool = False,
):
    """Fields a list of `doctype` can be filtered on, with type, label and options.
    Visible fields, custom fields and standard ones. Portal mode keeps only
    customer-visible ones; agent_group drops out under team restrictions. Needs read."""
    check_permissions(doctype, None)
    allowed_fieldtypes = [
        "Check",
        "Data",
        "Float",
        "Int",
        "Link",
        "Long Text",
        "Select",
        "Small Text",
        "Text Editor",
        "Text",
        "Rating",
        "Duration",
        "Date",
        "Datetime",
    ]

    visible_custom_fields = get_visible_custom_fields()
    customer_portal_fields = [
        "name",
        "subject",
        "status",
        "priority",
        "response_by",
        "resolution_by",
        "creation",
        "customer",
    ]

    # meta, not the DocField table, so options and labels from Property Setters show up
    fields = [
        field
        for field in frappe.get_meta(doctype).fields
        if not field.hidden and field.fieldtype in allowed_fieldtypes
    ]
    if show_customer_portal_fields:
        fields = [
            field
            for field in fields
            if field.fieldname
            in (
                visible_custom_fields
                if field.get("is_custom_field")
                else customer_portal_fields
            )
        ]

    res = [
        {
            "fieldname": field.fieldname,
            "fieldtype": field.fieldtype,
            "label": _(field.label) if field.label else field.label,
            "options": field.options,
        }
        for field in fields
    ]
    if not show_customer_portal_fields and doctype == "HD Ticket":
        res.append(
            {
                "fieldname": "_assign",
                "fieldtype": "Link",
                "label": _("Assigned to"),
                "options": "HD Agent",
            }
        )
        res.append(
            {
                "fieldname": "_user_tags",
                "fieldtype": "Link",
                "label": _("Tags"),
                "options": "Tag",
            }
        )

    if not ignore_team_restrictions:
        enable_restrictions = frappe.db.get_single_value(
            "HD Settings", "restrict_tickets_by_agent_group"
        )
        if enable_restrictions and doctype == "HD Ticket":
            res = [r for r in res if r.get("fieldname") != "agent_group"]

    standard_fields = [
        {
            "fieldname": "name",
            "fieldtype": "Link",
            "label": _("ID"),
            "options": doctype,
        },
        {
            "fieldname": "owner",
            "fieldtype": "Link",
            "label": _("Created By"),
            "options": "User",
        },
        {
            "fieldname": "modified_by",
            "fieldtype": "Link",
            "label": _("Last Updated By"),
            "options": "User",
        },
        {"fieldname": "creation", "fieldtype": "Datetime", "label": _("Created On")},
        {
            "fieldname": "modified",
            "fieldtype": "Datetime",
            "label": _("Last Updated On"),
        },
        {
            "fieldname": "__assigned_on",
            "fieldtype": "Date",
            "label": _("Assigned on"),
        },
    ]
    for field in standard_fields:
        if field.get("fieldname") not in [r.get("fieldname") for r in res]:
            res.append(field)
    return res


@frappe.whitelist()
def sort_options(doctype: str, show_customer_portal_fields: bool = False):
    """Fields a list of `doctype` can be sorted by, as {label, value}.
    Includes standard fields; only customer-visible ones with
    `show_customer_portal_fields`."""
    fields = frappe.get_meta(doctype).fields
    fields = [field for field in fields if field.fieldtype not in no_value_fields]
    fields = [
        {
            "label": _(field.label) if field.label else field.label,
            "value": field.fieldname,
        }
        for field in fields
        if field.label and field.fieldname
    ]

    if show_customer_portal_fields:
        fields = get_customer_portal_fields(doctype, fields)

    standard_fields = [
        {"label": _("Name"), "value": "name"},
        {"label": _("Created On"), "value": "creation"},
        {"label": _("Last Modified"), "value": "modified"},
        {"label": _("Modified By"), "value": "modified_by"},
        {"label": _("Owner"), "value": "owner"},
    ]

    fields.extend(standard_fields)

    return fields


@frappe.whitelist()
def get_quick_filters(doctype: str, show_customer_portal_fields: bool = False):
    """The quick filters above a list of `doctype`, as {label, name, type, options}.
    ID and fields marked as standard filters; options are Select choices or a Link's
    doctype. Contact and TP Call Log get ID only."""
    meta = frappe.get_meta(doctype)
    fields = [field for field in meta.fields if field.in_standard_filter]
    quick_filters = []
    name_filter = {"label": _("ID"), "name": "name", "type": "Data"}
    if doctype == "Contact":
        quick_filters.append(name_filter)
        return quick_filters
    elif doctype == "TP Call Log":
        quick_filters.append(name_filter)
        return quick_filters
    name_filter_doctypes = ["HD Agent", "HD Customer", "HD Ticket"]
    if doctype in name_filter_doctypes:
        quick_filters.append(name_filter)

    for field in fields:
        options = []
        if field.fieldtype == "Select":
            options = field.options.split("\n")
            options = [{"label": option, "value": option} for option in options]
            options.insert(0, {"label": "", "value": ""})

        if field.fieldtype == "Link":
            options = field.options

        quick_filters.append(
            {
                "label": _(field.label),
                "name": field.fieldname,
                "type": field.fieldtype,
                "options": options,
            }
        )

    if doctype != "HD Ticket":
        return quick_filters

    _list = get_controller(doctype)
    if hasattr(_list, "filter_standard_fields") and show_customer_portal_fields:
        # to filter out more fields from customer remember to update customer_not_allowed_fields in hd_ticket.py
        quick_filters = _list.filter_standard_fields(quick_filters)

    return quick_filters


def get_customer_portal_fields(doctype, fields):
    visible_custom_fields = get_visible_custom_fields()
    customer_portal_fields = [
        "name",
        "subject",
        "status",
        "priority",
        "response_by",
        "resolution_by",
        "creation",
        *visible_custom_fields,
    ]
    fields = [field for field in fields if field.get("value") in customer_portal_fields]
    return fields


def get_visible_custom_fields() -> list[str]:
    return frappe.db.get_all(
        "HD Ticket Template Field",
        {"parent": "Default", "visible_to": "Everyone"},
        pluck="fieldname",
    )


def default_view_exists(doctype):
    return frappe.db.exists(
        "HD View",
        {
            "is_default": 1,
            "user": frappe.session.user,
            "dt": doctype,
        },
    )


def handle_default_view(doctype, _list, show_customer_portal_fields):
    [columns, rows] = frappe.get_value(
        "HD View",
        {
            "is_default": 1,
            "user": frappe.session.user,
            "dt": doctype,
        },
        ["columns", "rows"],
    )
    columns = frappe.parse_json(columns)
    rows = frappe.parse_json(rows)

    if not columns:
        if doctype == "Contact":
            columns = contact_default_columns
            rows = ["name", "email_id", "mobile_no", "image", "creation"]
        elif doctype == "TP Call Log":
            columns = call_log_default_columns
            rows = ["name", "caller", "receiver", "creation"]
        else:
            columns = (
                _list.default_list_data(show_customer_portal_fields).get("columns")
                if doctype == "HD Ticket"
                else _list.default_list_data().get("columns")
            )
    if not rows:
        rows = _list.default_list_data().get("rows")

    return [columns, rows]


@frappe.whitelist()
def get_grouped_list(
    doctype: str,
    fields: str | list,
    filters: str | list | dict | None = None,
    group_by: str | None = None,
    order_by: str | None = None,
    limit_start: int = 0,
    limit_page_length: int = 20,
):
    """`get_list` for Group By, with `@me` and assigned-on filters handled like `get_list_data`."""
    filters = frappe.parse_json(filters) or []
    handle_at_me_support(filters)
    handle_assigned_on_filter(filters, doctype)
    handle_category_filter(filters, doctype)
    fields = frappe.parse_json(fields)
    order_by = drop_unknown_fields(doctype, filters, order_by, fields)
    return frappe.get_list(
        doctype,
        fields=fields,
        filters=filters,
        group_by=group_by,
        order_by=order_by,
        limit_start=limit_start,
        limit_page_length=limit_page_length,
    )


@frappe.whitelist()
@frappe.read_only()
def export_grouped_list(doctype: str, filters: str | list | dict | None = None):
    """`export_query` for the Group By summary, with the filters resolved as in `get_grouped_list`."""
    from frappe.desk.reportview import export_query

    filters = frappe.parse_json(filters) or []
    handle_at_me_support(filters)
    handle_assigned_on_filter(filters, doctype)
    handle_category_filter(filters, doctype)
    order_by = drop_unknown_fields(
        doctype,
        filters,
        frappe.form_dict.get("order_by"),
        frappe.parse_json(frappe.form_dict.get("fields")),
    )
    frappe.form_dict.update(doctype=doctype, filters=filters, order_by=order_by)
    return export_query()


def drop_unknown_fields(
    doctype: str, filters: dict | list, order_by: str | None = None, fields=None
) -> str | None:
    """A saved view can name a field that was deleted since. Drops, in place, the
    filter conditions on fields `doctype` no longer has, and returns `order_by`
    without the terms that sort by one. Anything that is not a plain field name
    (child table, link path, function) is left for the framework to check."""
    columns = {*frappe.get_meta(doctype).get_valid_columns(), *optional_fields}
    # an aggregate of a Group By is sorted by its alias
    columns.update(f["as"] for f in fields or [] if isinstance(f, dict) and f.get("as"))

    def is_unknown(fieldname) -> bool:
        return (
            isinstance(fieldname, str)
            and fieldname.isidentifier()
            and fieldname not in columns
        )

    def condition_field(condition):
        if not isinstance(condition, (list, tuple)) or len(condition) < 2:
            return None
        if len(condition) <= 3:
            return condition[0]
        # [doctype, fieldname, operator, value]: other doctypes are child tables
        return condition[1] if condition[0] == doctype else None

    if isinstance(filters, dict):
        for fieldname in [key for key in filters if is_unknown(key)]:
            del filters[fieldname]
    elif isinstance(filters, list):
        filters[:] = [c for c in filters if not is_unknown(condition_field(c))]

    if not order_by:
        return order_by
    terms = [
        term
        for term in order_by.split(",")
        if not (term.split() and is_unknown(term.split()[0]))
    ]
    return ",".join(terms).strip()


def handle_at_me_support(filters):
    # Converts @me in filters to current user
    if isinstance(filters, dict):
        for key in filters:
            _replace_at_me(filters, key)
        return filters
    for condition in filters:
        if isinstance(condition, list) and condition:
            _replace_at_me(condition, len(condition) - 1)
    return filters


def _replace_at_me(container, key):
    value = container[key]
    if isinstance(value, list):
        for index in range(len(value)):
            _replace_at_me(value, index)
    elif value == "@me":
        container[key] = frappe.session.user
    elif value == "%@me%":
        container[key] = "%" + frappe.session.user + "%"


def handle_category_filter(filters, doctype):
    """An article category filter also matches its Subcategories: "=" and "in" widen
    to them, "!=" and "not in" leave them out too."""
    if doctype != "HD Article":
        return
    if isinstance(filters, dict):
        value = filters.get("category")
        if isinstance(value, str) and value:
            filters["category"] = _category_branch_condition("=", value)
        elif isinstance(value, list) and len(value) == 2:
            filters["category"] = _category_branch_condition(*value)
        return
    for condition in filters:
        if (
            isinstance(condition, list)
            and len(condition) >= 3
            and condition[-3] == "category"
        ):
            condition[-2:] = _category_branch_condition(*condition[-2:])


def _category_branch_condition(operator, value) -> list:
    # local import: circular via the article controller
    from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
        get_branch,
    )

    operator = str(operator).lower()
    if operator in ("=", "!=") and value:
        names = [value]
    elif operator in ("in", "not in") and value:
        names = value.split(",") if isinstance(value, str) else value
    else:
        return [operator, value]
    branch = [name for category in names for name in get_branch(category.strip())]
    return ["not in" if operator in ("!=", "not in") else "in", branch]


def handle_assigned_on_filter(filters, doctype):
    """
    Handle the custom __assigned_on filter by querying ToDo table
    and merging the matching ticket names into the filters in place.
    """
    assigned_on_filter = _pop_assigned_on_filter(filters)
    if assigned_on_filter is None:
        return

    # Build ToDo query based on the operator and value
    ToDo = frappe.qb.DocType("ToDo")
    query = (
        frappe.qb.from_(ToDo)
        .select(ToDo.reference_name)
        .distinct()
        .where(ToDo.reference_type == doctype)
        .where(ToDo.allocated_to == frappe.session.user)
        .where(ToDo.status == "Open")
    )

    # "Assigned on" is a Date filter, so compare whole days
    query = apply_datetime_filter(query, Date(ToDo.creation), assigned_on_filter)

    ticket_names = [row[0] for row in query.run()]
    # No matching tickets results in an impossible filter
    _merge_name_filter(filters, ticket_names)


def _pop_assigned_on_filter(filters):
    if isinstance(filters, dict):
        if "__assigned_on" not in filters:
            return None
        return filters.pop("__assigned_on")
    condition = next(
        (
            condition
            for condition in filters
            if isinstance(condition, list)
            and condition
            and condition[0] == "__assigned_on"
        ),
        None,
    )
    if condition is None:
        return None
    filters.remove(condition)
    return [condition[1], condition[2]] if len(condition) >= 3 else None


def _merge_name_filter(filters, ticket_names):
    if isinstance(filters, dict):
        if ticket_names and "name" in filters:
            existing_filter = filters["name"]
            if isinstance(existing_filter, list) and existing_filter[0] == "in":
                # Intersection of both filters
                ticket_names = list(set(ticket_names) & set(existing_filter[1]))
        filters["name"] = ["in", ticket_names]
        return
    existing = next(
        (
            condition
            for condition in filters
            if isinstance(condition, list)
            and len(condition) >= 3
            and condition[0] == "name"
            and str(condition[1]).lower() == "in"
        ),
        None,
    )
    if existing:
        existing[2] = list(set(ticket_names) & set(existing[2]))
    else:
        filters.append(["name", "in", ticket_names])


def apply_datetime_filter(query, field, filter_value):
    """Apply datetime filter to query based on operator."""
    if isinstance(filter_value, list):
        operator, value = filter_value[0], filter_value[1]
    else:
        operator, value = "=", filter_value

    if operator == "=":
        query = query.where(field == value)
    elif operator == "!=":
        query = query.where(field != value)
    elif operator == ">":
        query = query.where(field > value)
    elif operator == "<":
        query = query.where(field < value)
    elif operator == ">=":
        query = query.where(field >= value)
    elif operator == "<=":
        query = query.where(field <= value)
    elif operator == "between":
        if isinstance(value, list) and len(value) == 2:
            query = query.where(field >= value[0]).where(field <= value[1])
    elif operator == "timespan":
        from frappe.utils import get_datetime, get_timespan_date_range

        start, end = get_timespan_date_range(value)
        # convert to datetime to include full start and end day
        start_dt = get_datetime(str(start)).replace(hour=0, minute=0, second=0)
        end_dt = get_datetime(str(end)).replace(hour=23, minute=59, second=59)
        query = query.where(field >= start_dt).where(field <= end_dt)
    elif operator == "is":
        if value == "set":
            query = query.where(field.isnotnull())
        else:
            query = query.where(field.isnull())

    return query


@frappe.whitelist()
@agent_only
def remove_assignments(doctype: str, name: str, assignees: list[str]):
    """Unassign `assignees` (user ids) from a document by cancelling their ToDos.
    Agents only."""
    assignees = frappe.parse_json(assignees)

    if not assignees:
        return

    for assign_to in assignees:
        set_status(
            doctype,
            name,
            todo=None,
            assign_to=assign_to,
            status="Cancelled",
        )

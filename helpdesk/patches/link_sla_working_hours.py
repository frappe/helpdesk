import frappe

from helpdesk.helpdesk.doctype.hd_service_level_agreement.hd_service_level_agreement import (
    DAY_FIELDS,
    DOCTYPE,
    get_day_rows,
)


def execute():
    """
    Link each SLA to an HD Working Hours copied from its day table; SLAs with the
    same rows share one. SLAs that already have a link are left as they are.
    """
    groups = {}
    for name in frappe.get_all(DOCTYPE, order_by="name asc", pluck="name"):
        sla = frappe.get_doc(DOCTYPE, name)
        if sla.working_hours or not sla.support_and_resolution:
            continue
        groups.setdefault(get_day_rows(sla.support_and_resolution), []).append(sla)

    for slas in groups.values():
        record = make_working_hours(slas[0])
        for sla in slas:
            # insert the row only: a full save would re-validate old SLAs
            sla.append("working_hours", {"working_hours": record}).db_insert()


def make_working_hours(sla) -> str:
    # the name field holds 140 characters, and an SLA name can be that long too
    base = sla.name[: 140 - len(" hours 999")]
    name, number = f"{base} hours", 2
    while frappe.db.exists("HD Working Hours", name):
        name, number = f"{base} hours {number}", number + 1
    record = frappe.get_doc(
        {
            "doctype": "HD Working Hours",
            "working_hours_name": name,
            "color": "Gray",
            "hours": [
                {fieldname: row.get(fieldname) for fieldname in DAY_FIELDS}
                for row in sla.support_and_resolution
            ],
        }
    )
    return record.insert(ignore_permissions=True).name

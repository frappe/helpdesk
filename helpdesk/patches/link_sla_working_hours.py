import frappe
from frappe.utils import to_timedelta

DOCTYPE = "HD Service Level Agreement"
DAY_FIELDS = ("workday", "start_time", "end_time", "break_start", "break_end")
# the old day table: model sync removed the field, but its rows stay in the table
OLD_ROWS = {"parenttype": DOCTYPE, "parentfield": "support_and_resolution"}


def execute():
    """
    Link each SLA to an HD Working Hours copied from its old day table, then delete
    the day rows. SLAs with the same rows share one; SLAs with a link keep it.
    When it links any, managers get a one-time sidebar notice about the move.
    """
    linked = set(
        frappe.get_all(
            "HD SLA Working Hours", filters={"parenttype": DOCTYPE}, pluck="parent"
        )
    )
    # rows whose policy was deleted by raw SQL have no SLA to link; the delete below drops them
    slas = set(frappe.get_all(DOCTYPE, pluck="name"))
    days = {}
    for row in frappe.get_all(
        "HD Service Day", filters=OLD_ROWS, fields=["parent", *DAY_FIELDS]
    ):
        if row.parent in slas and row.parent not in linked:
            days.setdefault(row.parent, []).append(row)

    groups = {}
    for name in sorted(days):
        groups.setdefault(get_day_rows(days[name]), []).append(name)

    for names in groups.values():
        record = make_working_hours(names[0], days[names[0]])
        for name in names:
            # insert the row only: a full save would re-validate old SLAs
            sla = frappe.get_doc(DOCTYPE, name)
            sla.append("working_hours", {"working_hours": record}).db_insert()

    frappe.db.delete("HD Service Day", OLD_ROWS)
    if groups:
        frappe.db.set_single_value("HD Settings", "show_sla_working_hours_notice", 1)


def get_day_rows(rows: list[dict]) -> tuple:
    """Day rows as comparable values; times arrive as strings or timedeltas."""
    days = [
        (
            row["workday"],
            *(
                # 00:00 loads as a falsy timedelta(0), so test for empty explicitly
                None if row.get(field) in (None, "") else to_timedelta(row.get(field))
                for field in DAY_FIELDS[1:]
            ),
        )
        for row in rows
    ]
    return tuple(sorted(days, key=lambda day: day[0]))


def make_working_hours(sla_name: str, rows: list[dict]) -> str:
    # the name field holds 140 characters, and an SLA name can be that long too
    base = sla_name[: 140 - len(" hours 999")]
    name, number = f"{base} hours", 2
    while frappe.db.exists("HD Working Hours", name):
        name, number = f"{base} hours {number}", number + 1
    record = frappe.get_doc(
        {
            "doctype": "HD Working Hours",
            "working_hours_name": name,
            "color": "Gray",
            "hours": [{field: row.get(field) for field in DAY_FIELDS} for row in rows],
        }
    )
    return record.insert(ignore_permissions=True).name

import frappe


def execute():
    """
    Name each agent after its user, as new agents are. Saving an agent named otherwise
    stored its working hours under the user's name, so those rows attach again here.
    """
    agent = frappe.qb.DocType("HD Agent")
    mismatched = (
        frappe.qb.from_(agent)
        .select(agent.name, agent.user)
        .where(agent.name != agent.user)
        .run()
    )
    for name, user in mismatched:
        if frappe.db.exists("HD Agent", user):
            continue
        frappe.rename_doc("HD Agent", name, user, force=True, show_alert=False)
        remove_duplicate_hours(user)


def remove_duplicate_hours(agent: str) -> None:
    seen = set()
    for row in frappe.get_all(
        "HD Agent Working Hours",
        filters={"parenttype": "HD Agent", "parent": agent},
        fields=["name", "working_hours"],
        order_by="creation",
    ):
        if row.working_hours in seen:
            frappe.db.delete("HD Agent Working Hours", row.name)
        seen.add(row.working_hours)

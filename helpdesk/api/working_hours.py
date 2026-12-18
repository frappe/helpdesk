import frappe
from frappe.query_builder.functions import Count


@frappe.whitelist()
def agent_counts() -> dict[str, int]:
    """Active agents linked to each record, by record name; records with none are left out."""
    frappe.has_permission("HD Agent", "read", throw=True)
    link = frappe.qb.DocType("HD Agent Working Hours")
    agent = frappe.qb.DocType("HD Agent")
    rows = (
        frappe.qb.from_(link)
        .join(agent)
        .on(link.parent == agent.name)
        .where((link.parenttype == "HD Agent") & (agent.is_active == 1))
        .groupby(link.working_hours)
        .select(link.working_hours, Count(link.parent))
        .run()
    )
    return dict(rows)


@frappe.whitelist(methods=["POST"])
def update_agents(
    working_hours: str, add: list[str] | None = None, remove: list[str] | None = None
) -> None:
    """Link or unlink agents; each agent keeps their other working hours."""
    frappe.get_doc("HD Working Hours", working_hours).check_permission("write")
    for agent in add or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        if working_hours not in {row.working_hours for row in doc.working_hours}:
            doc.append("working_hours", {"working_hours": working_hours})
            doc.save()
    for agent in remove or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        doc.working_hours = [
            row for row in doc.working_hours if row.working_hours != working_hours
        ]
        doc.save()

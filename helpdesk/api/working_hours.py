import frappe
from frappe.query_builder.functions import Count


@frappe.whitelist()
def agent_counts() -> dict[str, int]:
    """
    Agents who are not deactivated, counted per HD Working Hours name, e.g. {"Day shift": 4};
    a name with no agent is missing.
    """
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


@frappe.whitelist()
def get_agents(
    working_hours: str, on_hours: bool = True, search: str = "", limit: int = 10
) -> list[dict]:
    """
    The first `limit` active agents by name who work these hours, or with
    `on_hours` off, who do not. `search` matches the name or email.
    Each agent comes with all their working hours, for the tags.
    """
    frappe.has_permission("HD Agent", "read", throw=True)
    agent = frappe.qb.DocType("HD Agent")
    # users are named by hash, so the email is on the User
    user = frappe.qb.DocType("User")
    linked = get_linked_agents(working_hours)
    query = (
        frappe.qb.from_(agent)
        .join(user)
        .on(user.name == agent.user)
        .select(agent.name, agent.agent_name, agent.user_image, user.email)
        .where(agent.is_active == 1)
        .where(agent.name.isin(linked) if on_hours else agent.name.notin(linked))
        .orderby(agent.agent_name)
        .limit(limit)
    )
    if search:
        pattern = f"%{search}%"
        query = query.where(agent.agent_name.like(pattern) | user.email.like(pattern))
    agents = query.run(as_dict=True)
    add_working_hours(agents)
    return agents


def get_linked_agents(working_hours: str):
    """A subquery: the agents linked to these hours."""
    link = frappe.qb.DocType("HD Agent Working Hours")
    return (
        frappe.qb.from_(link)
        .select(link.parent)
        .where((link.parenttype == "HD Agent") & (link.working_hours == working_hours))
    )


def add_working_hours(agents: list[dict]) -> None:
    if not agents:
        return
    rows = frappe.get_all(
        "HD Agent Working Hours",
        filters={"parenttype": "HD Agent", "parent": ["in", [a.name for a in agents]]},
        fields=["parent", "working_hours"],
        order_by="idx",
    )
    for agent in agents:
        agent.working_hours = [
            {"working_hours": row.working_hours}
            for row in rows
            if row.parent == agent.name
        ]


@frappe.whitelist(methods=["POST"])
def update_agents(
    working_hours: str, add: list[str] | None = None, remove: list[str] | None = None
) -> None:
    """
    Link or unlink agents; each agent keeps their other working hours.
    Write access to the working hours is the check: a site whose custom
    HD Agent permissions leave out permlevel 1 would drop the rows silently.
    """
    frappe.get_doc("HD Working Hours", working_hours).check_permission("write")
    for agent in add or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        if working_hours not in {row.working_hours for row in doc.working_hours}:
            doc.append("working_hours", {"working_hours": working_hours})
            doc.save(ignore_permissions=True)
    for agent in remove or []:
        doc = frappe.get_doc("HD Agent", agent, for_update=True)
        doc.working_hours = [
            row for row in doc.working_hours if row.working_hours != working_hours
        ]
        doc.save(ignore_permissions=True)

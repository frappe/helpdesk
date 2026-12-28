import frappe
from frappe.flow.lib.agent import Agent

from helpdesk.ai.summary.prompt import (
    RETENTION_DAYS,
    SUMMARIZER,
    SUMMARIZER_PROMPT,
    SUMMARIZER_ROLES,
)


def get_agents() -> list[Agent]:
    return [
        Agent(
            name="Summarizer",
            description="Writes the ticket summary at the end of a ticket's timeline.",
            instructions=SUMMARIZER_PROMPT,
            session_retention_days=RETENTION_DAYS,
        )
    ]


def set_summarizer_roles(_app: str | None = None) -> None:
    """Open the Summarizer to agents once; roles the site set later stay."""
    if not frappe.db.exists("Flow Agent", SUMMARIZER) or frappe.db.exists(
        "Has Role", {"parenttype": "Flow Agent", "parent": SUMMARIZER}
    ):
        return
    agent = frappe.get_doc("Flow Agent", SUMMARIZER)
    for role in SUMMARIZER_ROLES:
        agent.append("roles", {"role": role})
    agent.save(ignore_permissions=True)

import frappe

from helpdesk.setup.install import (
    grant_email_domain_read,
    grant_own_telephony_agent_access,
)


def execute():
    """Settings showed permission errors: Agent Manager could not read the Email
    Domain of an email account, and agents could not open their own telephony record."""
    if frappe.db.exists("Role", "Agent Manager"):
        grant_email_domain_read()
    grant_own_telephony_agent_access()

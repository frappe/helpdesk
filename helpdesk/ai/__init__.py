import frappe
from frappe.utils import get_user_by_email

# User IDs are hashes, so code finds this user by email.
AI_USER_EMAIL = "helpdesk-ai@helpdesk.local"


def ai_user() -> str | None:
    """ID of the Helpdesk AI user that owns every AI run."""
    return get_user_by_email(AI_USER_EMAIL)


def create_ai_user() -> None:
    if ai_user():
        return
    user = frappe.get_doc(
        {
            "doctype": "User",
            "email": AI_USER_EMAIL,
            "first_name": "Helpdesk AI",
            "user_type": "System User",
            "send_welcome_email": 0,
        }
    )
    # no password: nobody can log in as this user
    user.append("roles", {"role": "System Manager"})
    user.insert(ignore_permissions=True)

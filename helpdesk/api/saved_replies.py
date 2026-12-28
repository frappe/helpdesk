import frappe
from frappe import _
from frappe.utils import strip_html
from jinja2 import ChainableUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

from helpdesk.api.tags import update_tags
from helpdesk.helpdesk.doctype.hd_saved_reply.hd_saved_reply import (
    ACTIONS,
    action_key,
    is_action_valid,
    parse_actions,
)
from helpdesk.utils import agent_only


@frappe.whitelist()
@frappe.read_only()
@agent_only
def get_rendered_saved_reply(ticket_id: str, saved_reply_id: str | None = None):
    """Render a saved reply for a ticket; returns its title, message and valid actions.
    The message is Jinja rendered with the ticket's and the current user's fields.
    Each action is {action_type, value, label}. For agents who can read both."""
    if not saved_reply_id:
        frappe.throw(_("Please provide saved_reply_id"))
    saved_reply = frappe.get_doc("HD Saved Reply", saved_reply_id)
    saved_reply.check_permission("read")
    ticket = frappe.get_doc("HD Ticket", ticket_id)
    ticket.check_permission("read")
    user = frappe.get_doc("User", frappe.session.user).as_dict()
    return {
        "title": saved_reply.title,
        "message": render_message(saved_reply.message, {**ticket.as_dict(), **user}),
        # Stale actions are dropped here so agents never stage one that
        # would fail after the email is already sent
        "actions": [
            serialize_action(action)
            for action in parse_actions(saved_reply.actions)
            if is_action_valid(action.get("action_type"), action.get("value"))
        ],
    }


def render_message(message: str | None, context: dict) -> str:
    """Render a saved reply with the given fields and nothing else."""
    # Any agent can write a saved reply, and frappe.render_template would also
    # give it frappe.db and frappe.get_all, which read without permission checks.
    env = ImmutableSandboxedEnvironment(undefined=ChainableUndefined)
    return env.from_string(message or "").render(context)


def serialize_action(action: dict) -> dict:
    action_type, value = action.get("action_type"), action.get("value") or ""
    label = value
    if action_type == "Assign Agent":
        label = frappe.db.get_value("HD Agent", value, "agent_name") or value
    elif action_type == "Add Comment":
        # Full plain text; the chip truncates visually and shows it in a tooltip
        label = strip_html(value)
    return {"action_type": action_type, "value": value, "label": label}


@frappe.whitelist(methods=["POST"])
@agent_only
def apply_saved_reply_actions(ticket_id: str, actions: list[dict] | str) -> dict:
    """Apply saved reply actions to a ticket, after its reply email is sent.

    Actions that are no longer valid are skipped and reported instead of
    raised — the email is already out by the time this runs.
    """
    parsed_actions = parse_actions(actions)
    ticket = frappe.get_doc("HD Ticket", ticket_id)
    ticket.check_permission("write")

    applied: list[dict] = []
    skipped: list[dict] = []
    assign_to = None
    comment = None
    added_tags: list[str] = []
    removed_tags: list[str] = []
    seen: set = set()
    for action in parsed_actions:
        action_type, value = action.get("action_type"), action.get("value")
        if not is_action_valid(action_type, value):
            skipped.append({"action_type": action_type, "value": value})
            continue
        # A repeat is shadowed by the last one, so it never applies
        key = action_key(action_type, value)
        if key in seen:
            skipped.append({"action_type": action_type, "value": value})
            continue
        seen.add(key)
        if action_type == "Assign Agent":
            assign_to = value
        elif action_type == "Assign to Me":
            if not frappe.db.exists(
                "HD Agent", {"name": frappe.session.user, "is_active": 1}
            ):
                skipped.append({"action_type": action_type, "value": value})
                continue
            assign_to = frappe.session.user
        elif action_type == "Add Tag":
            added_tags.append(value.strip())
        elif action_type == "Remove Tag":
            removed_tags.append(value.strip())
        elif action_type == "Add Comment":
            comment = value
        else:
            ticket.set(ACTIONS[action_type]["ticket_field"], value)
        applied.append({"action_type": action_type, "value": value})

    if any(ACTIONS[action["action_type"]]["kind"] == "field" for action in applied):
        ticket.save()
    # Assignment after save: an explicit assignment action wins over the
    # team-membership cleanup HD Ticket.on_update runs when the team changes
    if assign_to:
        ticket.assign_agent(assign_to)
    if added_tags or removed_tags:
        update_tags(
            ticket.doctype,
            ticket.name,
            added=[{"name": tag} for tag in added_tags],
            removed=removed_tags,
        )
    if comment:
        ticket.new_comment(comment)
    return {"applied": applied, "skipped": skipped}

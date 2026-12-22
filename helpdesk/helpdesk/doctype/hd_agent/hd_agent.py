# Copyright (c) 2022, Frappe Technologies and contributors
# For license information, please see license.txt

from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, get_system_timezone, now_datetime

from helpdesk.helpdesk.doctype.hd_agent_status.hd_agent_status import (
    get_default_agent_status,
)
from helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours import (
    is_working,
    without_breaks,
)
from helpdesk.utils import capture_event, is_agent_manager, publish_event


class HDAgent(Document):
    def before_insert(self):
        if not self.availability:
            self.availability = get_default_agent_status()

    def validate(self):
        self.validate_availability()
        self.validate_availability_expiry()

    def before_save(self):
        old_doc = self.get_doc_before_save()
        if self.has_value_changed("availability"):
            self.availability_changed_on = frappe.utils.now()
            self.availability_changed_by = self.get_availability_changed_by()
        if old_doc and old_doc.agent_name != self.agent_name:
            if self.agent_name:
                agent_name = self.agent_name.split()
                frappe.set_value(
                    "User",
                    self.user,
                    {
                        "first_name": agent_name[0],
                        "last_name": " ".join(agent_name[1:]),
                    },
                )
            else:
                self.agent_name = frappe.get_value("User", self.user, "full_name")

        if old_doc and old_doc.user_image != self.user_image:
            frappe.set_value("User", self.user, "user_image", self.user_image)

    def autoname(self):
        # assignment and working hours look agents up by user
        self.name = self.user

    def after_insert(self):
        self.set_user_roles()

    def on_update(self):
        self.publish_availability_update()
        self.capture_availability_telemetry()

    def validate_availability(self):
        """Only an enabled HD Agent Status may be set as availability.

        Guarded on the value actually changing so an agent whose status was
        disabled after the fact can still save unrelated fields.
        """
        if not self.availability or not self.has_value_changed("availability"):
            return

        if not frappe.db.exists(
            "HD Agent Status", {"name": self.availability, "enabled": 1}
        ):
            frappe.throw(_("Invalid availability"), frappe.ValidationError)

    def validate_availability_expiry(self):
        if self.availability == get_default_agent_status():
            self.availability_expires_on = None
            return

        expiry_changed = self.has_value_changed("availability_expires_on")
        # a new status starts on an end-of-day timer instead of inheriting the old one
        if self.has_value_changed("availability") and not expiry_changed:
            self.availability_expires_on = (
                self.get_end_of_today() if self.can_availability_expire() else None
            )
            return

        if not self.availability_expires_on:
            return

        if expiry_changed and self.is_availability_expired():
            frappe.throw(_("Pick a time in the future."))

    def can_availability_expire(self) -> bool:
        category = frappe.db.get_value("HD Agent Status", self.availability, "category")
        return bool(category) and category != "Active"

    def get_end_of_today(self) -> datetime:
        """End of today on the agent's clock, in system time like the stored value."""
        system_timezone = ZoneInfo(get_system_timezone())
        agent_timezone = ZoneInfo(
            frappe.db.get_value("User", self.user, "time_zone") or get_system_timezone()
        )
        end = datetime.now(agent_timezone).replace(
            hour=23, minute=59, second=59, microsecond=0
        )
        return end.astimezone(system_timezone).replace(tzinfo=None)

    def reset_availability(self):
        """Move the agent to the default status. Saves through the controller
        so the timestamp and the realtime update happen as for any change."""
        self.availability = get_default_agent_status()
        self.save(ignore_permissions=True)

    def expire_availability(self):
        """Reset a status whose timer ran out. Credited to the agent, who set
        the timer, so it does not read as someone else changing it."""
        # the agent may have changed status since the scheduler queried
        if not self.is_availability_expired():
            return
        self.flags.availability_changed_by = self.user
        self.reset_availability()

    def is_availability_expired(self) -> bool:
        return (
            bool(self.availability_expires_on)
            and get_datetime(self.availability_expires_on) <= now_datetime()
        )

    def get_availability_changed_by(self) -> str:
        return self.flags.get("availability_changed_by") or frappe.session.user

    def existing_value_changed(self, fieldname: str) -> bool:
        """Whether this save changes `fieldname` of an existing agent.

        Inserts are excluded: has_value_changed is True when there is no doc
        before save, but a new agent seeded with a default has not changed
        anything. Note validate_availability deliberately does not use this —
        a new agent must still be validated.
        """
        return bool(self.get_doc_before_save()) and self.has_value_changed(fieldname)

    def publish_availability_update(self):
        """Broadcast an availability change to every connected client."""
        # an expiry-only change still has to reach the agent's other tabs
        if not (
            self.existing_value_changed("availability")
            or self.existing_value_changed("availability_expires_on")
        ):
            return

        publish_event(
            "agent_availability_updated",
            data={
                "agent": self.name,
                "availability": self.availability,
                "availability_changed_on": self.availability_changed_on,
                "availability_expires_on": self.availability_expires_on,
                # so the client can tell if someone else changed their status
                "changed_by": self.get_availability_changed_by(),
            },
        )

    def capture_availability_telemetry(self):
        if not self.existing_value_changed("availability"):
            return

        capture_event("agent_availability_updated")

    def set_user_roles(self):
        user = frappe.get_doc("User", self.user)
        for role in ["Agent"]:
            user.append("roles", {"role": role})
        user.save(ignore_permissions=True)


def has_permission(doc: Document, ptype: str, user: str) -> bool:
    """Per-record access for HD Agent.

    An agent may only modify their own record — the Agent role grants blanket
    write on the doctype, which is what let one agent edit another's. Reads stay
    open so presence dots and assignment pickers can still list every agent, and
    managers are unrestricted.
    """
    if ptype not in ("write", "delete"):
        return True

    return is_agent_manager(user) or doc.user == user


def get_agent_working_hours(agents: list[str] | None = None) -> dict[str, list[str]]:
    """Names of the Working Hours each agent links to; None reads every agent. Agents with none ("Any time") are left out."""
    if agents == []:
        return {}
    filters = {"parenttype": "HD Agent"}
    if agents is not None:
        filters["parent"] = ["in", agents]
    hours = defaultdict(list)
    for row in frappe.get_all(
        "HD Agent Working Hours", filters=filters, fields=["parent", "working_hours"]
    ):
        hours[row.parent].append(row.working_hours)
    return dict(hours)


def get_shift_states(hours: dict[str, list[str]], at: datetime) -> dict[str, bool]:
    """
    Whether each agent of `get_agent_working_hours` works at `at` (union of the agent's HD Working Hours).
    A break counts as work: it stops only the SLA clock, not assignment.
    """
    return {
        agent: is_working([without_breaks(name) for name in names], at)
        for agent, names in hours.items()
    }


def rename_with_user(
    user: Document, method: str, old: str, new: str, merge: bool = False
):
    """User after_rename: keep the agent named after its user."""
    if frappe.db.exists("HD Agent", old) and not frappe.db.exists("HD Agent", new):
        frappe.rename_doc("HD Agent", old, new, force=True, show_alert=False)


def reset_expired_availability():
    """Scheduler job: move agents whose status timer ran out to the default."""
    agents = frappe.get_all(
        "HD Agent",
        filters={"availability_expires_on": ["<=", now_datetime()]},
        pluck="name",
    )
    # a savepoint per agent, so one failure does not undo the others
    for name in agents:
        try:
            frappe.db.savepoint("expire_availability")
            frappe.get_doc("HD Agent", name).expire_availability()
        except Exception:
            frappe.db.rollback(save_point="expire_availability")
            frappe.log_error(
                title="Could not clear an expired agent status",
                reference_doctype="HD Agent",
                reference_name=name,
            )


@frappe.whitelist()
def update_agent_role(user: str, new_role: str):
    """
    Update the role of the user to Agent
    """
    frappe.only_for(("Agent Manager", "System Manager"))

    user_doc = frappe.get_doc("User", user)

    if new_role == "Manager":
        user_doc.append_roles("Agent Manager", "System Manager")
    if new_role == "Agent":
        user_doc.append_roles("Agent")
        if "Agent Manager" in frappe.get_roles(user_doc.name):
            user_doc.remove_roles("Agent Manager", "System Manager")

    user_doc.save()

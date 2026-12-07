# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document


class HDBlockedSender(Document):
    def before_naming(self):
        self.normalize_sender()

    def validate(self):
        self.validate_sender()

    def normalize_sender(self):
        self.sender = (self.sender or "").strip().lower()

    def validate_sender(self):
        # loose on purpose: whatever real mail came from must be blockable
        if not re.fullmatch(r"[^@\s,<>]*@[^@\s,<>]+", self.sender):
            frappe.throw(_("Enter an address, or a domain such as @example.com."))


def is_blocked(address: str | None) -> bool:
    """Whether the address, or its whole domain, is on the blocked list."""
    if not address:
        return False
    domain = "@" + address.rpartition("@")[2]
    return bool(
        frappe.db.exists("HD Blocked Sender", {"name": ["in", [address, domain]]})
    )

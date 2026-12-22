# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class HDAISettings(Document):
    def validate(self):
        if (self.summary_message_count or 0) < 1:
            frappe.throw(_("Summarize after every N emails needs N of at least 1."))

# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class HDAISettings(Document):
    def validate(self):
        if not 1 <= (self.autogenerate_summary_after or 0) <= 10:
            frappe.throw(
                _("Summarize after every N emails needs N from {0} to {1}.").format(
                    1, 10
                )
            )

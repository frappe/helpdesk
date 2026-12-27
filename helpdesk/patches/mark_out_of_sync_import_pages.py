import frappe
from frappe.query_builder.functions import IfNull


def execute():
    """Out of sync was worked out when the pages were listed. It is now a status of its own."""
    page = frappe.qb.DocType("HD Article Import Page")
    (
        frappe.qb.update(page)
        .set(page.status, "Out of sync")
        .where(page.status == "Synced")
        .where(IfNull(page.article, "") != "")
        .where(page.imported_hash != page.content_hash)
    ).run()

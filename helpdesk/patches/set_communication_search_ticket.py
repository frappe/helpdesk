"""Fill reference_ticket on the email rows of the SQLite search index.

Emails were indexed with their ticket in reference_name only, and the permission
filter of the search matches on reference_ticket, so text found only in an email
was never returned. An in-place UPDATE avoids rebuilding the whole index; if it
fails, the index is dropped and rebuilt after migrate.
"""

import frappe

from helpdesk.search_sqlite import HelpdeskSearch


def execute():
    search = HelpdeskSearch()
    if not search.index_exists():
        return
    try:
        search.sql(
            """UPDATE search_fts
            SET reference_ticket = CAST(reference_name AS TEXT)
            WHERE doctype = 'Communication'
                AND reference_doctype = 'HD Ticket'
                AND reference_ticket IS NULL""",
            commit=True,
        )
    except Exception:  # noqa: BLE001 - any failure falls back to a full rebuild
        frappe.log_error(title="Email search index update failed, rebuilding")
        search.drop_index()

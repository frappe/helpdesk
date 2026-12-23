import frappe

CRAWL_LIMIT_FIELDS = (
    "crawl_max_pages",
    "crawl_max_minutes",
    "crawl_max_depth",
    "crawl_concurrency",
    "crawl_max_page_size",
)


def execute():
    """Fill the empty crawl limits: a migrate leaves new fields of a Single without their defaults."""
    current = frappe.db.get_singles_dict("HD Settings")
    meta = frappe.get_meta("HD Settings")
    missing = {
        field: meta.get_field(field).default
        for field in CRAWL_LIMIT_FIELDS
        if current.get(field) is None
    }
    if missing:
        frappe.db.set_single_value("HD Settings", missing)

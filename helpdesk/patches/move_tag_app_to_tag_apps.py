import frappe


def execute():
    """Move helpdesk's custom Tag `app` field into frappe's Tag App rows."""
    if frappe.db.has_column("Tag", "app"):
        for tag in get_helpdesk_tags():
            add_helpdesk_app(tag)

    # Deleting a Custom Field keeps its column, so the colours stay in the
    # `color` column that frappe's standard field now owns.
    for field in ("Tag-app", "Tag-color"):
        frappe.delete_doc("Custom Field", field, ignore_missing=True, force=True)


def get_helpdesk_tags() -> list[str]:
    tag = frappe.qb.DocType("Tag")
    return (
        frappe.qb.from_(tag)
        .select(tag.name)
        .where(tag.app == "helpdesk")
        .run(pluck=True)
    )


def add_helpdesk_app(tag: str) -> None:
    rows = frappe.get_all(
        "Tag App", filters={"parenttype": "Tag", "parent": tag}, pluck="app_name"
    )
    if "helpdesk" in rows:
        return
    # db_insert skips Tag validation, so an old colour outside the options does not stop it
    frappe.get_doc(
        {
            "doctype": "Tag App",
            "parent": tag,
            "parenttype": "Tag",
            "parentfield": "apps",
            "app_name": "helpdesk",
            "idx": len(rows) + 1,
        }
    ).db_insert()

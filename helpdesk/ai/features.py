import frappe
from frappe import _

FEATURES = (
    {
        "name": "ticket_summary",
        "label": "Ticket summary",
        "description": "A short recap at the end of the ticket timeline",
        "enabled_field": "summary_enabled",
    },
)


def _only_system_manager() -> None:
    # HD Admins (Agent Managers) are refused too: AI features are site wide
    frappe.only_for("System Manager")


@frappe.whitelist(methods=["GET"])
def get_features() -> list[dict]:
    _only_system_manager()
    settings = frappe.get_doc("HD AI Settings")
    return [
        {
            "name": feature["name"],
            "label": _(feature["label"]),
            "description": _(feature["description"]),
            "enabled": bool(settings.get(feature["enabled_field"])),
        }
        for feature in FEATURES
    ]


@frappe.whitelist(methods=["POST"])
def set_feature_enabled(feature: str, enabled: bool) -> None:
    _only_system_manager()
    field = next((f["enabled_field"] for f in FEATURES if f["name"] == feature), None)
    if not field:
        frappe.throw(_("Unknown AI feature: {0}").format(feature))
    settings = frappe.get_doc("HD AI Settings")
    settings.set(field, int(enabled))
    settings.save()

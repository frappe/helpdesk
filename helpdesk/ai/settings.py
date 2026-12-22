import frappe
from frappe import _

from helpdesk.ai.agents import SUMMARIZER

FEATURES = (
    {
        "name": "ticket_summary",
        "label": "Ticket summary",
        "description": "A short recap at the end of the ticket timeline",
        "enabled_field": "summary_enabled",
    },
)
SUMMARY_FIELDS = (
    "summary_enabled",
    "autogenerate_summary",
    "autogenerate_summary_after",
    "summary_on_resolve",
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


@frappe.whitelist(methods=["GET"])
def get_summary_settings() -> dict:
    _only_system_manager()
    settings = frappe.get_doc("HD AI Settings")
    agent = frappe.db.get_value(
        "Flow Agent", SUMMARIZER, ["model", "additional_instructions"], as_dict=True
    )
    return {
        **{field: settings.get(field) for field in SUMMARY_FIELDS},
        "model": agent.model if agent else None,
        "instructions": (agent.additional_instructions if agent else None) or "",
    }


@frappe.whitelist(methods=["POST"])
def save_summary_settings(
    summary_enabled: bool,
    autogenerate_summary: bool,
    autogenerate_summary_after: int,
    summary_on_resolve: bool,
    model: str | None,
    instructions: str | None,
) -> dict:
    """Model and instructions live on the Summarizer Flow Agent, so Flow shows them too."""
    _only_system_manager()
    if not frappe.db.exists("Flow Agent", SUMMARIZER):
        frappe.throw(_("The Summarizer agent is missing. Run a migrate to add it."))
    # Flow checks the agent's link filters only in the form; a disabled model fails every run.
    # An unchanged model passes, so a model disabled later in Flow does not block other settings.
    if (
        model
        and model != frappe.db.get_value("Flow Agent", SUMMARIZER, "model")
        and not frappe.db.exists(
            "Flow Model", {"name": model, "enabled": 1, "embedding": 0}
        )
    ):
        frappe.throw(_("Pick an enabled chat model."))
    settings = frappe.get_doc("HD AI Settings")
    settings.update(
        {
            "summary_enabled": int(summary_enabled),
            "autogenerate_summary": int(autogenerate_summary),
            "autogenerate_summary_after": autogenerate_summary_after,
            "summary_on_resolve": int(summary_on_resolve),
        }
    )
    settings.save()
    agent = frappe.get_doc("Flow Agent", SUMMARIZER)
    agent.model = model or None
    agent.additional_instructions = (instructions or "").strip()
    agent.save()
    return get_summary_settings()

from unittest.mock import patch

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.desk.doctype.tag.tag import add_tag, get_tags_for_app
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.tags import (
    FIRST_TICKET_TAG,
    FIRST_TICKET_TAG_COLOR,
    apply_tag,
    update_tags,
)
from helpdesk.patches import move_tag_app_to_tag_apps
from helpdesk.test_utils import create_agent, make_ticket

AGENT_EMAIL = "helpdesk-tag-agent@example.com"


def tag_apps(tag: str) -> list[str]:
    return frappe.get_all(
        "Tag App", filters={"parenttype": "Tag", "parent": tag}, pluck="app_name"
    )


def comment_contents(ticket: str, comment_type: str) -> list[str]:
    return frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
            "comment_type": comment_type,
        },
        pluck="content",
    )


class TestTicketTags(FrappeTestCase):
    """The tag picker sends one batch per edit session to
    `helpdesk.api.tags.update_tags`, which wraps frappe's update_document_tags
    with app=helpdesk. These tests guard that contract."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_agent(AGENT_EMAIL)
        cls.ticket = make_ticket()

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_doc_add_and_remove_tag(self):
        frappe.set_user(AGENT_EMAIL)
        # core's add_tag gives the tag the app of HD Ticket's module
        self.ticket.add_tag("vip-customer", "Red")

        self.assertEqual(frappe.db.get_value("Tag", "vip-customer", "color"), "Red")
        self.assertEqual(tag_apps("vip-customer"), ["helpdesk"])
        # the picker lists tags as the agent, not as Administrator
        listed = [t.name for t in get_tags_for_app("helpdesk", "vip-customer")]
        self.assertIn("vip-customer", listed)

        # colour is applied only on creation, and a repeat add is not a dupe
        self.ticket.add_tag("vip-customer", "Blue")
        self.assertEqual(frappe.db.get_value("Tag", "vip-customer", "color"), "Red")
        self.assertEqual(tag_apps("vip-customer"), ["helpdesk"])
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "_user_tags").count(
                "vip-customer"
            ),
            1,
        )

        # core's remove_tag is enough: it unlinks, and ignores a second call
        self.ticket.remove_tag("vip-customer")
        self.ticket.remove_tag("vip-customer")
        self.assertNotIn(
            "vip-customer",
            frappe.db.get_value("HD Ticket", self.ticket.name, "_user_tags") or "",
        )

        # a comma would corrupt the comma-separated _user_tags column
        self.assertRaises(frappe.ValidationError, self.ticket.add_tag, "a,b")

    def test_desk_tag_joins_helpdesk_and_keeps_colour(self):
        frappe.set_user(AGENT_EMAIL)
        add_tag("desk-minted", "HD Ticket", self.ticket.name)
        frappe.db.set_value("Tag", "desk-minted", "color", "Teal")
        self.assertEqual(tag_apps("desk-minted"), [])

        update_tags(
            "HD Ticket",
            self.ticket.name,
            added=[{"name": "desk-minted", "color": "Gray"}],
        )

        self.assertEqual(frappe.db.get_value("Tag", "desk-minted", "color"), "Teal")
        self.assertEqual(tag_apps("desk-minted"), ["helpdesk"])
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "_user_tags").count(
                "desk-minted"
            ),
            1,
        )

    def test_update_tags_applies_batch(self):
        frappe.set_user(AGENT_EMAIL)
        ticket = make_ticket()
        apply_tag("HD Ticket", ticket.name, "batch-old")

        # the response carries the new _user_tags, so the picker needs no reload
        user_tags = update_tags(
            "HD Ticket",
            ticket.name,
            added=[{"name": "batch-new", "color": "Blue"}, {"name": "batch-plain"}],
            removed=["batch-old"],
        )

        self.assertIn("batch-new", user_tags)
        self.assertIn("batch-plain", user_tags)
        self.assertNotIn("batch-old", user_tags)
        self.assertEqual(frappe.db.get_value("Tag", "batch-new", "color"), "Blue")
        self.assertEqual(frappe.db.get_value("Tag", "batch-plain", "color"), "Gray")
        self.assertEqual(tag_apps("batch-new"), ["helpdesk"])

        # frappe logs one comment per tag; helpdesk writes no Info line
        self.assertLessEqual(
            {"batch-old", "batch-new", "batch-plain"},
            set(comment_contents(ticket.name, "Tag")),
        )
        self.assertEqual(comment_contents(ticket.name, "Tag Removed"), ["batch-old"])
        self.assertEqual(comment_contents(ticket.name, "Info"), [])

        # empty batches are a no-op, not an error
        update_tags("HD Ticket", ticket.name)
        self.assertRaises(
            frappe.ValidationError,
            update_tags,
            "HD Ticket",
            ticket.name,
            added=[{"name": "x,y"}],
        )

    def test_update_tags_sends_one_doc_update(self):
        ticket = make_ticket()
        with patch("frappe.publish_realtime") as publish:
            update_tags("HD Ticket", ticket.name, added=[{"name": "live-one"}])
        ticket_updates = [
            c
            for c in publish.call_args_list
            if c.args[0] == "doc_update" and c.kwargs.get("docname") == ticket.name
        ]
        self.assertEqual(len(ticket_updates), 1)

    def test_first_ticket_is_tagged(self):
        requester = "helpdesk-first-timer@example.com"
        # the session user raises it, but the system is the author of the tag row
        frappe.set_user(AGENT_EMAIL)
        first = make_ticket("First one", raised_by=requester)
        frappe.set_user("Administrator")
        self.assertEqual(
            frappe.db.get_value(
                "Comment",
                {
                    "reference_name": first.name,
                    "comment_type": "Tag",
                    "content": FIRST_TICKET_TAG,
                },
                ["owner", "comment_email"],
            ),
            ("Administrator", "Administrator"),
        )
        # the timeline orders rows by time: the tag row follows the first message
        self.assertGreater(
            frappe.db.get_value(
                "Comment",
                {"reference_name": first.name, "comment_type": "Tag"},
                "creation",
            ),
            frappe.db.get_value(
                "Communication",
                {"reference_doctype": "HD Ticket", "reference_name": first.name},
                "communication_date",
            ),
        )
        second = make_ticket("Second one", raised_by=requester)

        self.assertIn(
            FIRST_TICKET_TAG,
            frappe.db.get_value("HD Ticket", first.name, "_user_tags"),
        )
        self.assertNotIn(
            FIRST_TICKET_TAG,
            frappe.db.get_value("HD Ticket", second.name, "_user_tags") or "",
        )
        self.assertEqual(
            frappe.db.get_value("Tag", FIRST_TICKET_TAG, "color"),
            FIRST_TICKET_TAG_COLOR,
        )
        self.assertIn("helpdesk", tag_apps(FIRST_TICKET_TAG))

    def test_tags_apply_to_any_doctype(self):
        frappe.set_user(AGENT_EMAIL)
        article = frappe.get_doc(
            {"doctype": "HD Article", "title": "Tagging an article"}
        ).insert()

        user_tags = update_tags(
            "HD Article", article.name, added=[{"name": "kb-topic", "color": "Cyan"}]
        )

        self.assertIn("kb-topic", user_tags)
        self.assertEqual(tag_apps("kb-topic"), ["helpdesk"])


class TestMoveTagAppPatch(FrappeTestCase):
    def test_moves_app_into_tag_apps_and_keeps_colour(self):
        # an old site still has helpdesk's custom `app` field on Tag
        create_custom_fields(
            {
                "Tag": [
                    {
                        "fieldname": "app",
                        "label": "App",
                        "fieldtype": "Select",
                        "options": "\nhelpdesk",
                        "insert_after": "description",
                    }
                ]
            }
        )
        # unique names: the custom field's DDL may commit, so rows can outlive the test
        hd_tag, desk_tag = (f"old-{frappe.generate_hash(length=8)}" for _ in range(2))
        frappe.get_doc(
            {
                "doctype": "Tag",
                "name": hd_tag,
                "color": "Orange",
                "app": "helpdesk",
                "apps": [{"app_name": "frappe"}],
            }
        ).insert()
        frappe.get_doc({"doctype": "Tag", "name": desk_tag, "app": ""}).insert()

        move_tag_app_to_tag_apps.execute()
        move_tag_app_to_tag_apps.execute()

        self.assertCountEqual(tag_apps(hd_tag), ["frappe", "helpdesk"])
        self.assertEqual(tag_apps(desk_tag), [])
        self.assertEqual(frappe.db.get_value("Tag", hd_tag, "color"), "Orange")
        self.assertFalse(frappe.db.exists("Custom Field", "Tag-app"))
        self.assertFalse(frappe.db.exists("Custom Field", "Tag-color"))

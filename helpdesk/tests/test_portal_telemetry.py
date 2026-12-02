from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.client import set_value
from frappe.tests import IntegrationTestCase
from frappe.tests.utils import change_settings

from helpdesk.api.customer import invite_members
from helpdesk.api.knowledge_base import (
    create_category,
    increment_views,
    vote_on_article,
)
from helpdesk.helpdesk.doctype.hd_ticket.api import new as new_ticket
from helpdesk.helpdesk.hooks.studio_app import update_website_context
from helpdesk.test_utils import (
    captured_events,
    create_agent,
    create_customer,
    delete_invitations,
    make_article,
    make_contact,
    make_customer_ticket,
    make_feedback_option,
    unique_email,
    unique_name,
)


class TestPortalTelemetry(IntegrationTestCase):
    """Customer portal success metrics: customers are captured, agents are not."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        frappe.set_user("Administrator")
        cls.customer = make_contact("portal-telemetry")["user"]
        cls.agent = create_agent(unique_email("portal-telemetry-agent")).name
        cls.article = make_article()

    def setUp(self) -> None:
        self.enterContext(change_settings("HD Settings", public_knowledge_base=1))
        self.capture = self.enterContext(patch("helpdesk.utils._capture"))

    def events(self) -> dict[str, dict]:
        return captured_events(self.capture)

    def reply_as(self, user: str) -> None:
        ticket = make_customer_ticket(self, self.customer)
        with self.set_user(user):
            frappe.get_doc("HD Ticket", ticket.name).create_communication_via_contact(
                "it is happening again"
            )

    def test_a_customer_reply_is_captured(self) -> None:
        self.reply_as(self.customer)

        self.assertIn("customer_replied", self.events())

    def test_an_agent_replying_from_the_portal_is_not_captured(self) -> None:
        self.reply_as(self.agent)

        self.assertNotIn("customer_replied", self.events())

    def test_raising_a_ticket_is_not_a_reply(self) -> None:
        with self.set_user(self.customer):
            make_customer_ticket(self, self.customer)

        self.assertNotIn("customer_replied", self.events())

    def test_a_customer_closing_with_a_rating_is_captured(self) -> None:
        option = make_feedback_option(unique_name("Telemetry rating"), rating=0.8)
        self.addCleanup(frappe.delete_doc, option.doctype, option.name, force=True)
        ticket = make_customer_ticket(self, self.customer)

        with self.set_user(self.customer):
            set_value(
                "HD Ticket", ticket.name, {"status": "Closed", "feedback": option.name}
            )

        events = self.events()
        self.assertIn("ticket_closed_by_customer", events)
        self.assertEqual(events["ticket_rated"], {"stars": 4})

    def test_an_agent_resolving_is_not_a_customer_close(self) -> None:
        ticket = make_customer_ticket(self, self.customer)

        with self.set_user(self.agent):
            set_value("HD Ticket", ticket.name, "status", "Resolved")

        events = self.events()
        self.assertIn("ticket_resolved", events)
        self.assertNotIn("ticket_closed_by_customer", events)

    def raise_ticket(self, origin: dict) -> None:
        with self.set_user(self.customer):
            ticket = new_ticket(
                {"subject": unique_name("Telemetry"), "description": "Still stuck"},
                origin=origin,
            )
        self.addCleanup(frappe.delete_doc, "HD Ticket", ticket.name, force=True)

    def test_a_ticket_raised_from_an_article_is_captured(self) -> None:
        self.raise_ticket({"from": "article", "article": self.article})

        events = self.events()
        self.assertEqual(
            events["ticket_created_via_customer"], {"entry_point": "Article"}
        )
        self.assertEqual(
            events["ticket_created_from_article"], {"article": self.article}
        )

    def test_a_ticket_raised_from_search_is_not_from_an_article(self) -> None:
        self.raise_ticket({"from": "search", "q": "login loop"})

        events = self.events()
        self.assertEqual(
            events["ticket_created_via_customer"], {"entry_point": "Search"}
        )
        self.assertNotIn("ticket_created_from_article", events)

    def test_a_category_created_by_an_agent_is_captured(self) -> None:
        with self.set_user(self.agent):
            create_category(unique_name("Telemetry Category"))

        self.assertEqual(self.events()["category_created"], {"subcategory": False})

    def test_an_article_view_is_captured_once_an_hour(self) -> None:
        with self.set_user(self.customer):
            increment_views(self.article)
            increment_views(self.article)

        views = [
            c for c in self.capture.call_args_list if c.args[0] == "article_viewed"
        ]
        self.assertEqual(len(views), 1)
        self.assertEqual(views[0].kwargs["properties"], {"article": self.article})

    def test_a_guest_article_view_is_captured(self) -> None:
        with self.set_user("Guest"):
            increment_views(make_article())

        self.assertIn("article_viewed", self.events())

    def test_an_agent_reading_an_article_is_not_captured(self) -> None:
        with self.set_user(self.agent):
            increment_views(make_article())

        self.assertNotIn("article_viewed", self.events())

    def test_an_article_vote_is_captured(self) -> None:
        with self.set_user(self.customer):
            vote_on_article(self.article, 2)

        self.assertEqual(self.events()["kb_article_voted"], {"vote": "not_helpful"})

    def test_a_portal_visit_is_captured_once_a_day(self) -> None:
        context = frappe._dict(
            doc=SimpleNamespace(doctype="Studio App", name="helpdesk")
        )
        with self.set_user(self.customer):
            update_website_context(context)

        self.capture.assert_called_once_with(
            "customer_portal_visited", "helpdesk", properties=None, interval="1d"
        )

    def test_a_guest_or_agent_visit_is_not_captured(self) -> None:
        context = frappe._dict(
            doc=SimpleNamespace(doctype="Studio App", name="helpdesk")
        )
        for user in ("Guest", self.agent):
            with self.set_user(user):
                update_website_context(context)

        self.capture.assert_not_called()


class TestPortalInviteTelemetry(IntegrationTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        frappe.set_user("Administrator")
        cls.manager = make_contact("telemetry-manager")
        cls.customer = create_customer(
            unique_name("Telemetry Org"),
            [{"contact_name": cls.manager["contact"], "is_manager": 1}],
        )
        cls.enterClassContext(
            change_settings("HD Settings", {"allow_customer_managers_to_invite": 1})
        )

    def test_a_manager_inviting_members_is_captured_with_the_count(self) -> None:
        invitees = [unique_email("telemetry-invitee") for _ in range(2)]
        for email in invitees:
            self.addCleanup(delete_invitations, email)

        with (
            patch("helpdesk.utils._capture") as capture,
            self.set_user(self.manager["user"]),
        ):
            invite_members(self.customer.name, invitees, False)

        self.assertEqual(
            captured_events(capture)["customer_members_invited"], {"count": 2}
        )

# -*- coding: utf-8 -*-
# Copyright (c) 2018, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request
from frappe.website.doctype.website_settings.website_settings import get_signup_roles
from frappe.website.serve import get_response
from frappe.website.utils import get_home_page, get_role_home_page

from helpdesk.api.config import get_config
from helpdesk.helpdesk.doctype.hd_settings.helpers import (
    KNOWLEDGE_BASE_HOME,
    TICKETS_HOME,
)
from helpdesk.patches.clear_customer_role_home_page import (
    execute as clear_role_home_page,
)
from helpdesk.setup.install import before_uninstall, set_portal_defaults
from helpdesk.test_utils import create_agent, get_or_make_user

CUSTOMER = "home-page-customer@example.com"
AGENT_CUSTOMER = "home-page-agent@example.com"


class TestCustomerHomePage(IntegrationTestCase):
    def open_desk(self, user: str, path: str = "/helpdesk"):
        frappe.set_user(user)
        set_request(method="GET", path=path)
        return get_response()

    def setUp(self) -> None:
        self.customer = make_customer(CUSTOMER)
        self.agent_customer = create_agent(AGENT_CUSTOMER).name
        frappe.get_doc("User", self.agent_customer).add_roles("HD Customer")
        # get_response commits, so the rollback alone would leave the setting off.
        prefer = frappe.db.get_single_value("HD Settings", "prefer_knowledge_base")
        self.addCleanup(self.restore_prefer_knowledge_base, prefer)
        frappe.db.set_single_value("HD Settings", "prefer_knowledge_base", 0)

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def restore_prefer_knowledge_base(self, value) -> None:
        frappe.db.set_single_value("HD Settings", "prefer_knowledge_base", value)
        frappe.db.commit()  # nosemgrep

    def test_customers_go_on_to_their_tickets(self) -> None:
        response = self.open_desk(self.customer)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], TICKETS_HOME)

    def test_customers_go_on_to_the_knowledge_base_when_preferred(self) -> None:
        frappe.db.set_single_value("HD Settings", "prefer_knowledge_base", 1)
        self.assertEqual(
            self.open_desk(self.customer).headers["Location"], KNOWLEDGE_BASE_HOME
        )

    def test_an_agent_who_is_also_a_customer_stays_on_the_desk(self) -> None:
        self.assertEqual(self.open_desk(self.agent_customer).status_code, 200)

    def test_a_deep_link_is_left_to_the_desk_router(self) -> None:
        response = self.open_desk(self.customer, "/helpdesk/tickets/1")
        self.assertEqual(response.status_code, 200)

    def test_the_site_setup_wizard_comes_before_the_desk(self) -> None:
        with patch("frappe.is_setup_complete", return_value=False):
            response = self.open_desk("Administrator")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers["Location"], "/desk/setup-wizard")
            # an agent cannot finish the wizard, so is not sent to it
            self.assertEqual(self.open_desk(self.agent_customer).status_code, 200)
            # a site that opted out of the wizard
            with patch.dict(frappe.conf, {"skip_setup_wizard": 1}):
                self.assertEqual(self.open_desk("Administrator").status_code, 200)

    def test_the_desk_opens_once_the_site_is_set_up(self) -> None:
        with patch("frappe.is_setup_complete", return_value=True):
            self.assertEqual(self.open_desk("Administrator").status_code, 200)


class TestEmailBrandImage(IntegrationTestCase):
    """Sign-in and invite emails show Website Settings' app logo."""

    def set_brand(self, brand_logo: str = "", favicon: str = "") -> str:
        settings = frappe.get_single("HD Settings")
        settings.update({"brand_logo": brand_logo, "favicon": favicon})
        settings.save()
        return frappe.db.get_single_value("Website Settings", "app_logo")

    def setUp(self) -> None:
        frappe.db.set_single_value("HD Settings", {"brand_logo": "", "favicon": ""})
        frappe.db.set_single_value("Website Settings", "app_logo", "")

    def test_the_logo_marks_auth_emails(self) -> None:
        self.assertEqual(
            self.set_brand("/files/logo.png", "/files/icon.png"), "/files/logo.png"
        )

    def test_an_icon_only_brand_marks_auth_emails(self) -> None:
        self.assertEqual(self.set_brand(favicon="/files/icon.png"), "/files/icon.png")

    def test_removing_the_brand_image_clears_it(self) -> None:
        self.set_brand(favicon="/files/icon.png")
        self.assertFalse(self.set_brand())

    def test_a_logo_set_elsewhere_stays(self) -> None:
        frappe.db.set_single_value("Website Settings", "app_logo", "/files/theirs.png")
        self.assertEqual(self.set_brand("/files/logo.png"), "/files/theirs.png")
        self.assertEqual(self.set_brand(), "/files/theirs.png")


class TestKnowledgeBaseHomePage(IntegrationTestCase):
    """The setting makes the knowledge base the site's home page for guests."""

    def set_setting(self, value: int) -> str:
        settings = frappe.get_single("HD Settings")
        settings.knowledge_base_home_page_for_guests = value
        settings.save()
        return frappe.db.get_single_value("Website Settings", "home_page")

    def guest_home_page(self) -> str:
        frappe.set_user("Guest")
        try:
            return get_home_page()
        finally:
            frappe.set_user("Administrator")

    def setUp(self) -> None:
        frappe.db.set_single_value("Website Settings", "home_page", "")
        frappe.db.set_single_value(
            "HD Settings", "knowledge_base_home_page_for_guests", 0
        )
        frappe.db.set_single_value("HD Settings", "public_knowledge_base", 1)
        frappe.clear_cache()

    def test_guests_land_on_the_knowledge_base(self) -> None:
        self.assertEqual(self.set_setting(1), "help")
        self.assertEqual(self.guest_home_page(), "help")

    def test_turning_it_off_restores_the_login_page(self) -> None:
        self.set_setting(1)
        self.assertFalse(self.set_setting(0))
        self.assertEqual(self.guest_home_page(), "login")

    def test_turning_it_off_keeps_a_home_page_set_elsewhere(self) -> None:
        self.set_setting(1)
        frappe.db.set_single_value("Website Settings", "home_page", "about")
        self.assertEqual(self.set_setting(0), "about")

    def test_making_the_knowledge_base_private_turns_it_off(self) -> None:
        self.set_setting(1)
        settings = frappe.get_single("HD Settings")
        settings.public_knowledge_base = 0
        settings.save()
        self.assertEqual(settings.knowledge_base_home_page_for_guests, 0)
        self.assertEqual(self.guest_home_page(), "login")


class TestGuestOnlySettings(IntegrationTestCase):
    """Guests reach only a public knowledge base, so their settings need one."""

    GUEST_ONLY = (
        "allow_anonymous_article_voting",
        "knowledge_base_home_page_for_guests",
    )

    def setUp(self) -> None:
        frappe.db.set_single_value(
            "HD Settings",
            {field: 0 for field in self.GUEST_ONLY} | {"public_knowledge_base": 0},
        )

    def turn_on(self, field: str):
        settings = frappe.get_single("HD Settings")
        settings.set(field, 1)
        return settings.save()

    def test_cannot_turn_on_while_private(self) -> None:
        for field in self.GUEST_ONLY:
            with self.subTest(field=field), self.assertRaises(frappe.ValidationError):
                self.turn_on(field)

    def test_can_turn_on_while_public(self) -> None:
        frappe.db.set_single_value("HD Settings", "public_knowledge_base", 1)
        for field in self.GUEST_ONLY:
            self.assertEqual(self.turn_on(field).get(field), 1)

    def test_a_site_already_in_that_state_still_saves(self) -> None:
        frappe.db.set_single_value("HD Settings", "allow_anonymous_article_voting", 1)
        settings = frappe.get_single("HD Settings")
        before = settings.prefer_knowledge_base
        self.addCleanup(
            frappe.db.set_single_value, "HD Settings", "prefer_knowledge_base", before
        )
        settings.prefer_knowledge_base = int(not before)
        settings.save()


class TestBannerImage(IntegrationTestCase):
    def save_banner(self, url: str):
        settings = frappe.get_single("HD Settings")
        settings.banner_image = url
        return settings.save()

    def tearDown(self) -> None:
        frappe.db.set_single_value("HD Settings", "banner_image", None)

    def test_a_linked_image_is_refused(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            self.save_banner("https://tracker.example.com/pixel.png")

    def test_an_uploaded_image_saves(self) -> None:
        self.assertEqual(
            self.save_banner("/files/banner.png").banner_image, "/files/banner.png"
        )


def make_customer(email: str) -> str:
    user = get_or_make_user(email, first_name="Home Page", user_type="Website User")
    user.add_roles("HD Customer")
    return user.name


class TestKnowledgeBaseFooter(IntegrationTestCase):
    def save_footer(self, items: list[dict], **fields) -> None:
        settings = frappe.get_single("HD Settings")
        settings.update({"show_footer": 1, "footer_items": items, **fields})
        settings.save()

    def column(self, title: str = "Product", *urls: str) -> list[dict]:
        links = [
            {"label": f"Link {url}", "url": url, "parent_label": title} for url in urls
        ]
        return [{"label": title}, *links]

    def test_a_complete_footer_saves(self) -> None:
        self.save_footer(
            self.column(
                "Product",
                "https://example.com/pricing",
                "http://example.com/docs",
                "/help",
                "mailto:hi@example.com",
            ),
            social_links=[
                {
                    "label": "GitHub",
                    "url": "https://github.com/example",
                    "parent_label": "Product",
                }
            ],
        )
        settings = frappe.get_single("HD Settings")
        self.assertIsNone(settings.social_links[0].parent_label)
        self.assertEqual(
            [d.url for d in settings.footer_items if d.parent_label],
            [
                "https://example.com/pricing",
                "http://example.com/docs",
                "/help",
                "mailto:hi@example.com",
            ],
        )

    def test_unsafe_footers_are_refused(self) -> None:
        cases = (
            {"items": self.column("Product", "javascript:alert(1)")},
            {"items": self.column("Product", "example.com")},
            {"items": self.column("Product", "https://")},
            {"items": self.column("Product", "http:example.com")},
            {"items": self.column("Product", "mailto:")},
            {"items": self.column("Product", "")},
            {"items": self.column("Product")},
            {
                "items": [
                    *self.column("Product", "/help"),
                    {"label": "Orphan", "url": "/help", "parent_label": "Company"},
                ]
            },
            {
                "items": [],
                "social_links": [{"label": "GitHub", "url": "data:text/html,hi"}],
            },
        )
        for case in cases:
            with self.subTest(case=case), self.assertRaises(frappe.ValidationError):
                self.save_footer(**case)

    def test_at_most_four_columns(self) -> None:
        columns = [self.column(f"Column {index}", "/help") for index in range(5)]
        self.save_footer([row for column in columns[:4] for row in column])
        with self.assertRaises(frappe.ValidationError):
            self.save_footer([row for column in columns for row in column])

    def test_column_titles_differ(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            self.save_footer(
                self.column("Product", "/a") + self.column("Product", "/b")
            )

    def test_guests_get_the_footer_only_while_it_is_shown_and_public(self) -> None:
        self.save_footer(self.column("Product", "/help"), footer_tagline="Hi")
        for is_public, show_footer, rows, tagline in (
            (1, 1, 2, "Hi"),
            (1, 0, 0, None),
            (0, 1, 0, None),
        ):
            frappe.db.set_single_value(
                "HD Settings", "public_knowledge_base", is_public
            )
            frappe.db.set_single_value("HD Settings", "show_footer", show_footer)
            frappe.set_user("Guest")
            try:
                config = get_config()
                self.assertEqual(len(config.footer_items), rows)
                self.assertEqual(config.footer_tagline, tagline)
            finally:
                frappe.set_user("Administrator")


class TestLoginHomePage(IntegrationTestCase):
    """Where login sends a user. A role's home page outranks the Default App, so
    Helpdesk's roles carry none and a hook names the home page instead."""

    def home_page(self, user: str) -> str:
        frappe.set_user(user)
        try:
            return get_home_page()
        finally:
            frappe.set_user("Administrator")

    def setUp(self) -> None:
        # as Helpdesk left the roles before
        for role in ("HD Customer", "HD Customer Manager"):
            frappe.db.set_value("Role", role, "home_page", "/helpdesk")
        frappe.db.set_single_value("Website Settings", "home_page", "")
        clear_role_home_page()

    def test_no_role_home_page_stands_above_the_default_app(self) -> None:
        # Administrator holds every role, the customer roles included
        self.assertIsNone(get_role_home_page())

    def test_agents_and_customers_still_land_on_helpdesk(self) -> None:
        agent = create_agent("login-home-agent@example.com").name
        customer = make_customer("login-home-customer@example.com")
        other = get_or_make_user("login-home-other@example.com").name

        self.assertEqual(self.home_page(agent), "helpdesk")
        # /helpdesk sends a customer on to the portal
        self.assertEqual(self.home_page(customer), "helpdesk")
        self.assertNotEqual(self.home_page(other), "helpdesk")

    def test_a_role_home_page_set_by_the_site_is_kept(self) -> None:
        frappe.db.set_value("Role", "HD Customer", "home_page", "/my-portal")
        clear_role_home_page()
        self.assertEqual(
            frappe.db.get_value("Role", "HD Customer", "home_page"), "/my-portal"
        )

    def test_signups_become_customers_until_uninstall(self) -> None:
        set_portal_defaults()
        self.assertIn("HD Customer", get_signup_roles())

        frappe.db.set_value("Role", "HD Customer", "home_page", "/helpdesk")
        before_uninstall()
        self.assertNotIn("HD Customer", get_signup_roles())
        self.assertIsNone(frappe.db.get_value("Role", "HD Customer", "home_page"))

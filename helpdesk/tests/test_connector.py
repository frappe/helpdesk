from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request

from helpdesk.api.connector import CLIENT_ID, ensure_gateway_client, return_to_connector
from helpdesk.auth import authenticate

GATEWAY = "https://gateway.example.test"
RETURN_TO = f"{GATEWAY}/connect/return?flow=abc"


class TestConnector(IntegrationTestCase):
    def setUp(self):
        self.enterContext(patch.dict(frappe.conf, {"mcp_gateway_url": GATEWAY}))
        set_request(method="GET", path="/", base_url="https://acme.example.test")

    def tearDown(self):
        frappe.local.response.pop("type", None)
        frappe.local.response.pop("location", None)
        frappe.db.rollback()

    def test_returns_to_the_gateway_with_the_address_the_request_came_in_on(self):
        return_to_connector(RETURN_TO)

        self.assertEqual(frappe.local.response["type"], "redirect")
        self.assertEqual(
            frappe.local.response["location"], f"{RETURN_TO}&site=acme.example.test"
        )

    def test_refuses_anything_but_the_gateway(self):
        for url in (
            "https://evil.example.test/connect/return",
            "http://gateway.example.test/connect/return",
        ):
            with self.assertRaises(frappe.PermissionError):
                return_to_connector(url)

    def test_gateway_client_is_public_and_redirects_only_to_the_gateway(self):
        frappe.delete_doc_if_exists("OAuth Client", CLIENT_ID)
        ensure_gateway_client()

        client = frappe.get_doc("OAuth Client", CLIENT_ID)
        self.assertEqual(client.redirect_uris, f"{GATEWAY}/site/callback")
        self.assertEqual(client.token_endpoint_auth_method, "None")
        self.assertFalse(client.skip_authorization)

    def test_gateway_client_follows_a_new_gateway_address(self):
        ensure_gateway_client()
        with patch.dict(frappe.conf, {"mcp_gateway_url": "https://other.example.test"}):
            ensure_gateway_client()

        redirect = frappe.db.get_value("OAuth Client", CLIENT_ID, "redirect_uris")
        self.assertEqual(redirect, "https://other.example.test/site/callback")

    def test_customers_reach_the_connector_when_endpoints_are_blocked(self):
        customer = frappe.get_doc(
            {
                "doctype": "User",
                "email": "mcp-customer@example.test",
                "first_name": "Customer",
            }
        ).insert(ignore_permissions=True)
        self.assertEqual(customer.user_type, "Website User")
        frappe.local.form_dict = frappe._dict()

        with (
            patch.dict(frappe.conf, {"block_endpoints": 1}),
            self.set_user(customer.name),
        ):
            for path in (
                "/api/v2/mcp",
                "/api/method/helpdesk.api.connector.return_to_connector",
            ):
                set_request(method="GET", path=path)
                authenticate()

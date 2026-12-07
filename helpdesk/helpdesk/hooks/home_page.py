import frappe

from helpdesk.api.permission import ALLOWED_APP_ROLES


def get_website_user_home_page(user):
    if ALLOWED_APP_ROLES.intersection(frappe.get_roles(user)):
        return "/helpdesk"

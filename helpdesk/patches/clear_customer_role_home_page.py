from helpdesk.setup.install import clear_customer_role_home_page


def execute():
    """The customer roles' home page outranked the Default App of every system
    user holding them, Administrator included. `get_user_home_page` replaces it."""
    clear_customer_role_home_page()

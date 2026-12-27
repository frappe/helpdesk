import json

import frappe
from frappe.query_builder.functions import Cast_, Extract, Function


def sql_date(expr):
    """Truncate a datetime expression to a calendar date across MariaDB, PostgreSQL, and SQLite."""
    if frappe.db.db_type == "postgres":
        return Cast_(expr, "date")
    return Function("DATE", expr)


def sql_year(expr):
    """Extract numeric calendar year across MariaDB, PostgreSQL, and SQLite."""
    if frappe.db.db_type == "postgres":
        return Cast_(Extract("year", expr), "integer")
    if frappe.db.db_type == "sqlite":
        return Cast_(Function("strftime", "%Y", expr), "integer")
    return Function("YEAR", expr)


def sql_month(expr):
    """Extract numeric calendar month (1..12) across MariaDB, PostgreSQL, and SQLite."""
    if frappe.db.db_type == "postgres":
        return Cast_(Extract("month", expr), "integer")
    if frappe.db.db_type == "sqlite":
        return Cast_(Function("strftime", "%m", expr), "integer")
    return Function("MONTH", expr)


def assigned_to_cond(assign_field, user: str):
    """Match a user inside Frappe's JSON-array `_assign` column on MariaDB, PostgreSQL, and SQLite."""
    if frappe.db.db_type == "mariadb":
        return Function("JSON_SEARCH", assign_field, "one", user).isnotnull()
    return assign_field.like(f"%{json.dumps(user)}%")


def assigned_to_sql(column_sql: str, user: str) -> str:
    """Raw SQL WHERE fragment matching `user` in `_assign` across MariaDB, PostgreSQL, and SQLite."""
    if frappe.db.db_type == "mariadb":
        return (
            f"(JSON_SEARCH({column_sql}, 'all', {frappe.db.escape(user)}) IS NOT NULL)"
        )
    pattern = f"%{json.dumps(user)}%"
    return f"({column_sql} LIKE {frappe.db.escape(pattern)})"

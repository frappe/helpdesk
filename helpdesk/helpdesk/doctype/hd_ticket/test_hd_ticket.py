# Copyright (c) 2023, Frappe Technologies and Contributors
# See license.txt

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.client import get as client_get
from frappe.client import save as client_save
from frappe.client import set_value as client_set_value
from frappe.desk.form.utils import add_comment as desk_add_comment
from frappe.tests import IntegrationTestCase, change_settings
from frappe.utils import (
    add_to_date,
    get_datetime,
    get_user_by_email,
    getdate,
    now_datetime,
)

from helpdesk.api.doc import get_quick_filters
from helpdesk.api.ticket import bulk_reply
from helpdesk.consts import DEFAULT_SLA, DEFAULT_TICKET_TEMPLATE
from helpdesk.helpdesk.doctype.hd_ticket.api import (
    get_communications,
    get_one,
    get_ticket_contact,
    get_timeline_changes,
    merge_ticket,
    new,
    split_ticket,
)
from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import (
    HDTicket,
    close_tickets_after_n_days,
    has_permission,
    permission_query,
)
from helpdesk.helpdesk.doctype.hd_ticket_template.api import get_one as get_ticket_form
from helpdesk.helpdesk.utils.email import default_ticket_outgoing_email_account
from helpdesk.overrides.email_account import CustomInboundMail
from helpdesk.patches import set_ticket_source
from helpdesk.patches.set_ticket_source import OLD_FIELD
from helpdesk.test_utils import (
    SLA_PRIORITY_NAME,
    add_comment,
    add_contact_in_customer,
    add_holiday,
    add_message,
    create_agent,
    create_contact,
    create_customer,
    default_template_rows,
    get_current_week_monday,
    get_custom_field_permlevel,
    get_customer_ticket,
    get_latest_ticket_communication,
    get_priority_response_resolution_time,
    is_outside_hours_banner_shown,
    make_agent,
    make_assignment_rule,
    make_contact,
    make_email_account,
    make_feedback_option,
    make_form_script,
    make_inbox,
    make_notification_log,
    make_priority,
    make_sla,
    make_status,
    make_team,
    make_template,
    make_ticket,
    other_priority,
    remove_holidays,
    set_custom_field_permlevel,
    set_default_template_rows,
    set_ticket_status_and_communication_date,
    ticket_field_permlevel,
    unique_email,
    update_role_in_customer,
    upload_test_file,
)
from helpdesk.utils import get_context

ERROR_MSG_RESPONSE = "Response time differs by more than 1 second"
ERROR_MSG_RESOLUTION = "Resolution time differs by more than 1 second"

SLA_DOCTYPE = "HD Service Level Agreement"
UNINCLUDED_PRIORITY = "Critical"  # deliberately absent from every SLA's priorities


def set_default_sla(name: str, value: int):
    """Tick or untick a policy as the Default SLA, through the controller."""
    sla = frappe.get_doc(SLA_DOCTYPE, name)
    sla.default_sla = value
    sla.save()


def get_ticket_obj():
    return {
        "doctype": "HD Ticket",
        "subject": "Test Ticket",
        "description": "Test Ticket Description",
    }


def sent_replies(ticket_name: str):
    """Agent replies saved on a ticket, oldest first."""
    return frappe.get_all(
        "Communication",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": ticket_name,
            "sent_or_received": "Sent",
        },
        fields=["name", "message_id", "in_reply_to"],
        order_by="creation asc",
    )


non_agent = "non_agent@test.com"
agent = "agent@test.com"
agent2 = "agent2@test.com"


CONTACTS = [
    "testc1@example.com",
    "testc2@example.com",
    "testc3@example.com",
    "testc4@example.com",
]
CUSTOMERS = ["Test Org 1", "Test Org 2"]


class TestHDTicket(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # once per class: MariaDB 10.6 crashes on deleting them again after a rollback
        frappe.db.delete("HD Ticket")

    def setUp(self):
        # a user's ID is not their email, so find them by email and link by ID
        for first_name, email, agent_name in (
            ("Non Agent", non_agent, None),
            ("Agent", agent, "agent"),
            ("Agent2", agent2, "agent2"),
        ):
            user = get_user_by_email(email) or (
                frappe.get_doc(
                    {"doctype": "User", "first_name": first_name, "email": email}
                )
                .insert()
                .name
            )
            if agent_name and not frappe.db.exists("HD Agent", {"user": user}):
                frappe.get_doc(
                    {"doctype": "HD Agent", "user": user, "agent_name": agent_name}
                ).insert()
        frappe.set_value("HD Settings", "HD Settings", "enable_outside_hours_banner", 1)

    def test_ticket_creation(self):
        ticket = frappe.get_doc(get_ticket_obj())
        ticket.insert()
        self.assertTrue(ticket.name)

    def test_update_perms_skipped_without_a_previous_version(self):
        # a before_insert hook that persists the ticket clears __islocal, so is_new()
        # can be False on create while there is still no previous version to check
        frappe.set_user(get_user_by_email(non_agent))
        ticket = frappe.get_doc({**get_ticket_obj(), "source": "Portal"})
        ticket.set("__islocal", False)
        ticket.check_update_perms()
        frappe.set_user("Administrator")

    def test_update_perms_blocked_on_a_reopened_rated_ticket(self):
        feedback_option = make_feedback_option("Reopened rating")
        self.addCleanup(
            frappe.delete_doc, feedback_option.doctype, feedback_option.name, force=True
        )
        reopened = self._edit_as_customer("Open", feedback=feedback_option.name)
        with self.assertRaises(frappe.PermissionError):
            reopened.check_update_perms()

    def test_update_perms_blocked_on_a_closed_ticket(self):
        with self.assertRaises(frappe.PermissionError):
            self._edit_as_customer("Closed").check_update_perms()

    def _edit_as_customer(self, status: str, **values):
        ticket = frappe.get_doc({**get_ticket_obj(), "source": "Portal"}).insert()
        ticket.db_set({"status": status, **values})
        frappe.set_user(get_user_by_email(non_agent))
        self.addCleanup(frappe.set_user, "Administrator")
        edited = frappe.get_doc("HD Ticket", ticket.name)
        edited.subject = "Edited by the customer"
        edited.load_doc_before_save()
        return edited

    def test_a_message_is_marked_by_its_author_s_role(self):
        """A deactivated agent keeps the role; the HD Agent record decides."""
        # own agent: deactivating the shared one leaks into later tests
        agent_user = create_agent(unique_email("marked-agent"))
        sender = agent_user.email
        ticket = make_ticket()
        add_message(ticket.name, "Received", sender)
        add_message(ticket.name, "Received", non_agent)

        self.assertEqual(
            self.agent_senders(ticket.name) & {sender, non_agent}, {sender}
        )

        frappe.db.set_value("HD Agent", agent_user.name, "is_active", 0)
        self.assertNotIn(sender, self.agent_senders(ticket.name))

    def agent_senders(self, ticket_name: str) -> set[str]:
        return {c.sender for c in get_communications(ticket_name) if c.is_agent}

    def test_parse_content_strips_html_comments(self):
        ticket = frappe.get_doc(get_ticket_obj())
        ticket.insert()
        content = (
            "<blockquote><!--[if !mso]><!--><!--<![endif]-->"
            "<!--[if gte mso 9]><xml><o:shapedefaults/></xml><![endif]-->"
            "<p>Dear Admin,</p></blockquote>"
        )
        parsed = ticket.parse_content(content)
        self.assertNotIn("<!--", parsed)
        self.assertIn("<p>Dear Admin,</p>", parsed)

    def test_agent_flow(self):
        ticket = frappe.get_doc(get_ticket_obj())
        ticket.insert()

        ticket.assign_agent(get_user_by_email(agent))
        ticket.assign_agent(get_user_by_email(agent2))
        notification = frappe.get_all(
            "Notification Log",
            filters={
                "document_type": "HD Ticket",
                "document_name": ticket.name,
                "type": "Assignment",
                "app": "helpdesk",
                "for_user": [
                    "in",
                    [get_user_by_email(agent), get_user_by_email(agent2)],
                ],
                "from_user": "Administrator",
            },
        )
        self.assertEqual(len(notification), 2)
        ticket = frappe.get_doc("HD Ticket", ticket.name)
        ticket.status = "Replied"
        ticket.save()

        ticket.status = "Open"
        ticket.save()
        self.assertTrue(ticket)

        notification = frappe.get_all(
            "Notification Log",
            filters={
                "document_type": "HD Ticket",
                "document_name": ticket.name,
                "type": "Ticket Reopened",
                "app": "helpdesk",
                "for_user": [
                    "in",
                    [get_user_by_email(agent), get_user_by_email(agent2)],
                ],
                "from_user": "Administrator",
            },
        )
        self.assertEqual(len(notification), 2)

        ticket.status = "Resolved"
        ticket.save()
        self.assertTrue(ticket)

        ticket.status = "Closed"
        ticket.save()
        self.assertTrue(ticket)

    def test_non_agent_flow(self):
        ticket = frappe.get_doc(get_ticket_obj())
        ticket.insert()

        ticket.assign_agent(get_user_by_email(non_agent))
        notification = frappe.get_all(
            "Notification Log",
            filters={
                "document_type": "HD Ticket",
                "document_name": ticket.name,
                "type": "Assignment",
                "app": "helpdesk",
                "for_user": get_user_by_email(non_agent),
                "from_user": "Administrator",
            },
        )
        self.assertEqual(len(notification), 1)

        ticket = frappe.get_doc("HD Ticket", ticket.name)
        ticket.status = "Replied"
        ticket.save()
        self.assertTrue(ticket)

        ticket.status = "Open"
        ticket.save()
        self.assertTrue(ticket)

        ticket.status = "Resolved"
        ticket.save()
        self.assertTrue(ticket)

        ticket.status = "Closed"
        ticket.save()
        self.assertTrue(ticket)

    def test_mark_seen_returns_cleared_count(self):
        ticket = frappe.get_doc(get_ticket_obj()).insert()
        for name in ("markseen1", "markseen2"):
            make_notification_log(name, ticket.name, "Administrator", app="helpdesk")

        self.assertEqual(ticket.mark_seen(), 2)
        self.assertEqual(ticket.mark_seen(), 0, "nothing left to clear")

    # Working hours default to 10:00 to 18:00 from Monday to Friday
    # And priorities default to
    # Low: 24 hour response, 72 hours resolution
    # Medium: 8 hour response, 24 hours resolution
    # High: 1 hour response, 4 hours resolution
    # Urgent: 30 minutes response, 2 hours resolution

    def test_response_resolution_working_day(self):
        ticket_creation = get_current_week_monday()
        ticket = make_ticket(
            priority="High", service_level_agreement_creation=ticket_creation
        )

        expected_response_by = add_to_date(ticket_creation, hours=1)  # 1 hour later
        expected_resolution_by = add_to_date(ticket_creation, hours=4)  # 4 hours later

        self.assertAlmostEqual(
            expected_response_by.timestamp(),
            ticket.response_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESPONSE,
        )
        self.assertAlmostEqual(
            expected_resolution_by.timestamp(),
            ticket.resolution_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESOLUTION,
        )

    def test_response_resolution_before_working_hours(self):
        day_start_time_hours = 10
        hours_before_working = 2
        ticket_creation = getdate(get_current_week_monday())
        ticket_creation = add_to_date(
            ticket_creation, hours=day_start_time_hours - hours_before_working
        )  # Monday 8:00 AM

        ticket = make_ticket(
            priority="High", service_level_agreement_creation=ticket_creation
        )

        # high priority has 1 hour response time and 4 hours resolution time
        first_response, resolution = get_priority_response_resolution_time(
            DEFAULT_SLA, "High", ticket_creation, add_to_time=False
        )
        # start time = 10:00 AM
        # response time = 11:00 AM
        # resolution time = 14:00 PM
        first_response_hours = day_start_time_hours + (
            first_response / 3600
        )  # 1 hour later
        resolution_hours = day_start_time_hours + (resolution / 3600)  # 4 hours later
        expected_first_response = add_to_date(
            getdate(ticket_creation), hours=first_response_hours
        )  # 11:00 AM
        expected_resolution = add_to_date(
            getdate(ticket_creation), hours=resolution_hours
        )  # 4 hours from 10:00 AM

        self.assertAlmostEqual(
            expected_first_response.timestamp(),
            ticket.response_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESPONSE,
        )
        self.assertAlmostEqual(
            expected_resolution.timestamp(),
            ticket.resolution_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESOLUTION,
        )

    def test_response_resolution_after_working_hours(self):
        ticket_creation = get_current_week_monday(hours=20)  # Monday 8:00 PM
        ticket = make_ticket(
            priority="Urgent", service_level_agreement_creation=ticket_creation
        )  # 30 minutes response time, 2 hours resolution time
        expected_response_by = add_to_date(
            getdate(ticket_creation), days=1, hours=10, minutes=30
        )  # Tuesday 10:30 AM
        expected_resolution_by = add_to_date(
            getdate(ticket_creation), days=1, hours=12
        )  # Tuesday 12:00 PM

        self.assertAlmostEqual(
            expected_response_by.timestamp(),
            ticket.response_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESPONSE,
        )
        self.assertAlmostEqual(
            expected_resolution_by.timestamp(),
            ticket.resolution_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESOLUTION,
        )

    def test_response_resolution_non_working_day(self):
        ticket_creation = add_to_date(
            get_current_week_monday(hours=0), days=5, hours=15
        )  # Saturday 3:00 PM
        ticket = make_ticket(
            priority="Low", service_level_agreement_creation=ticket_creation
        )
        response_time, resolution_time = get_priority_response_resolution_time(
            ticket.sla, ticket.priority, add_to_time=False
        )

        expected_response_by = add_to_date(
            getdate(ticket_creation), days=4, hours=18
        )  # Next week wednesday at 6:00 PM
        expected_resolution_by = add_to_date(
            getdate(ticket_creation), days=12, hours=18
        )  # 12 Days after ticket creation at 6:00 PM

        self.assertAlmostEqual(
            expected_response_by.timestamp(),
            ticket.response_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESPONSE,
        )
        self.assertAlmostEqual(
            expected_resolution_by.timestamp(),
            ticket.resolution_by.timestamp(),
            delta=1,
            msg=ERROR_MSG_RESOLUTION,
        )

    def test_response_resolution_friday_in_working_hours(self):
        mock_date = add_to_date(
            get_current_week_monday(hours=0), days=4, hours=17
        )  # Friday 5:00 PM
        ticket = make_ticket(
            priority="Urgent", service_level_agreement_creation=mock_date
        )
        expected_response_by = add_to_date(mock_date, minutes=30)  # 30 minutes later
        expected_resolution_by = add_to_date(
            getdate(mock_date), days=3, hours=11
        )  # Monday 11:00 AM, 1 hour from friday and 1 hour from monday

        self.assertEqual(expected_response_by, ticket.response_by)
        self.assertEqual(expected_resolution_by, ticket.resolution_by)

    def test_response_resolution_friday_after_working_hours(self):
        mock_date = add_to_date(
            get_current_week_monday(hours=0), days=4, hours=19
        )  # Friday 7:00 PM

        ticket = make_ticket(
            priority="High", service_level_agreement_creation=mock_date
        )

        expected_response_by = add_to_date(
            getdate(mock_date), days=3, hours=11
        )  # Monday 11:00 AM
        expected_resolution_by = add_to_date(
            getdate(mock_date), days=3, hours=14
        )  # Monday 2:00 PM

        self.assertEqual(expected_response_by, ticket.response_by)
        self.assertEqual(expected_resolution_by, ticket.resolution_by)

    def test_response_resolution_holiday(self):
        mock_date = add_to_date(
            get_current_week_monday(hours=0), days=3, hours=15
        )  # Thursday 3:00 PM
        holiday_date = getdate(mock_date)

        add_holiday(holiday_date, "Test Holiday")  # Thursday is set as a holiday
        add_holiday(
            add_to_date(holiday_date, days=1), "Test Holiday"
        )  # Friday is set as a holiday
        # Saturday and Sunday are already non-working days

        ticket = make_ticket(
            priority="Urgent", service_level_agreement_creation=mock_date
        )

        expected_response_by = add_to_date(
            getdate(mock_date), days=4, hours=10, minutes=30
        )  # Next week Monday at 10:30 AM
        expected_resolution_by = add_to_date(getdate(mock_date), days=4, hours=12)

        self.assertEqual(expected_response_by, ticket.response_by)
        self.assertEqual(expected_resolution_by, ticket.resolution_by)

    def test_response_resolution_with_holdtime(self):
        mock_date = add_to_date(get_current_week_monday(hours=0), days=3, hours=15)

        ticket = make_ticket(
            priority="Urgent", service_level_agreement_creation=mock_date
        )

        expected_response_by = add_to_date(mock_date, minutes=30)  # 30 minutes later
        expected_resolution_by = add_to_date(mock_date, hours=2)  # 2 hours later

        self.assertEqual(expected_response_by, ticket.response_by)
        self.assertEqual(expected_resolution_by, ticket.resolution_by)

        ticket.reload()
        ticket.status = "Replied"
        ticket.save()

        ticket.reload()
        ticket.total_hold_time = 3600  # 1 hour hold time
        ticket.save()

        ticket = ticket.reload()
        new_expected_resolution_by = add_to_date(expected_resolution_by, hours=1)

        self.assertEqual(new_expected_resolution_by, ticket.resolution_by)

        ticket.total_hold_time = 3601  # 1 hour + 1 second, hold time
        ticket.save()
        ticket = ticket.reload()

        new_expected_resolution_by = add_to_date(
            getdate(expected_resolution_by), days=1, hours=10, seconds=1
        )
        self.assertEqual(new_expected_resolution_by, ticket.resolution_by)

    def test_sla_status(self):
        ticket = make_ticket(
            priority="Urgent",
        )
        self.assertEqual(ticket.agreement_status, "First Response Due")

        ticket.reload()
        ticket.status = "Replied"
        ticket.save()
        self.assertEqual(ticket.agreement_status, "Paused")
        # First response fulfilled
        self.assertTrue(ticket.first_responded_on < ticket.response_by)

        ticket.reload()
        ticket.status = "Open"
        ticket.save()
        self.assertEqual(ticket.agreement_status, "Resolution Due")

        ticket.reload()
        ticket.status = "Resolved"
        ticket.save()
        self.assertEqual(ticket.agreement_status, "Fulfilled")

    def test_hold_time_resolution_time(self):
        # Keep the ticket in paused state for 30 minutes to test hold time, resolution_by should increase by 30 minutes
        ticket = None
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")
            self.assertEqual(ticket.agreement_status, "First Response Due")
            self.assertEqual(ticket.response_by, add_to_date(date, hours=1))
            self.assertEqual(ticket.resolution_by, add_to_date(date, hours=4))

        ticket.reload()
        with self.freeze_time(add_to_date(date, minutes=30)):
            ticket.status = "Replied"
            ticket.save()
            self.assertEqual(ticket.first_responded_on, get_datetime())
            self.assertEqual(ticket.agreement_status, "Paused")

        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=1)):
            ticket.status = "Open"
            ticket.save()
            ticket.reload()

            self.assertEqual(ticket.agreement_status, "Resolution Due")
            self.assertEqual(
                ticket.resolution_by, add_to_date(date, hours=4, minutes=30)
            )

        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=1, minutes=30)):
            ticket.status = "Resolved"
            ticket.save()
            ticket = ticket.reload()

            self.assertEqual(ticket.agreement_status, "Fulfilled")
            # Resolution time should be 1 hour more than the original resolution time
            self.assertEqual(ticket.resolution_time, 60 * 60)

    def test_hold_time_deducted_when_resolved_straight_from_paused(self):
        # Resolving out of a paused status closes the hold window in the same
        # save, so that window still has to come off the resolution time.
        ticket = None
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")

        ticket.reload()
        with self.freeze_time(add_to_date(date, minutes=30)):
            ticket.status = "Replied"
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Paused")

        # straight to Resolved, with no intermediate un-pause to bank the hold
        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=2, minutes=30)):
            ticket.status = "Resolved"
            ticket.save()
            ticket.reload()

            self.assertEqual(ticket.total_hold_time, 2 * 60 * 60)
            # 2h30m elapsed, 2h of it on hold, leaving the 30m before the pause
            self.assertEqual(ticket.resolution_time, 30 * 60)

    def test_resolved_time_is_held_when_reopened_straight_into_a_pause(self):
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")

        ticket.reload()
        resolved_at = add_to_date(date, minutes=30)
        with self.freeze_time(resolved_at):
            ticket.status = "Resolved"
            ticket.save()

        # an agent's follow-up reply: Resolved straight to a paused status
        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=2, minutes=30)):
            ticket.status = "Replied"
            ticket.save()
            self.assertEqual(get_datetime(ticket.on_hold_since), resolved_at)

        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=3, minutes=30)):
            ticket.status = "Open"
            ticket.save()
            # 2h resolved and 1h waiting on the customer
            self.assertEqual(ticket.total_hold_time, 3 * 60 * 60)

    def test_agreement_status_stays_paused_past_the_deadlines(self):
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        ticket.reload()
        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.status = "Replied"
            ticket.save()

        ticket.reload()
        with self.freeze_time(add_to_date(date, days=7)):
            ticket.subject = "Edited while on hold"
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Paused")

    def test_agreement_status_keeps_a_breach_from_before_the_hold(self):
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        ticket.reload()
        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.first_responded_on = get_datetime()
            ticket.save()

        # Urgent resolves in 2h, so the hold at 3h starts after the breach.
        ticket.reload()
        with self.freeze_time(add_to_date(date, hours=3)):
            ticket.status = "Replied"
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Failed")
            self.assertLess(ticket.first_responded_on, ticket.response_by)

    def test_resolution_time_kept_when_closed_ticket_set_back_to_resolved(self):
        # Moving between resolved statuses is not a reopen, so the time spent
        # resolved must not be counted as hold.
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")

        for minutes, status in ((60, "Resolved"), (90, "Closed"), (180, "Resolved")):
            ticket.reload()
            with self.freeze_time(add_to_date(date, minutes=minutes)):
                ticket.status = status
                ticket.save()

        ticket.reload()
        self.assertEqual(ticket.resolution_time, 60 * 60)
        self.assertFalse(ticket.total_hold_time)

    def test_hold_time_resolution_time_with_holiday(self):
        # create friday as holiday
        # create ticket on thursday 5:30 PM with high priority
        # change status to replied on 5:50 PM
        # change status to open on 12:30 PM on Monday
        # total_hold_time should be 1 hour 40 minutes
        # change status to resolved on 13:00 PM on Monday
        # resolution time should be 3 hours 30 minutes
        add_holiday(
            getdate(add_to_date(get_current_week_monday(), days=4)),
            "Test Holiday",
        )
        ticket = None
        date = add_to_date(
            get_current_week_monday(hours=0), days=3, hours=17, minutes=30
        )
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")
            ticket.reload()

        with self.freeze_time(add_to_date(date, minutes=20)):
            ticket.status = "Replied"
            ticket.save()
            self.assertEqual(ticket.first_responded_on, get_datetime())
            self.assertEqual(ticket.agreement_status, "Paused")

        ticket.reload()
        next_monday_date = add_to_date(
            get_current_week_monday(hours=0), days=7, hours=12, minutes=30
        )
        with self.freeze_time(next_monday_date):
            ticket.status = "Open"
            ticket.save()
            ticket = ticket.reload()

            self.assertEqual(ticket.agreement_status, "Resolution Due")
            # total hold time should be 10 minutes from 5:50 PM to 6:00 PM on Thursday
            #  + 10 to 12:30 pm on monday
            expected_hold_time = 10 * 60 + 150 * 60
            self.assertEqual(ticket.total_hold_time, expected_hold_time)

        ticket.reload()
        with self.freeze_time(add_to_date(next_monday_date, minutes=30)):
            ticket.status = "Resolved"
            ticket.save()
            ticket = ticket.reload()

            self.assertEqual(ticket.agreement_status, "Fulfilled")
            # Resolution time should be 1 hour more than the original resolution time
            expected_total_time_to_resolve = (60 * 60 * 3) + 30 * 60
            expected_resolution_time = (
                expected_total_time_to_resolve - ticket.total_hold_time
            )
            self.assertEqual(
                ticket.resolution_time, expected_resolution_time
            )  # 3 hours 30 minutes

    def test_default_status(self):
        # create a new status
        # go to hd settings and set it as default
        # create a new ticket, it should have the new status as default
        ticket = make_ticket()
        self.assertNotEqual(ticket.status, "New")

        status = make_status(name="New")
        frappe.db.set_single_value("HD Settings", "default_ticket_status", status.name)
        ticket2 = make_ticket()
        self.assertEqual(ticket2.status, status.name)

        ticket2.reload()
        ticket2.status = "Replied"
        ticket2.save()
        self.assertEqual(ticket2.status, "Replied")

        ticket2.reload()

        ticket2.create_communication_via_contact("Testing reply")
        ticket2.reload()
        # reopen the ticket

        # status remains default one unless agent replies
        self.assertEqual(ticket2.status, "New")

    def test_hold_time_resolution_time_with_holiday_with_custom_status(self):
        """
        same test case as test_hold_time_resolution_time_with_holiday
        but with custom statuses

        """
        add_holiday(
            getdate(add_to_date(get_current_week_monday(), days=4)),
            "Test Holiday",
        )
        paused_status = make_status(name="On Hold", category="Paused")
        resolved_status = make_status(name="Completed", category="Resolved")
        ticket = None
        date = add_to_date(
            get_current_week_monday(hours=0), days=3, hours=17, minutes=30
        )
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")
            ticket.reload()

        with self.freeze_time(add_to_date(date, minutes=20)):
            ticket.status = paused_status.name
            ticket.save()
            self.assertEqual(ticket.first_responded_on, get_datetime())
            self.assertEqual(ticket.agreement_status, "Paused")

        ticket.reload()

        next_monday_date = add_to_date(
            get_current_week_monday(hours=0), days=7, hours=12, minutes=30
        )
        with self.freeze_time(next_monday_date):
            ticket.status = "Open"
            ticket.save()
            ticket = ticket.reload()

            self.assertEqual(ticket.agreement_status, "Resolution Due")
            # total hold time should be 10 minutes from 5:50 PM to 6:00 PM on Thursday
            #  + 10 to 12:30 pm on monday
            expected_hold_time = 10 * 60 + 150 * 60
            self.assertEqual(ticket.total_hold_time, expected_hold_time)

        ticket.reload()

        with self.freeze_time(add_to_date(next_monday_date, minutes=30)):
            ticket.status = resolved_status.name
            ticket.save()
            ticket = ticket.reload()

            self.assertEqual(ticket.agreement_status, "Fulfilled")
            # Resolution time should be 1 hour more than the original resolution time
            expected_total_time_to_resolve = (60 * 60 * 3) + 30 * 60
            expected_resolution_time = (
                expected_total_time_to_resolve - ticket.total_hold_time
            )
            self.assertEqual(ticket.resolution_time, expected_resolution_time)

    def test_resolve_closed_resolution_time(self):
        """
        Ticket resolution time should not change if ticket goes from resolved to closed
        """
        date = get_current_week_monday(hours=12)
        with self.freeze_time(date):
            ticket = make_ticket(priority="High")

        ticket.reload()
        with self.freeze_time(add_to_date(date, minutes=30)):
            ticket.status = "Resolved"
            ticket.save()
            self.assertEqual(ticket.resolution_time, 30 * 60)

        ticket.reload()
        with self.freeze_time(add_to_date(date, days=1)):
            ticket.status = "Closed"
            ticket.save()
            self.assertEqual(ticket.resolution_time, 30 * 60)

    def test_ticket_merge(self):
        ticket1 = make_ticket(description="Test Desc 1")
        add_comment(ticket1.name, "First comment on ticket 1")

        ticket2 = make_ticket(description="Test Desc 2")
        add_comment(ticket2.name, "First comment on ticket 2")

        merge_ticket(source=ticket1.name, target=ticket2.name)
        with self.assertRaises(frappe.ValidationError):
            merge_ticket(source=ticket1.name, target=ticket2.name)
        ticket1.reload()
        self.assertEqual(ticket1.status, "Closed")
        self.assertTrue(ticket1.is_merged)
        self.assertEqual(ticket1.merged_with, ticket2.name)

        ticket2.reload()
        comments = frappe.get_all(
            "Comment",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": ticket2.name,
                "comment_type": "Comment",
            },
            fields=["content", "name"],
        )
        self.assertEqual(
            len(comments), 3
        )  # 2 original comments + 1 merge comment (Ticket 1 merged into Ticket 2)

    def test_merge_and_split_notices_do_not_move_the_ticket_status(self):
        source = make_ticket(description="Merged away")
        target = make_ticket(description="Merge target")
        original = make_ticket(description="Split from")
        original.reply_via_agent(message="Reply to split at")
        original.reload()
        original.status = "Resolved"
        original.save()

        with change_settings(
            "HD Settings", {"auto_update_status": 1, "update_status_to": "Replied"}
        ):
            merge_ticket(source=source.name, target=target.name)
            split_ticket(
                subject="Split away",
                communication_id=sent_replies(original.name)[0].name,
            )

        self.assertEqual(
            frappe.db.get_value("HD Ticket", source.name, "status"), "Closed"
        )
        self.assertEqual(
            frappe.db.get_value("HD Ticket", original.name, "status"), "Resolved"
        )
        self.assertTrue(sent_replies(source.name), "the merge notice is still posted")
        self.assertTrue(sent_replies(original.name), "the split notice is still posted")

    def test_agent_merge_moves_emails_and_every_attachment(self):
        source = make_ticket(description="Agent merge source")
        target = make_ticket(description="Agent merge target")
        for index in range(2):
            frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": f"merge-{index}.txt",
                    "content": f"attachment {index}",
                    "attached_to_doctype": "HD Ticket",
                    "attached_to_name": source.name,
                }
            ).insert(ignore_permissions=True)

        frappe.set_user(make_agent("merge-agent@example.com"))
        try:
            merge_ticket(source=source.name, target=target.name)
        finally:
            frappe.set_user("Administrator")

        contents = frappe.get_list(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": target.name},
            pluck="content",
        )
        self.assertTrue(any("Agent merge source" in c for c in contents))
        files = frappe.get_list(
            "File",
            filters={
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": target.name,
            },
            pluck="file_name",
        )
        self.assertTrue({"merge-0.txt", "merge-1.txt"} <= set(files))

    def test_reply_to_merged_ticket_redirects_to_target(self):
        source = make_ticket(description="Merged source")
        target = make_ticket(description="Merge target")

        merge_ticket(source=source.name, target=target.name)
        source.reload()
        self.assertTrue(source.is_merged)
        self.assertEqual(source.status, "Closed")

        # An incoming reply lands on the merged source ticket.
        communication = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Received",
                "subject": f"Re: {source.subject}",
                "content": "Customer reply to merged ticket",
                "reference_doctype": "HD Ticket",
                "reference_name": source.name,
            }
        ).insert(ignore_permissions=True)

        # The merged source must stay closed and merged.
        source.reload()
        self.assertEqual(source.status, "Closed")
        self.assertTrue(source.is_merged)

        # The communication is redirected to the target ticket.
        self.assertEqual(
            frappe.db.get_value("Communication", communication.name, "reference_name"),
            target.name,
        )

    def test_merge_cycle_does_not_resolve_target(self):
        # A corrupt cycle (A merged into B, B merged back into A) must not redirect a reply
        # onto another merged ticket, which would recurse until the request fails.
        ticket_a = make_ticket(description="Cycle A")
        ticket_b = make_ticket(description="Cycle B")

        merge_ticket(source=ticket_a.name, target=ticket_b.name)
        ticket_b.reload()
        ticket_b.db_set("is_merged", 1)
        ticket_b.db_set("merged_with", ticket_a.name)

        ticket_a.reload()
        self.assertIsNone(ticket_a.get_merge_target())

    def test_reply_on_unresolvable_merge_is_not_dropped(self):
        # No safe merge target (corrupt cycle): the reply must be handled here, not dropped.
        ticket_a = make_ticket(description="Cycle A")
        ticket_b = make_ticket(description="Cycle B")

        merge_ticket(source=ticket_a.name, target=ticket_b.name)
        ticket_b.reload()
        ticket_b.db_set("is_merged", 1)
        ticket_b.db_set("merged_with", ticket_a.name)

        communication = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Received",
                "subject": f"Re: {ticket_a.subject}",
                "content": "Customer reply on cyclic merge",
                "reference_doctype": "HD Ticket",
                "reference_name": ticket_a.name,
            }
        ).insert(ignore_permissions=True)

        # The reply stays on this ticket (not redirected) and is handled here.
        self.assertEqual(
            frappe.db.get_value("Communication", communication.name, "reference_name"),
            ticket_a.name,
        )
        ticket_a.reload()
        self.assertIsNotNone(ticket_a.last_customer_response)

    def test_ticket_split(self):
        ticket1 = make_ticket(description="Test Desc for split")
        ticket1.db_set({"entry_point": "External", "utm_source": "frappe-cloud"})

        ticket1.reply_via_agent(message="Test reply to split")
        communcation_name = frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": ticket1.name,
            },
            pluck="name",
        )[0]
        self.assertTrue(communcation_name)

        ticket2: str = split_ticket(
            subject="Split Ticket", communication_id=communcation_name
        )
        ticket2_doc = frappe.get_doc("HD Ticket", ticket2)
        self.assertTrue(ticket2_doc)
        self.assertEqual(ticket2_doc.subject, "Split Ticket")
        self.assertFalse(ticket2_doc.entry_point or ticket2_doc.utm_source)
        self.assertTrue(
            frappe.get_value("Communication", communcation_name, "reference_name"),
            ticket2_doc.name,
        )

    def test_split_ticket_starts_its_own_sla_clock(self):
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            original = make_ticket(description="Old request", priority="High")
            original.reply_via_agent(message="Reply to split at")
        # an original that failed its SLA and no longer has one attached
        original.db_set(
            {
                "sla": None,
                "agreement_status": "Failed",
                "first_response_failed_by": 3600,
                "resolution_failed_by": 3600,
            }
        )

        split_at = add_to_date(raised_at, days=3)
        with self.freeze_time(split_at):
            new_ticket = frappe.get_doc(
                "HD Ticket",
                split_ticket(
                    subject="New request",
                    communication_id=sent_replies(original.name)[0].name,
                ),
            )

        self.assertTrue(new_ticket.sla)
        self.assertEqual(
            get_datetime(new_ticket.service_level_agreement_creation), split_at
        )
        self.assertEqual(new_ticket.agreement_status, "First Response Due")
        self.assertFalse(new_ticket.first_response_failed_by)
        self.assertFalse(new_ticket.resolution_failed_by)

    def test_split_needs_write_on_the_ticket(self):
        make_team("Split Team A", members=[get_user_by_email(agent)])
        make_team("Split Team B", members=[get_user_by_email(agent2)])
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)
        self.addCleanup(
            frappe.db.set_single_value,
            "HD Settings",
            "restrict_tickets_by_agent_group",
            0,
        )

        ticket = make_ticket(agent_group="Split Team B", raised_by=non_agent)
        ticket.reply_via_agent(message="Reply to split")
        email = get_latest_ticket_communication(ticket.name).name

        frappe.set_user(get_user_by_email(agent))
        with self.assertRaises(frappe.PermissionError):
            split_ticket(subject="Split", communication_id=email)
        frappe.set_user("Administrator")

        self.assertEqual(
            frappe.db.get_value("Communication", email, "reference_name"), ticket.name
        )
        self.assertFalse(
            frappe.db.exists("HD Ticket", {"ticket_split_from": ticket.name})
        )

        frappe.set_user(get_user_by_email(agent2))
        new_ticket = split_ticket(subject="Split", communication_id=email)
        frappe.set_user("Administrator")
        self.assertEqual(
            frappe.db.get_value("Communication", email, "reference_name"), new_ticket
        )

    def test_split_rejects_an_email_outside_tickets(self):
        ticket = make_ticket()
        # another doctype's record that happens to share the ticket's name
        email = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "subject": "Not a ticket",
                "content": "Not a ticket",
            }
        ).insert(ignore_permissions=True)
        email.db_set({"reference_doctype": "Contact", "reference_name": ticket.name})

        frappe.set_user(get_user_by_email(agent))
        with self.assertRaises(frappe.DoesNotExistError):
            split_ticket(subject="Split", communication_id=email.name)
        with self.assertRaises(frappe.DoesNotExistError):
            split_ticket(subject="Split", communication_id="no-such-email")
        frappe.set_user("Administrator")
        self.assertFalse(
            frappe.db.exists("HD Ticket", {"ticket_split_from": ticket.name})
        )

    def test_parse_content_embeds_site_files_only(self):
        """
        Site file images must swap src for embed (so the framework inlines them
        as cid attachments), while external and data URIs keep their src.
        """
        ticket = make_ticket()

        parsed = ticket.parse_content('<img src="/private/files/shot.png">')
        self.assertIn('embed="/private/files/shot.png"', parsed)
        self.assertNotIn("src=", parsed)

        parsed = ticket.parse_content('<img src="/files/public.png">')
        self.assertIn('embed="/files/public.png"', parsed)
        self.assertNotIn("src=", parsed)

        external = '<img src="https://example.com/logo.png"/>'
        self.assertEqual(ticket.parse_content(external), external)

        data_uri = '<img src="data:image/png;base64,AAA"/>'
        self.assertEqual(ticket.parse_content(data_uri), data_uri)

        self.assertEqual(ticket.parse_content(""), "")

    def test_ticket_inside_working_hours(self):
        inside_working_hour = get_current_week_monday(hours=14)
        with self.freeze_time(inside_working_hour):
            ticket = make_ticket(priority="High")
            self.assertFalse(ticket.raised_outside_working_hours)

    def test_ticket_inside_working_hours_currently_outside(self):
        inside_working_hour = get_current_week_monday(hours=14)
        with self.freeze_time(inside_working_hour):
            # Ticket created inside working hours
            ticket = make_ticket(priority="High")
            self.assertFalse(ticket.raised_outside_working_hours)
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertFalse(banner_shown)

        ticket.reload()
        with self.freeze_time(get_current_week_monday(hours=20)):
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertFalse(banner_shown)

    def test_ticket_outside_working_hours(self):
        outside_working_hour = get_current_week_monday(hours=8)
        with self.freeze_time(outside_working_hour):
            ticket = make_ticket(priority="High")
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertTrue(ticket.raised_outside_working_hours)
            self.assertTrue(banner_shown)

    def test_ticket_outside_working_hours_currently_in_working_hour(self):
        outside_working_hours = get_current_week_monday(hours=8)
        with self.freeze_time(outside_working_hours):
            ticket = make_ticket(priority="High")
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertTrue(ticket.raised_outside_working_hours)
            self.assertTrue(banner_shown)

        ticket.reload()
        newtime = add_to_date(get_current_week_monday(hours=14), days=1)
        with self.freeze_time(newtime):
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertFalse(banner_shown)
            self.assertTrue(ticket.raised_outside_working_hours)

    def test_ticket_outside_working_hours_weekend(self):
        weekend = add_to_date(get_current_week_monday(), days=5, hours=14)
        with self.freeze_time(weekend):
            ticket = make_ticket(priority="High")
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertTrue(ticket.raised_outside_working_hours)
            self.assertTrue(banner_shown)

    def test_ticket_outside_working_hours_agent_replied(self):
        outside_working_hour = get_current_week_monday(hours=8)
        with self.freeze_time(outside_working_hour):
            ticket = make_ticket(priority="High")
            ticket.reply_via_agent(message="Test reply to split")
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertTrue(ticket.raised_outside_working_hours)
            self.assertFalse(banner_shown)

    def test_if_banner_not_shown_after_next_working_day(self):
        outside_working_hour_day_1 = get_current_week_monday(hours=20)
        with self.freeze_time(outside_working_hour_day_1):
            ticket = make_ticket(priority="low")

        ticket.reload()
        next_working_day = add_to_date(get_current_week_monday(hours=20), days=1)
        with self.freeze_time(next_working_day):
            banner_shown = is_outside_hours_banner_shown(ticket.name)
            self.assertFalse(banner_shown)

    def test_ticket_outside_working_hours_next_day_holiday(self):
        tuesday = add_to_date(get_current_week_monday(), days=1)
        add_holiday(getdate(tuesday), "Test Holiday")
        self.addCleanup(remove_holidays)

        with self.freeze_time(get_current_week_monday(hours=20)):
            ticket = make_ticket(priority="High")
            self.assertTrue(ticket.raised_outside_working_hours)

        ticket.reload()
        with self.freeze_time(add_to_date(get_current_week_monday(hours=14), days=1)):
            # Tuesday is a holiday, so the banner stays up
            self.assertTrue(is_outside_hours_banner_shown(ticket.name))

        with self.freeze_time(add_to_date(get_current_week_monday(hours=14), days=2)):
            # Wednesday is the next working day
            self.assertFalse(is_outside_hours_banner_shown(ticket.name))

    def test_ticket_raised_on_holiday(self):
        tuesday_afternoon = add_to_date(get_current_week_monday(hours=14), days=1)
        add_holiday(getdate(tuesday_afternoon), "Test Holiday")
        self.addCleanup(remove_holidays)

        with self.freeze_time(tuesday_afternoon):
            ticket = make_ticket(priority="High")
            self.assertTrue(ticket.raised_outside_working_hours)
            self.assertTrue(is_outside_hours_banner_shown(ticket.name))

    def test_contact_ticket_visibility(self):
        """
        Test case to validate that contact can only see the tickets raised by them only.
        If part of any org still should only see the tickets raised by them and not the tickets raised by other contacts of the same org. It should also set the customer of the ticket as the org to which contact belongs to.
        """
        user_contact = create_contact("Test C1", CONTACTS[0])
        user = user_contact.get("user", "")
        frappe.set_user(user)
        tickets = frappe.get_list("HD Ticket", filters={"owner": user}, pluck="name")
        self.assertEqual(len(tickets), 0)

        make_ticket()
        tickets = frappe.get_list("HD Ticket", filters={"owner": user}, pluck="name")
        self.assertEqual(len(tickets), 1)

    def test_customer_keeps_tickets_raised_from_an_old_email(self):
        # the case this guards: a Frappe 17 user, whose ID is not an address,
        # also when another app keeps email as the user ID in tests
        old_email = unique_email("customer")
        new_user = frappe.get_doc(
            doctype="User", email=old_email, first_name="New", send_welcome_email=0
        )
        new_user.flags.random_id = True
        new_user.insert()
        user = create_contact("New", old_email)["user"]
        self.assertNotEqual(user, old_email)
        old_ticket = make_ticket(raised_by=old_email)
        new_email = unique_email("customer-new")
        frappe.db.set_value("User", user, "email", new_email)
        new_ticket = make_ticket(raised_by=new_email)

        frappe.set_user(user)
        self.assertTrue(has_permission(old_ticket))
        self.assertEqual(
            set(frappe.get_list("HD Ticket", pluck="name")),
            {old_ticket.name, new_ticket.name},
        )

    def test_old_user_keeps_tickets_raised_from_an_old_email(self):
        # before Frappe 17 the ID was the address, and a mailed ticket's contact
        # may never have been linked to the user
        old_email = unique_email("customer-old")
        user = frappe.get_doc(
            doctype="User", email=old_email, first_name="Old", send_welcome_email=0
        )
        user.flags.email_as_id = True
        user.insert()
        user.add_roles("HD Customer")
        self.assertEqual(user.name, old_email)
        ticket = make_ticket(raised_by=old_email)
        ticket.db_set("contact", None)
        frappe.db.set_value("User", user.name, "email", unique_email("customer-new"))

        frappe.set_user(user.name)
        self.assertTrue(has_permission(ticket))
        self.assertEqual(frappe.get_list("HD Ticket", pluck="name"), [ticket.name])

    def test_ticket_visibility_within_customer(self):
        """
        Test case to validate ticket visibility for contacts linked with same customer
        Checks:
            - Contact linked with same customer should be able to raise ticket for that customer
            - Contact should only see the tickets raised by them if they are not HD Customer Manager
            - If contact is made manager, they should see all the tickets of the customer
        """
        user_contact1 = create_contact("Test C1", CONTACTS[0])
        user_contact2 = create_contact("Test C2", CONTACTS[1])
        contacts = [
            {"contact_name": user_contact1.get("contact")},
            {"contact_name": user_contact2.get("contact")},
        ]
        customer = create_customer(CUSTOMERS[0], contacts)

        frappe.set_user(user_contact1.get("user"))
        ticket1 = make_ticket()

        frappe.set_user(user_contact2.get("user"))
        ticket2 = make_ticket()

        frappe.set_user(user_contact1.get("user"))
        ticket3 = make_ticket()
        user1_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])

        self.assertEqual(
            set([ticket["name"] for ticket in user1_tickets]),
            set([ticket1.name, ticket3.name]),
        )
        for ticket in user1_tickets:
            self.assertEqual(
                ticket["customer"],
                customer.name,
                "Customer should be set as {0}, but got {1}".format(
                    customer.name, ticket["customer"]
                ),
            )

        frappe.set_user(user_contact2.get("user", ""))
        user2_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user2_tickets),
            set([ticket2.name]),
            "User should only see the tickets raised by them if they are not HD Customer Manager",
        )

        frappe.set_user("Administrator")
        customer.reload()
        update_role_in_customer(
            customer, user_contact2.get("contact"), "HD Customer Manager", True
        )

        frappe.set_user(user_contact2.get("user", ""))
        user2_manager_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user2_manager_tickets),
            set([ticket1.name, ticket2.name, ticket3.name]),
            "Manager should see all the tickets of the customer",
        )

    def test_contact_ticket_visibility_in_multiple_org(self):
        """
        Test case to validate ticket visibility for contacts linked with multiple customers
        Checks:
            - Contact linked with multiple customers should be able to raise ticket for both customers
            - Contact should only see the tickets raised by them even if they are linked with multiple customers
            - If contact is made manager in one org, they should only see the tickets of that org where they are manager and the tickets raised by them in other org, but not the tickets of other org where they are not manager
            - Customer of the ticket should be set as the org for which ticket is raised, even if contact is linked with multiple orgs
        """
        user_contact1 = create_contact("Test C1", CONTACTS[0])
        user_contact2 = create_contact("Test C2", CONTACTS[1])
        user_contact3 = create_contact("Test C3", CONTACTS[2])
        contacts_org1 = [
            {"contact_name": user_contact1.get("contact")},
            {"contact_name": user_contact2.get("contact")},
        ]
        contacts_org2 = [
            {"contact_name": user_contact2.get("contact")},
            {"contact_name": user_contact3.get("contact")},
        ]
        customer1 = create_customer(CUSTOMERS[0], contacts_org1)
        customer2 = create_customer(CUSTOMERS[1], contacts_org2)

        frappe.set_user(user_contact1.get("user"))
        contact1_ticket1 = make_ticket()
        self.assertEqual(contact1_ticket1.customer, customer1.name)

        frappe.set_user(user_contact2.get("user"))
        contact2_ticket1 = make_ticket(save=False, source="Portal")
        self.assertRaises(frappe.ValidationError, contact2_ticket1.save)  # throws error
        # adds customer explicitly and saves
        contact2_ticket1.customer = customer1.name
        contact2_ticket1.save()
        self.assertEqual(contact2_ticket1.customer, customer1.name)

        contact2_ticket2 = make_ticket(customer=customer2.name)
        self.assertEqual(contact2_ticket2.customer, customer2.name)

        user2_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])
        self.assertEqual(
            set([ticket["name"] for ticket in user2_tickets]),
            set([contact2_ticket1.name, contact2_ticket2.name]),
            "User should only see the tickets raised by them",
        )

        frappe.set_user(user_contact1.get("user", ""))
        user1_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])
        self.assertEqual(
            set([ticket["name"] for ticket in user1_tickets]),
            set([contact1_ticket1.name]),
            "User should only see the tickets raised by them",
        )
        for ticket in user1_tickets:
            self.assertEqual(
                ticket["customer"],
                customer1.name,
                "Customer should be set as {0}, but got {1}".format(
                    customer1.name, ticket["customer"]
                ),
            )

        frappe.set_user(user_contact3.get("user", ""))
        contact3_ticket1 = make_ticket()
        self.assertEqual(contact3_ticket1.customer, customer2.name)
        contact3_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])
        self.assertEqual(
            set([ticket["name"] for ticket in contact3_tickets]),
            set([contact3_ticket1.name]),
            "User should only see the tickets raised by them",
        )

        update_role_in_customer(
            customer1, user_contact1.get("contact"), "HD Customer Manager", True
        )
        frappe.set_user(user_contact1.get("user", ""))
        user1_manager_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user1_manager_tickets),
            set([contact1_ticket1.name, contact2_ticket1.name]),
            "Manager should see all the tickets of the customer",
        )
        frappe.set_user(user_contact2.get("user", ""))
        user2_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user2_tickets),
            set(
                [
                    contact2_ticket1.name,
                    contact2_ticket2.name,
                ]
            ),
            "User should only see the tickets raised by them",
        )

        update_role_in_customer(
            customer2, user_contact2.get("contact"), "HD Customer Manager", True
        )

        frappe.set_user(user_contact2.get("user", ""))
        user2_manager_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user2_manager_tickets),
            set(
                [
                    contact2_ticket1.name,
                    contact2_ticket2.name,
                    contact3_ticket1.name,
                ]
            ),
            "Manager should see all the tickets of the customer where they are manager and also the tickets raised by them",
        )

        frappe.set_user(user_contact1.get("user", ""))
        user1_manager_tickets = frappe.get_list("HD Ticket", pluck="name")
        self.assertEqual(
            set(user1_manager_tickets),
            set([contact1_ticket1.name, contact2_ticket1.name]),
            "Manager should see all the tickets of the customer where they are manager and also the tickets raised by them",
        )

        frappe.set_user("Administrator")
        user_contact4 = create_contact("Test C4", CONTACTS[3])
        add_contact_in_customer(customer1, user_contact4.get("contact"), True, True)
        update_role_in_customer(
            customer1, user_contact1.get("contact"), "HD Customer", False
        )

        frappe.set_user(user_contact1.get("user", ""))
        user1_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])
        self.assertEqual(
            set([ticket["name"] for ticket in user1_tickets]),
            set([contact1_ticket1.name]),
            "User should only see the tickets raised by them",
        )
        for ticket in user1_tickets:
            self.assertEqual(
                ticket["customer"],
                customer1.name,
                "Customer should be set as {0}, but got {1}".format(
                    customer1.name, ticket["customer"]
                ),
            )

        frappe.set_user(user_contact4.get("user", ""))
        user4_tickets = frappe.get_list("HD Ticket", fields=["name", "customer"])
        self.assertEqual(
            set([ticket["name"] for ticket in user4_tickets]),
            set([contact1_ticket1.name, contact2_ticket1.name]),
            "User should see all the tickets of the customer where they are added as contact",
        )
        for ticket in user4_tickets:
            self.assertEqual(
                ticket["customer"],
                customer1.name,
                "Customer should be set as {0}, but got {1}".format(
                    customer1.name, ticket["customer"]
                ),
            )

    def test_contact_invalid_customer_ticket(self):
        # a contact should not be able to raise ticket for a customer they are not part of
        user_contact1 = create_contact("Test C1", CONTACTS[0])
        customer1 = create_customer(
            CUSTOMERS[0], [{"contact_name": user_contact1.get("contact")}]
        )
        customer2 = create_customer(CUSTOMERS[1], [])
        frappe.set_user(user_contact1.get("user"))
        contact1_ticket1 = make_ticket(customer=customer1.name)
        self.assertEqual(contact1_ticket1.customer, customer1.name)
        contact1_ticket2 = make_ticket(customer=customer2.name, save=False)
        self.assertRaises(frappe.ValidationError, contact1_ticket2.save)

    def test_get_one_says_whether_an_agent_replied(self):
        ticket = make_ticket()
        self.assertFalse(get_one(ticket.name)["has_agent_replied"])

        ticket.reply_via_agent(message="Test reply")

        self.assertTrue(get_one(ticket.name)["has_agent_replied"])

    def make_file(self, file_name: str, content: str):
        return frappe.get_doc(
            {"doctype": "File", "file_name": file_name, "content": content}
        ).insert()

    def get_file_names(self, doctype: str, name: str) -> list[str]:
        return frappe.get_all(
            "File",
            filters={"attached_to_doctype": doctype, "attached_to_name": name},
            pluck="file_name",
        )

    def test_a_reply_keeps_the_name_of_a_file_identical_to_an_older_one(self):
        content = frappe.generate_hash()
        older = self.make_file(f"scan-{content}.txt", content)
        file = self.make_file(f"contract-{content}.txt", content)
        self.assertEqual(file.file_url, older.file_url)
        source, target = make_ticket(), make_ticket()

        with patch("frappe.sendmail") as sendmail:
            reply = source.reply_via_agent(message="Signed", attachments=[file.name])
        merge_ticket(source=source.name, target=target.name)

        self.assertEqual(self.get_file_names("Communication", reply), [file.file_name])
        self.assertIn(file.file_name, self.get_file_names("HD Ticket", source.name))
        self.assertEqual(sendmail.call_args.kwargs["attachments"], [{"fid": file.name}])
        merged_replies = frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": target.name,
                "content": ["like", "%Signed%"],
            },
            pluck="name",
        )
        self.assertEqual(len(merged_replies), 1)
        self.assertEqual(
            self.get_file_names("Communication", merged_replies[0]), [file.file_name]
        )

    def test_reply_via_agent_without_recipients_goes_to_the_customer(self):
        ticket = make_ticket(raised_by="customer@test.com")
        ticket.reply_via_agent(message="Test reply")
        communication = get_latest_ticket_communication(ticket.name)
        self.assertEqual(communication.recipients, "customer@test.com")

    def test_reply_via_agent_with_only_cc_leaves_out_the_customer(self):
        ticket = make_ticket()
        ticket.reply_via_agent(message="Test reply", cc="cc_only@test.com")
        communication = get_latest_ticket_communication(ticket.name)
        self.assertFalse(communication.recipients)

    def test_reply_via_agent_with_only_cc(self):
        """
        reply_via_agent should succeed when only cc is provided and to is empty/None
        """
        ticket = make_ticket()
        cc_recipient = "cc_only@test.com"
        ticket.reply_via_agent(message="Test reply", cc=cc_recipient)
        communication_doc = get_latest_ticket_communication(ticket.name)
        if hasattr(communication_doc, "to") and communication_doc.to:
            self.assertFalse(communication_doc.to)
        if hasattr(communication_doc, "cc") and communication_doc.cc:
            self.assertEqual(communication_doc.cc, cc_recipient)
        if hasattr(communication_doc, "bcc") and communication_doc.bcc:
            self.assertFalse(communication_doc.bcc)

    def test_reply_via_agent_with_only_bcc(self):
        """
        reply_via_agent should succeed when only bcc is provided and to is empty/None
        """
        ticket = make_ticket()
        bcc_recipient = "bcc_only@test.com"
        ticket.reply_via_agent(message="Test reply", bcc=bcc_recipient)
        communication_doc = get_latest_ticket_communication(ticket.name)
        if hasattr(communication_doc, "to") and communication_doc.to:
            self.assertFalse(communication_doc.to)
        if hasattr(communication_doc, "cc") and communication_doc.cc:
            self.assertFalse(communication_doc.cc)
        if hasattr(communication_doc, "bcc") and communication_doc.bcc:
            self.assertEqual(communication_doc.bcc, bcc_recipient)

    def test_reply_via_agent_with_cc_and_bcc_no_to(self):
        """
        reply_via_agent should succeed when both cc and bcc are provided but to is empty
        """
        ticket = make_ticket()
        cc_recipient = "cc_combo@test.com"
        bcc_recipient = "bcc_combo@test.com"
        ticket.reply_via_agent(message="Test reply", cc=cc_recipient, bcc=bcc_recipient)
        comm = get_latest_ticket_communication(ticket.name)
        communication_doc = get_latest_ticket_communication(ticket.name)
        if hasattr(communication_doc, "to") and communication_doc.to:
            self.assertFalse(communication_doc.to)
        if hasattr(communication_doc, "cc") and communication_doc.cc:
            self.assertEqual(communication_doc.cc, cc_recipient)
        if hasattr(communication_doc, "bcc") and communication_doc.bcc:
            self.assertEqual(communication_doc.bcc, bcc_recipient)

    def test_agent_reply_stores_unique_message_id_and_threads_onto_previous(self):
        """Without this, every agent reply arrives as a new thread."""
        ticket = make_ticket()

        ticket.reply_via_agent(message="First reply", to="customer@test.com")
        first = get_latest_ticket_communication(ticket.name)

        ticket.reload()
        ticket.reply_via_agent(message="Second reply", to="customer@test.com")
        second = get_latest_ticket_communication(ticket.name)

        self.assertTrue(first.message_id, "reply must store its own id")
        self.assertTrue(second.message_id, "reply must store its own id")
        self.assertNotEqual(
            first.message_id, second.message_id, "ids must not be reused"
        )
        self.assertEqual(
            second.in_reply_to, first.name, "second reply follows the first"
        )

    def test_agent_reply_sends_the_message_id_it_stored(self):
        """If we store an id but send a different one, the customer never has the id
        the next reply points at."""
        email_account = frappe.get_doc(
            {
                "doctype": "Email Account",
                "email_account_name": "Threading Test",
                "email_id": "threading-test@example.com",
                "enable_outgoing": 1,
                "smtp_server": "smtp.example.com",
            }
        ).insert(ignore_if_duplicate=True)

        reply_email_enabled = frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_via_agent"
        )
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        try:
            ticket = make_ticket()
            with patch("frappe.sendmail") as sendmail:
                ticket.reply_via_agent(
                    message="Reply",
                    to="customer@test.com",
                    from_email={
                        "email_account": email_account.name,
                        "email_id": email_account.email_id,
                    },
                )
        finally:
            # rollback is per test class, so restore or later tests inherit this
            frappe.db.set_single_value(
                "HD Settings", "enable_reply_email_via_agent", reply_email_enabled
            )

        communication = get_latest_ticket_communication(ticket.name)
        self.assertTrue(sendmail.called, "reply should have been emailed")
        self.assertEqual(
            sendmail.call_args.kwargs.get("message_id"),
            communication.message_id,
            "wire Message-Id must match the one stored on the Communication",
        )

    def test_portal_reply_does_not_break_agent_reply_threading(self):
        """A portal reply sent no email, so replies after it must skip past it."""
        ticket = make_ticket()

        ticket.reply_via_agent(message="First reply", to="customer@test.com")
        first = get_latest_ticket_communication(ticket.name)

        # each of these is its own request in production; replying updates the ticket row
        ticket.reload()
        ticket.create_communication_via_contact(message="Customer portal reply")
        portal = get_latest_ticket_communication(ticket.name)
        self.assertFalse(portal.message_id, "portal replies store no id")

        ticket.reload()
        ticket.reply_via_agent(message="Second reply", to="customer@test.com")
        second = get_latest_ticket_communication(ticket.name)

        self.assertEqual(
            second.in_reply_to, first.name, "follows the last emailed reply"
        )

    def test_agent_replies_thread_on_a_ticket_created_by_email(self):
        """A ticket raised by email: the first reply answers the customer's mail,
        and later replies follow the reply before them."""
        ticket = make_ticket()
        customer_email = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Received",
                "reference_doctype": "HD Ticket",
                "reference_name": ticket.name,
                "subject": f"Re: {ticket.subject}",
                # frappe stores incoming ids without the angle brackets
                "message_id": "customer-mail-1@example.com",
                "content": "my printer is broken",
            }
        ).insert(ignore_permissions=True)

        ticket.reload()
        ticket.reply_via_agent(message="First reply", to="customer@test.com")
        first = get_latest_ticket_communication(ticket.name)

        ticket.reload()
        ticket.reply_via_agent(message="Second reply", to="customer@test.com")
        second = get_latest_ticket_communication(ticket.name)

        self.assertEqual(
            first.in_reply_to, customer_email.name, "first reply answers the customer"
        )
        self.assertEqual(
            second.in_reply_to, first.name, "second reply follows the first"
        )
        self.assertNotEqual(
            first.message_id, second.message_id, "ids must not be reused"
        )

    def test_reply_that_fails_to_send_stores_no_message_id(self):
        """The reply stays visible, but with no id it can never be replied to."""
        ticket = make_ticket()

        with patch("frappe.sendmail", side_effect=Exception("smtp is down")):
            with self.assertRaises(Exception):
                ticket.reply_via_agent(message="Never sent", to="customer@test.com")

        replies = sent_replies(ticket.name)
        self.assertEqual(len(replies), 1, "the attempt stays on the ticket")
        self.assertFalse(replies[0].message_id, "a reply nobody got has no id")

    def test_reply_stores_no_message_id_when_nothing_was_queued(self):
        """sendmail returns nothing when it queued nothing, which is not a send."""
        ticket = make_ticket()

        with patch("frappe.sendmail", return_value=None):
            ticket.reply_via_agent(message="Queued nothing", to="customer@test.com")

        self.assertFalse(get_latest_ticket_communication(ticket.name).message_id)

    def test_next_reply_threads_onto_the_last_one_that_sent(self):
        """The bug this guards: a reply that failed to send must not be answered,
        or the customer gets a reply pointing at an email they never received."""
        ticket = make_ticket()
        real_sendmail = frappe.sendmail

        ticket.reply_via_agent(message="First reply", to="customer@test.com")
        first = get_latest_ticket_communication(ticket.name)

        ticket.reload()
        with patch("frappe.sendmail", side_effect=Exception("smtp is down")):
            with self.assertRaises(Exception):
                ticket.reply_via_agent(
                    message="Second reply, never sent", to="customer@test.com"
                )

        ticket.reload()
        with patch("frappe.sendmail", side_effect=real_sendmail):
            ticket.reply_via_agent(message="Third reply", to="customer@test.com")
        third = get_latest_ticket_communication(ticket.name)

        self.assertTrue(first.message_id, "the first reply did send")
        self.assertEqual(
            third.in_reply_to, first.name, "skips the reply that never went out"
        )

    def test_reply_stores_no_message_id_when_email_is_off(self):
        """No email was sent, so there is no id the customer could ever reply to."""
        previous = frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_via_agent"
        )
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 0)
        try:
            ticket = make_ticket()
            ticket.reply_via_agent(message="Not emailed")
            self.assertFalse(get_latest_ticket_communication(ticket.name).message_id)
        finally:
            # rollback is per test class, so restore or later tests inherit this
            frappe.db.set_single_value(
                "HD Settings", "enable_reply_email_via_agent", previous
            )

    def test_first_agent_reply_on_a_portal_ticket_has_no_re_prefix(self):
        """Spam filters score `Re:` without In-Reply-To as a fake reply."""
        ticket = make_ticket()

        ticket.reply_via_agent(message="First reply", to="customer@test.com")
        first = get_latest_ticket_communication(ticket.name)

        ticket.reload()
        ticket.reply_via_agent(message="Second reply", to="customer@test.com")
        second = get_latest_ticket_communication(ticket.name)

        self.assertFalse(first.in_reply_to, "nothing emailed yet to reply to")
        self.assertEqual(first.subject, ticket.subject)
        self.assertEqual(second.in_reply_to, first.name)
        self.assertEqual(second.subject, f"Re: {ticket.subject}")

    def test_reply_notice_to_agents_has_no_re_prefix(self):
        """The notice is not a reply to a mail the agents got."""
        ticket = make_ticket()
        ticket.assign_agent(get_user_by_email(agent))

        with patch("frappe.sendmail") as sendmail:
            ticket.send_reply_email_to_agent("Customer reply")

        subject = sendmail.call_args.kwargs["subject"]
        self.assertFalse(subject.startswith("Re:"), subject)
        self.assertTrue(subject.endswith(f"(#{ticket.name})"), subject)
        self.assertIsNone(sendmail.call_args.kwargs.get("in_reply_to"))

    def test_headerless_reply_to_reply_notice_lands_on_the_ticket(self):
        """With In-Reply-To lost (mail client, purged Email Queue), Frappe reads the
        ticket from the subject's last `#`."""
        ticket = make_ticket()
        ticket.assign_agent(get_user_by_email(agent))
        with patch("frappe.sendmail") as sendmail:
            ticket.send_reply_email_to_agent("Customer reply")
        subject = sendmail.call_args.kwargs["subject"]
        account = frappe.get_doc(
            "Email Account", make_email_account(enable_incoming=0, enable_outgoing=0)
        )
        raw = (
            f"From: {agent}\r\nTo: {account.email_id}\r\nSubject: Re: {subject}\r\n"
            f"Message-ID: <{frappe.generate_hash()}@example.com>\r\n\r\nOn it."
        )

        reply = CustomInboundMail(raw, account, None, None, "HD Ticket").process()

        self.assertEqual(reply.reference_name, str(ticket.name))

    def test_feedback_email_replies_to_an_emailed_communication(self):
        """A portal reply has no message_id, so the feedback mail skips past it."""
        ticket = make_ticket(raised_by="customer@test.com")
        ticket.reply_via_agent(message="Agent reply", to="customer@test.com")
        agent_reply = get_latest_ticket_communication(ticket.name)
        ticket.reload()
        ticket.create_communication_via_contact(message="Portal reply")

        feedback = self._close_and_get_feedback_email(ticket.name)

        self.assertEqual(feedback["in_reply_to"], agent_reply.name)
        self.assertEqual(feedback["subject"], f"Re: {ticket.subject}")

    def test_feedback_email_without_an_emailed_communication_has_no_re_prefix(self):
        ticket = make_ticket(raised_by="customer@test.com")

        feedback = self._close_and_get_feedback_email(ticket.name)

        self.assertIsNone(feedback["in_reply_to"])
        self.assertEqual(feedback["subject"], ticket.subject)

    def _close_and_get_feedback_email(self, ticket_name: str) -> dict:
        """Close an emailed ticket with feedback on and return the feedback sendmail kwargs."""
        frappe.db.set_value("HD Ticket", ticket_name, "source", "Email")
        ticket = frappe.get_doc("HD Ticket", ticket_name)
        ticket.status = "Closed"
        settings = {
            "enable_email_ticket_feedback": 1,
            "send_email_feedback_on_status": "Closed",
        }
        with (
            change_settings("HD Settings", settings),
            patch("frappe.sendmail") as sendmail,
        ):
            ticket.save()

        feedback_calls = [
            call.kwargs
            for call in sendmail.call_args_list
            if (call.kwargs.get("email_headers") or {}).get("X-Auto-Generated")
            == "hd-email-feedback"
        ]
        self.assertEqual(len(feedback_calls), 1, "one feedback email")
        return feedback_calls[0]

    def test_security_unauthorized_reply_via_agent(self):
        ticket = make_ticket()
        frappe.set_user(get_user_by_email(non_agent))

        with self.assertRaises(frappe.PermissionError):
            ticket.reply_via_agent(message="Test unauthorized reply")

        frappe.set_user("Administrator")

    def test_security_unauthorized_assign_agent(self):
        ticket = make_ticket()
        frappe.set_user(get_user_by_email(non_agent))

        with self.assertRaises(frappe.PermissionError):
            ticket.assign_agent(get_user_by_email(agent))

        frappe.set_user("Administrator")

    def test_security_info_disclosure_similar_tickets(self):
        from helpdesk.helpdesk.doctype.hd_ticket.api import get_recent_similar_tickets

        ticket = make_ticket()

        frappe.set_user(get_user_by_email(non_agent))

        with self.assertRaises(frappe.PermissionError):
            get_recent_similar_tickets(ticket.name)

        frappe.set_user("Administrator")
        # clean up any HD Customers left by customer-visibility tests
        for customer in CUSTOMERS:
            frappe.delete_doc("HD Customer", customer, force=True)
        # clean up contacts created by visibility tests
        for email in CONTACTS:
            for c in frappe.db.get_all(
                "Contact", filters={"email_id": email}, pluck="name"
            ):
                frappe.delete_doc("Contact", c, force=True)
            if frappe.db.exists("User", email):
                frappe.delete_doc("User", email, force=True)

    def test_ticket_priority(self):
        # if priority is set, ticket will have the applied priority
        ticket1 = make_ticket(priority="High")
        self.assertEqual(ticket1.priority, "High")

        # if ticket type is set, and ticket type has a priority, the ticket's priority will be the same as type's priority
        ticket_type = frappe.get_doc("HD Ticket Type", "Bug")
        ticket_type.priority = "High"
        ticket_type.save()
        ticket2 = make_ticket(ticket_type="Bug")
        self.assertEqual(ticket2.priority, "High")

        # if ticket type and priority is set, applied priority is given preference
        ticket3 = make_ticket(priority="Low", ticket_type="Bug")
        self.assertEqual(ticket3.priority, "Low")

        # if ticket type is set, and ticket type does not has a priority, the ticket's priority will be the same as applied sla's default priority
        sla_doc = frappe.get_doc("HD Service Level Agreement", DEFAULT_SLA)
        for p in sla_doc.priorities:
            if p.priority == "Low":
                p.default_priority = 1
            else:
                p.default_priority = 0
        sla_doc.save()

        ticket4 = make_ticket(ticket_type="Incident")  # type with no priority
        self.assertEqual(
            ticket4.priority, "Low"
        )  # applied SLA's default priority is assigned

        # ticket created without any type or priority should pick up priority from applied SLA's default
        ticket5 = make_ticket()
        self.assertEqual(ticket5.priority, "Low")

    # Test cases for agreement_status field which is computed based on response_by, resolution_by, first_responded_on, on_hold_since and resolution_date fields
    # In total there are 7 scenarios for agreement_status which are covered in the below test cases:
    def test_agreement_status_first_response_failed(self):
        # Case 1: No reply before response_by (T+30min) → Failed
        # At T+1h, response_by (T+30min) < now (T+1h) → first response failed
        # resolution_by (T+2h) > now (T+1h) → resolution not yet failed
        # is_failed = True → "Failed"
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, hours=1)):
            ticket.reload()
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Failed")

    def test_agreement_status_resolution_failed(self):
        # Case 2: First response in time, resolution misses deadline → Failed
        #
        # Timeline (Urgent: response_by=T+30min, resolution_by=T+2h):
        #   T+10min  → Replied (Paused): first_responded_on set, on_hold_since=T+10min
        #   T+20min  → Open: off hold, hold_time=10min(600s),
        #              new resolution_by = T + 2h + 10min = T+2h10min
        #   T+2h15min → save: resolution_by (T+2h10min) < now (T+2h15min) → Failed
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"
            ticket.save()

        with self.freeze_time(add_to_date(date, minutes=20)):
            ticket.reload()
            ticket.status = "Open"
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Resolution Due")

        # Re-save past the extended resolution_by (T+2h10min) without changing status
        with self.freeze_time(add_to_date(date, hours=2, minutes=15)):
            ticket.reload()
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Failed")

    def test_agreement_status_both_failed(self):
        # Case 3: No reply given, past both response_by (T+30min) and resolution_by (T+2h)
        # At T+3h: response_by < now AND resolution_by < now → is_failed = True → "Failed"
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, hours=3)):
            ticket.reload()
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Failed")

    def test_agreement_status_resolution_due_on_hold(self):
        # Case 4: First response given, resolution due, ticket on hold → Paused
        # "Replied" is a Paused-category status — sets first_responded_on AND on_hold_since
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"
            ticket.save()
            self.assertTrue(ticket.first_responded_on)
            self.assertTrue(ticket.on_hold_since)
            self.assertIsNone(ticket.resolution_date)
            self.assertEqual(ticket.agreement_status, "Paused")

    def test_agreement_status_first_response_due(self):
        # Case 5: Fresh ticket — no reply, not on hold → First Response Due
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")
            self.assertIsNone(ticket.first_responded_on)
            self.assertIsNone(ticket.on_hold_since)
            self.assertEqual(ticket.agreement_status, "First Response Due")

    def test_agreement_status_resolution_due(self):
        # Case 6: First response given, came off hold, resolution still pending → Resolution Due
        #
        # Timeline:
        #   T+10min → Replied (Paused): first_responded_on set, on_hold_since set
        #   T+20min → Open: off hold, hold_time=10min, resolution_by extended to T+2h10min
        #   At T+20min: first_responded_on set, on_hold_since=None,
        #               resolution_date=None, now < resolution_by → Resolution Due
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"
            ticket.save()

        with self.freeze_time(add_to_date(date, minutes=20)):
            ticket.reload()
            ticket.status = "Open"
            ticket.save()
            self.assertTrue(ticket.first_responded_on)
            self.assertIsNone(ticket.on_hold_since)
            self.assertIsNone(ticket.resolution_date)
            self.assertEqual(ticket.agreement_status, "Resolution Due")

    def test_agreement_status_fulfilled(self):
        # Case 7: Resolved within both deadlines → Fulfilled
        # Resolved at T+10min: first_responded_on=T+10min < response_by=T+30min ✓
        # resolution_date=T+10min < resolution_by=T+2h ✓ → Fulfilled
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=10)):
            ticket.reload()
            ticket.status = "Resolved"
            ticket.save()
            self.assertEqual(ticket.agreement_status, "Fulfilled")

    def test_failed_by_response(self):
        # Urgent priority: response_by = T+30min
        # Agent replies at T+39min → 9 minutes late in business hours
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=39)):
            frappe.set_user(get_user_by_email(agent))
            ticket.reply_via_agent(message="Test reply after response by")
            ticket.reload()

            ticket.status = "Replied"
            ticket.save()
            ticket.reload()

            self.assertEqual(ticket.agreement_status, "Failed")

            # first_response_failed_by should be 9 minutes (in business hours seconds)
            self.assertEqual(ticket.first_response_failed_by, 9 * 60)

        # now check failed by just 2 minutes after the end time
        # what is the end time of monday?
        # end_time = 6 PM on Monday
        date2 = get_current_week_monday(hours=17)
        with self.freeze_time(add_to_date(date2, minutes=55)):
            ticket2 = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date2, hours=1, minutes=5)):
            frappe.set_user(get_user_by_email(agent))
            ticket2.reply_via_agent(message="Test reply after response by")
            ticket2.reload()

            ticket2.status = "Replied"
            ticket2.save()
            ticket2.reload()

            self.assertIsNone(ticket2.first_response_failed_by)

    def test_resolution_failed_by(self):
        # Urgent priority: resolution_by = T+2h
        # Ticket resolved at T+2h15min → 15 minutes late in business hours
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=135)):
            ticket.reload()
            ticket.status = "Resolved"
            ticket.save()
            ticket.reload()
            self.assertEqual(ticket.agreement_status, "Failed")
            # resolution_failed_by should be 15 minutes (in business hours seconds)
            self.assertEqual(ticket.resolution_failed_by, 15 * 60)

    def test_failed_by_follows_a_target_change(self):
        # reply at T+39min misses Urgent's 30 minutes by 9, meets High's hour
        date = get_current_week_monday(hours=10)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=39)):
            frappe.set_user(get_user_by_email(agent))
            ticket.reply_via_agent(message="Late reply")
            frappe.set_user("Administrator")
            ticket.reload()
            self.assertEqual(ticket.first_response_failed_by, 9 * 60)

        with self.freeze_time(add_to_date(date, minutes=40)):
            ticket.reload()
            ticket.priority = "High"
            ticket.save()
            self.assertIsNone(ticket.first_response_failed_by)

        with self.freeze_time(add_to_date(date, minutes=41)):
            ticket.reload()
            ticket.priority = "Urgent"
            ticket.save()
            self.assertEqual(ticket.first_response_failed_by, 9 * 60)

    def test_overdue_by_counts_business_hours(self):
        # Urgent due 17:30 Monday: 10 minutes overdue at 17:40; resolution not yet due
        date = get_current_week_monday(hours=17)
        with self.freeze_time(date):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(date, minutes=40)):
            self.assertEqual(
                ticket.get_overdue_by(), {"response": 10 * 60, "resolution": None}
            )

    def test_reply_via_agent_default_sender(self):
        """Without `from_email`, sender on the Communication is the session user."""
        ticket = make_ticket()

        frappe.set_user(get_user_by_email(agent))
        try:
            ticket.reply_via_agent(message="Reply with default sender")
        finally:
            frappe.set_user("Administrator")

        comm = frappe.get_last_doc(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": ticket.name},
        )
        self.assertEqual(comm.sender, agent)

    def test_reply_via_agent_with_from_email(self):
        """When `from_email` is passed, the Communication uses it as sender/email_account."""
        email_account = frappe.get_doc(
            {
                "doctype": "Email Account",
                "email_account_name": "Helpdesk From Email Test",
                "email_id": "from-mail@test.com",
                "domain": "example.com",
                "smtp_server": "smtp.example.com",
                "enable_outgoing": 1,
                "password": "password",
            }
        ).insert(ignore_if_duplicate=True, ignore_permissions=True)

        ticket = make_ticket()
        frappe.set_user(get_user_by_email(agent))
        try:
            ticket.reply_via_agent(
                message="Reply with switched from email",
                from_email={
                    "email_id": email_account.email_id,
                    "email_account": email_account.name,
                },
            )
        finally:
            frappe.set_user("Administrator")

        comm = frappe.get_last_doc(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": ticket.name},
        )
        self.assertEqual(comm.sender, email_account.email_id)
        self.assertEqual(comm.email_account, email_account.name)
        self.assertEqual(
            comm.sender_full_name, frappe.utils.get_fullname(get_user_by_email(agent))
        )

    def test_reply_via_agent_with_invalid_from_email_account(self):
        """If `from_email.email_account` does not exist, reply_via_agent should throw."""
        ticket = make_ticket()

        frappe.set_user(get_user_by_email(agent))
        try:
            with self.assertRaises(frappe.ValidationError):
                ticket.reply_via_agent(
                    message="Reply with bad email account",
                    from_email={
                        "email_id": "invalid@test.com",
                        "email_account": "Invalid Email Account",
                    },
                )
        finally:
            frappe.set_user("Administrator")

    def test_bulk_reply(self):
        """
        bulk_reply on two tickets with two uploaded files should send a reply per
        ticket and attach the files to both the resulting communications and the
        tickets.
        """
        frappe.set_user(get_user_by_email(agent))

        file1 = upload_test_file("article.png")
        file2 = upload_test_file("desk.png")

        ticket1 = make_ticket(raised_by="customer1@test.com")
        ticket2 = make_ticket(raised_by="customer2@test.com")
        ticket_ids = [ticket1.name, ticket2.name]

        bulk_reply(
            ticket_ids=ticket_ids,
            message="Test Message",
            attachments=[file1, file2],
        )

        communications = frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": ["in", ticket_ids],
                "sent_or_received": "Sent",
            },
            pluck="name",
        )
        self.assertEqual(len(communications), 2)  # one agent reply per ticket

        communication_attachments = frappe.db.count(
            "File",
            {
                "attached_to_doctype": "Communication",
                "attached_to_name": ["in", communications],
            },
        )
        ticket_attachments = frappe.db.count(
            "File",
            {
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": ["in", ticket_ids],
            },
        )

        # Each ticket's communication carries both files, and each ticket carries
        # both files: 2 communications x 2 files and 2 tickets x 2 files.
        self.assertEqual(communication_attachments, 4)
        self.assertEqual(ticket_attachments, 4)

        files = frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": ["in", ["Communication", "HD Ticket"]],
                "attached_to_name": ["in", communications + ticket_ids],
            },
            pluck="name",
        )
        for file in files:
            frappe.delete_doc("File", file)

    def test_bulk_reply_writes_nothing_if_one_ticket_is_off_limits(self):
        """Everything is checked before anything is written, so a ticket the agent
        cannot reply to stops the batch instead of half completing it."""
        frappe.set_user(get_user_by_email(agent))
        allowed = make_ticket(raised_by="customer1@test.com")
        forbidden = make_ticket(raised_by="customer2@test.com")

        def deny_forbidden(*args, **kwargs):
            if kwargs.get("doc") == forbidden.name:
                raise frappe.PermissionError
            return True

        with patch("frappe.has_permission", side_effect=deny_forbidden):
            with self.assertRaises(frappe.PermissionError):
                bulk_reply(
                    ticket_ids=[allowed.name, forbidden.name], message="Test Message"
                )

        self.assertFalse(
            sent_replies(allowed.name), "no ticket may be replied to before all pass"
        )

    def test_bulk_reply_replies_once_per_duplicated_ticket(self):
        """Ids are deduped before anything is written, so a ticket listed twice gets
        one reply and one copy of each file."""
        frappe.set_user(get_user_by_email(agent))
        file1 = upload_test_file("article.png")
        ticket = make_ticket(raised_by="customer1@test.com")

        bulk_reply(
            ticket_ids=[ticket.name, ticket.name],
            message="Test Message",
            attachments=[file1],
        )

        self.assertEqual(len(sent_replies(ticket.name)), 1, "one reply, not two")
        self.assertEqual(
            frappe.db.count(
                "File",
                {"attached_to_doctype": "HD Ticket", "attached_to_name": ticket.name},
            ),
            1,
            "one copy of the file, not two",
        )

    def test_bulk_reply_reports_the_ticket_that_failed_and_leaves_it_untouched(self):
        frappe.set_user(get_user_by_email(agent))
        file = upload_test_file("article.png")
        broken = make_ticket(raised_by="customer1@test.com")
        fine = make_ticket(raised_by="customer2@test.com")
        reply_via_agent = HDTicket.reply_via_agent

        def fail_after_writing(ticket, *args, **kwargs):
            reply_via_agent(ticket, *args, **kwargs)
            if ticket.name == broken.name:
                frappe.throw("SMTP is down")  # nosemgrep

        with patch.object(HDTicket, "reply_via_agent", fail_after_writing):
            result = bulk_reply(
                ticket_ids=[broken.name, fine.name],
                message="Test Message",
                attachments=[file],
            )

        self.assertEqual(result["sent"], [fine.name])
        self.assertEqual(
            result["failed"], [{"ticket": broken.name, "reason": "SMTP is down"}]
        )
        self.assertFalse(sent_replies(broken.name))
        self.assertEqual(len(sent_replies(fine.name)), 1)
        attached_to = frappe.get_all(
            "File",
            {
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": ["in", [broken.name, fine.name]],
            },
            pluck="attached_to_name",
        )
        self.assertEqual(attached_to, [fine.name])

    def test_ticket_contact_carries_the_full_name(self):
        contact = make_contact()
        ticket = make_ticket(raised_by=contact["user"])
        doc = frappe.get_doc("Contact", ticket.contact)
        doc.first_name, doc.last_name = "Mario", "Bianchi"
        doc.save(ignore_permissions=True)

        data = get_ticket_contact(ticket.name)

        self.assertEqual(data.full_name, "Mario Bianchi")
        self.assertEqual(data.name, ticket.contact)

    def test_auto_close_respects_inactivity_cutoff_boundary(self):
        """`close_tickets_after_n_days` closes a ticket whose last communication is
        older than the inactivity cutoff and keeps one whose last communication
        falls within it. The cutoff is computed in the system timezone, so the
        boundary holds regardless of the database server's timezone."""
        days_threshold = 5
        eligible_status = "Replied"

        settings_fields = [
            "auto_close_tickets",
            "auto_close_status",
            "auto_close_after_days",
        ]
        previous_settings = {
            field: frappe.db.get_single_value("HD Settings", field)
            for field in settings_fields
        }
        frappe.db.set_single_value(
            "HD Settings",
            {
                "auto_close_tickets": 1,
                "auto_close_status": eligible_status,
                "auto_close_after_days": days_threshold,
            },
        )

        cutoff = add_to_date(now_datetime(), days=-days_threshold)
        just_past_cutoff = cutoff - timedelta(minutes=5)  # inactive -> should close
        within_cutoff = cutoff + timedelta(minutes=5)  # still active -> should stay

        stale_ticket = make_ticket()
        fresh_ticket = make_ticket()
        set_ticket_status_and_communication_date(
            stale_ticket.name, eligible_status, just_past_cutoff
        )
        set_ticket_status_and_communication_date(
            fresh_ticket.name, eligible_status, within_cutoff
        )

        try:
            close_tickets_after_n_days()

            self.assertEqual(
                frappe.db.get_value("HD Ticket", stale_ticket.name, "status"),
                "Closed",
                "Ticket inactive past the cutoff should be auto closed",
            )
            self.assertEqual(
                frappe.db.get_value("HD Ticket", fresh_ticket.name, "status"),
                eligible_status,
                "Ticket active within the cutoff should not be closed",
            )
        finally:
            frappe.db.set_single_value("HD Settings", previous_settings)

    def make_test_sla(self, name, condition, rank=0, priorities=None):
        """Create a conditional SLA and disable it once the test ends."""
        sla = make_sla(name, condition, rank=rank, priorities=priorities)
        self.addCleanup(frappe.db.set_value, SLA_DOCTYPE, sla.name, "enabled", 0)
        return sla

    def demote_default_sla(self):
        """Leave the site with no Default SLA, restored once the test ends."""
        self.addCleanup(set_default_sla, DEFAULT_SLA, 1)
        set_default_sla(DEFAULT_SLA, 0)

    def test_ticket_without_sla(self):
        """A priority that no SLA includes leaves every SLA field blank."""
        make_priority(UNINCLUDED_PRIORITY)

        ticket = make_ticket(priority=UNINCLUDED_PRIORITY)

        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.agreement_status)
        self.assertFalse(ticket.response_by)
        self.assertFalse(ticket.resolution_by)
        self.assertFalse(ticket.service_level_agreement_creation)

    def test_ticket_without_default_sla(self):
        """With no Default SLA on the site, an unmatched ticket gets no SLA."""
        self.demote_default_sla()

        # Medium is included everywhere but matched by no condition
        ticket = make_ticket(priority="Medium")

        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.response_by)

    def test_sla_skipped_when_it_does_not_include_priority(self):
        """A matching policy that lacks the priority is passed over, not the end of the walk."""
        condition = "doc.priority == 'High'"
        self.make_test_sla("Skipped SLA", condition, rank=10, priorities=["Low"])
        applied = self.make_test_sla(
            "Applied SLA", condition, rank=20, priorities=["High"]
        )

        ticket = make_ticket(priority="High")

        self.assertEqual(ticket.sla, applied.name)

    def test_sla_applied_when_condition_matches_later(self):
        """A blank ticket picks up a policy on the save that makes it match."""
        make_priority(UNINCLUDED_PRIORITY)
        ticket = make_ticket(priority=UNINCLUDED_PRIORITY)
        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.service_level_agreement_creation)

        sla = self.make_test_sla(
            "Late Match SLA",
            f"doc.priority == '{UNINCLUDED_PRIORITY}'",
            priorities=[UNINCLUDED_PRIORITY],
        )
        ticket.reload()
        ticket.save()

        self.assertEqual(ticket.sla, sla.name)
        self.assertTrue(ticket.response_by)
        self.assertTrue(ticket.service_level_agreement_creation)
        self.assertEqual(ticket.agreement_status, "First Response Due")

    def test_sla_clock_starts_at_attach_not_creation(self):
        """A late attach counts from the attach, not from when the ticket was raised."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority=UNINCLUDED_PRIORITY)

        sla = self.make_test_sla(
            "Attach Clock SLA",
            f"doc.priority == '{UNINCLUDED_PRIORITY}'",
            priorities=[UNINCLUDED_PRIORITY],
        )
        attached_at = add_to_date(raised_at, hours=2)
        with self.freeze_time(attached_at):
            ticket.reload()
            ticket.save()

        self.assertEqual(ticket.sla, sla.name)
        self.assertEqual(
            get_datetime(ticket.service_level_agreement_creation), attached_at
        )
        response_time, _ = get_priority_response_resolution_time(
            sla.name, UNINCLUDED_PRIORITY, add_to_time=False
        )
        self.assertEqual(
            ticket.response_by, add_to_date(attached_at, seconds=response_time)
        )

    def test_sla_targets_stable_across_repeated_saves(self):
        """Once attached, targets are anchored and must not slide on later saves."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority=UNINCLUDED_PRIORITY)

        self.make_test_sla(
            "Stable Clock SLA",
            f"doc.priority == '{UNINCLUDED_PRIORITY}'",
            priorities=[UNINCLUDED_PRIORITY],
        )
        with self.freeze_time(add_to_date(raised_at, hours=1)):
            ticket.reload()
            ticket.save()
        response_by, resolution_by = ticket.response_by, ticket.resolution_by

        with self.freeze_time(add_to_date(raised_at, hours=2)):
            ticket.reload()
            ticket.subject = "Saved again"
            ticket.save()

        self.assertEqual(ticket.response_by, response_by)
        self.assertEqual(ticket.resolution_by, resolution_by)

    def test_sla_removed_when_condition_stops_matching(self):
        """A ticket that stops matching every policy loses its SLA and its targets."""
        make_priority(UNINCLUDED_PRIORITY)
        ticket = make_ticket(priority="High")
        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)
        anchor = ticket.service_level_agreement_creation

        ticket.reload()
        ticket.priority = UNINCLUDED_PRIORITY  # matched by nothing
        ticket.save()

        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.response_by)
        self.assertFalse(ticket.resolution_by)
        self.assertFalse(ticket.agreement_status)
        # the clock keeps running, so flapping the condition buys no time
        self.assertEqual(ticket.service_level_agreement_creation, anchor)

    def test_no_detach_while_default_sla_enabled(self):
        """With a Default SLA on the site a ticket falls back to it rather than detaching."""
        ticket = make_ticket(priority="High")
        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)

        ticket.reload()
        ticket.priority = (
            "Medium"  # no condition matches, but the Default SLA includes it
        )
        ticket.save()

        self.assertEqual(ticket.sla, DEFAULT_SLA)
        self.assertTrue(ticket.response_by)

    def test_detach_keeps_breach_facts(self):
        """Detaching drops the promises a policy made, not the record of missing them."""
        # Urgent: response_by = T+30min, and the agent replies 9 minutes late
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=10)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="Urgent")

        with self.freeze_time(add_to_date(raised_at, minutes=39)):
            frappe.set_user(get_user_by_email(agent))
            ticket.reply_via_agent(message="Late reply")
            ticket.reload()
            ticket.status = "Replied"
            ticket.save()
        self.assertEqual(ticket.agreement_status, "Failed")

        ticket.reload()
        ticket.priority = UNINCLUDED_PRIORITY
        ticket.save()

        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.response_by)
        self.assertEqual(ticket.agreement_status, "Failed")
        self.assertEqual(ticket.first_response_failed_by, 9 * 60)
        self.assertTrue(ticket.first_response_time)

    def test_anchor_survives_detach_and_reattach(self):
        """A policy picked up again recomputes from the original clock start."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")
        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)

        with self.freeze_time(add_to_date(raised_at, hours=1)):
            ticket.reload()
            ticket.priority = UNINCLUDED_PRIORITY
            ticket.save()
        self.assertFalse(ticket.sla)

        with self.freeze_time(add_to_date(raised_at, hours=2)):
            ticket.reload()
            ticket.priority = "High"
            ticket.save()

        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)
        self.assertEqual(
            get_datetime(ticket.service_level_agreement_creation), raised_at
        )
        response_time, _ = get_priority_response_resolution_time(
            SLA_PRIORITY_NAME, "High", add_to_time=False
        )
        self.assertEqual(
            ticket.response_by, add_to_date(raised_at, seconds=response_time)
        )

    def test_sla_swap_keeps_original_clock_start(self):
        """Swapping policies recomputes targets from the original clock start."""
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")
        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)

        # Medium is matched by no other condition, so the swap target is unambiguous
        swapped_to = self.make_test_sla(
            "Swap Target SLA", "doc.priority == 'Medium'", priorities=["Medium"]
        )
        with self.freeze_time(add_to_date(raised_at, hours=1)):
            ticket.reload()
            ticket.priority = "Medium"
            ticket.save()

        self.assertEqual(ticket.sla, swapped_to.name)
        self.assertEqual(
            get_datetime(ticket.service_level_agreement_creation), raised_at
        )
        response_time, _ = get_priority_response_resolution_time(
            swapped_to.name, "Medium", add_to_time=False
        )
        self.assertEqual(
            ticket.response_by, add_to_date(raised_at, seconds=response_time)
        )

    def test_lower_rank_sla_wins(self):
        """Between two matching policies, the lower rank is applied."""
        condition = "doc.priority == 'Medium'"
        # created first, so winning on creation order would hide the rank
        self.make_test_sla("Rank Five SLA", condition, rank=5, priorities=["Medium"])
        winner = self.make_test_sla(
            "Rank One SLA", condition, rank=1, priorities=["Medium"]
        )

        ticket = make_ticket(priority="Medium")

        self.assertEqual(ticket.sla, winner.name)

    def test_unranked_sla_applied_after_ranked(self):
        """Rank 0 means unranked, so it loses even to a high rank number."""
        condition = "doc.priority == 'Medium'"
        self.make_test_sla("Unranked SLA", condition, rank=0, priorities=["Medium"])
        ranked = self.make_test_sla(
            "Ranked Last SLA", condition, rank=5, priorities=["Medium"]
        )

        ticket = make_ticket(priority="Medium")

        self.assertEqual(ticket.sla, ranked.name)

    def test_default_sla_applied_only_when_no_condition_matches(self):
        """The Default SLA is considered last, even when it carries the best rank."""
        frappe.db.set_value(SLA_DOCTYPE, DEFAULT_SLA, "rank", 1)
        self.addCleanup(frappe.db.set_value, SLA_DOCTYPE, DEFAULT_SLA, "rank", 0)
        matched = self.make_test_sla(
            "Worst Rank SLA", "doc.priority == 'Medium'", rank=99, priorities=["Medium"]
        )

        self.assertEqual(make_ticket(priority="Medium").sla, matched.name)

        frappe.db.set_value(SLA_DOCTYPE, matched.name, "enabled", 0)
        unmatched = make_ticket(subject="Nothing matches", priority="Medium")
        self.assertEqual(unmatched.sla, DEFAULT_SLA)

    def test_ticket_without_sla_uses_settings_default_status(self):
        """A blank ticket takes its status from HD Settings, not an arbitrary policy."""
        make_priority(UNINCLUDED_PRIORITY)
        sla_only_status = make_status(name="SLA Only Status")
        status_field = "default_ticket_status"
        frappe.db.set_value(
            SLA_DOCTYPE, SLA_PRIORITY_NAME, status_field, sla_only_status.name
        )
        self.addCleanup(
            frappe.db.set_value, SLA_DOCTYPE, SLA_PRIORITY_NAME, status_field, None
        )

        ticket = make_ticket(priority=UNINCLUDED_PRIORITY)

        self.assertFalse(ticket.sla)
        self.assertEqual(
            ticket.status,
            frappe.db.get_single_value("HD Settings", "default_ticket_status"),
        )

    def test_resolution_date_set_without_sla(self):
        """Resolving a blank ticket stamps resolution_date; the durations stay blank."""
        make_priority(UNINCLUDED_PRIORITY)
        ticket = make_ticket(priority=UNINCLUDED_PRIORITY)
        self.assertFalse(ticket.sla)

        ticket.reload()
        ticket.status = "Resolved"
        ticket.save()

        self.assertTrue(ticket.resolution_date)
        self.assertFalse(ticket.resolution_time)

    def test_reopening_a_detached_ticket_clears_resolution_time(self):
        """Reopening must not leave a resolution duration behind with no resolution date."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=12)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")

        with self.freeze_time(add_to_date(raised_at, hours=1)):
            ticket.reload()
            ticket.status = "Resolved"
            ticket.save()
        self.assertTrue(ticket.resolution_time)

        ticket.reload()
        ticket.priority = UNINCLUDED_PRIORITY  # detaches, so no SLA runs on the reopen
        ticket.status = "Open"
        ticket.save()

        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.resolution_date)
        self.assertFalse(ticket.resolution_time)

    def test_detached_time_is_not_billed_as_hold_time(self):
        """Detaching while paused must not credit the detached window as hold."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=10)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")

        with self.freeze_time(add_to_date(raised_at, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"  # pauses the clock
            ticket.save()
        self.assertTrue(ticket.on_hold_since)

        # un-pause and detach on the same save, so set_hold_time never runs
        with self.freeze_time(add_to_date(raised_at, minutes=20)):
            ticket.reload()
            ticket.priority = UNINCLUDED_PRIORITY
            ticket.status = "Open"
            ticket.save()
        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.on_hold_since)

        # an hour later it matches again; the detached hour must not count as hold
        with self.freeze_time(add_to_date(raised_at, minutes=80)):
            ticket.reload()
            ticket.priority = "High"
            ticket.status = "Replied"
            ticket.save()

        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)
        self.assertFalse(ticket.total_hold_time)

    def test_detaching_while_paused_keeps_the_pause_anchor(self):
        """A ticket that stays paused across a detach must keep its hold credit."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=10)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")
        resolution_by = ticket.resolution_by

        with self.freeze_time(add_to_date(raised_at, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"  # pauses the clock
            ticket.save()

        # detach without touching status, so the ticket is still paused
        with self.freeze_time(add_to_date(raised_at, minutes=20)):
            ticket.reload()
            ticket.priority = UNINCLUDED_PRIORITY
            ticket.save()
        self.assertFalse(ticket.sla)
        self.assertTrue(ticket.on_hold_since)

        with self.freeze_time(add_to_date(raised_at, minutes=30)):
            ticket.reload()
            ticket.priority = "High"
            ticket.save()
        self.assertEqual(ticket.agreement_status, "Paused")

        # un-pausing bills the whole pause, so the deadline moves out by it
        with self.freeze_time(add_to_date(raised_at, minutes=40)):
            ticket.reload()
            ticket.status = "Open"
            ticket.save()

        self.assertEqual(ticket.total_hold_time, 30 * 60)
        self.assertEqual(
            get_datetime(ticket.resolution_by),
            add_to_date(get_datetime(resolution_by), minutes=30),
        )

    def test_unpausing_while_detached_drops_the_pause_anchor(self):
        """A detached ticket has no SLA to finalise its hold, so leaving Paused
        must drop the anchor rather than bank the gap as hold time."""
        make_priority(UNINCLUDED_PRIORITY)
        raised_at = get_current_week_monday(hours=10)
        with self.freeze_time(raised_at):
            ticket = make_ticket(priority="High")

        with self.freeze_time(add_to_date(raised_at, minutes=10)):
            ticket.reload()
            ticket.status = "Replied"  # pauses the clock
            ticket.save()

        # detach while still paused, so the anchor is deliberately kept
        with self.freeze_time(add_to_date(raised_at, minutes=20)):
            ticket.reload()
            ticket.priority = UNINCLUDED_PRIORITY
            ticket.save()
        self.assertTrue(ticket.on_hold_since)

        # un-pause with no SLA attached: nothing can finalise the hold
        with self.freeze_time(add_to_date(raised_at, minutes=30)):
            ticket.reload()
            ticket.status = "Open"
            ticket.save()
        self.assertFalse(ticket.sla)
        self.assertFalse(ticket.on_hold_since)

        # re-attaching must not treat the open, detached window as hold
        with self.freeze_time(add_to_date(raised_at, minutes=90)):
            ticket.reload()
            ticket.priority = "High"
            ticket.status = "Replied"
            ticket.save()

        self.assertEqual(ticket.sla, SLA_PRIORITY_NAME)
        self.assertFalse(ticket.total_hold_time)

    def test_permission_check_answers_for_passed_user_not_session(self):
        """A check made on behalf of another user must use that user's teams.

        Session is an agent on the ticket's team, the checked user is not, so a
        session-bound lookup would wrongly grant access.
        """
        make_team("Team A", members=[get_user_by_email(agent)])
        make_team("Team B", members=[get_user_by_email(agent2)])
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)
        self.addCleanup(
            frappe.db.set_single_value,
            "HD Settings",
            "restrict_tickets_by_agent_group",
            0,
        )

        ticket = make_ticket(agent_group="Team B", raised_by=non_agent)

        frappe.set_user(get_user_by_email(agent2))
        self.assertTrue(has_permission(ticket, user=get_user_by_email(agent2)))
        self.assertFalse(has_permission(ticket, user=get_user_by_email(agent)))
        self.assertNotIn("Team B", permission_query(get_user_by_email(agent)))

    def test_only_managers_can_delete_a_ticket(self):
        manager = make_agent("ticket_manager@test.com", first_name="Ticket Manager")
        frappe.get_doc("User", manager).add_roles("Agent Manager")
        ticket = make_ticket(raised_by=non_agent)

        frappe.set_user(get_user_by_email(agent))
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc("HD Ticket", ticket.name)

        frappe.set_user(manager)
        frappe.delete_doc("HD Ticket", ticket.name)
        self.assertFalse(frappe.db.exists("HD Ticket", ticket.name))
        frappe.set_user("Administrator")

    def test_only_agents_can_comment_on_a_ticket(self):
        contact = create_contact("Commenter", "commenter@test.com")
        customer = contact.get("user")
        ticket = make_ticket(raised_by=customer, source="Portal")

        frappe.set_user(customer)
        self.assertTrue(frappe.has_permission("HD Ticket", "read", doc=ticket.name))
        with self.assertRaises(frappe.PermissionError):
            desk_add_comment("HD Ticket", ticket.name, "sneaky", customer, "Commenter")

        frappe.set_user(get_user_by_email(agent))
        comment = desk_add_comment("HD Ticket", ticket.name, "internal", agent, "agent")
        self.assertTrue(frappe.db.exists("Comment", comment.name))

        # system comments carry no author intent, so the session user is irrelevant
        frappe.set_user(customer)
        assigned = frappe.get_doc("HD Ticket", ticket.name).add_comment(
            "Assigned", "assigned to agent"
        )
        self.assertTrue(frappe.db.exists("Comment", assigned.name))
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.set_user("Administrator")
        remove_holidays()
        frappe.db.set_single_value("HD Settings", "default_ticket_status", "Open")
        frappe.delete_doc("HD Ticket Status", "New", force=True)


class TestTicketSenderAccount(IntegrationTestCase):
    """Which Email Account an agent's reply goes out from."""

    def setUp(self) -> None:
        # only the accounts each test makes can send
        frappe.db.set_value(
            "Email Account", {}, {"enable_outgoing": 0, "default_outgoing": 0}
        )

    def test_reply_goes_out_from_the_account_the_ticket_came_in_on(self):
        support = make_inbox()
        personal = make_inbox()
        ticket = make_ticket()
        ticket.db_set("email_account", support)
        # the newest email was fetched by a CC'd colleague's own mailbox
        add_message(ticket.name, "Received", unique_email("customer"))
        frappe.db.set_value(
            "Communication",
            ticket.get_last_communication().name,
            "email_account",
            personal,
        )

        self.assertEqual(ticket.sender_email().name, support)

        frappe.db.set_value("Email Account", support, "enable_outgoing", 0)
        self.assertEqual(ticket.sender_email().name, personal)

    def test_default_ticket_account_need_not_be_the_system_default(self):
        other = frappe.get_doc("Email Account", make_inbox(default_outgoing=1))
        other.imap_folder[0].append_to = "ToDo"
        other.save()
        self.assertIsNone(default_ticket_outgoing_email_account())

        receive_only = make_inbox(enable_outgoing=0)
        pop_inbox = make_inbox(use_imap=0, imap_folder=[], append_to="HD Ticket")
        frappe.db.set_value(
            "Email Account", pop_inbox, "creation", add_to_date(None, days=-1)
        )
        make_inbox()

        # the oldest Helpdesk inbox that can send, IMAP or not
        self.assertEqual(default_ticket_outgoing_email_account().name, pop_inbox)
        self.assertEqual(make_ticket().sender_email().name, pop_inbox)

        frappe.db.set_value("Email Account", other.name, "default_outgoing", 0)
        frappe.db.set_value("Email Account", receive_only, "default_outgoing", 1)
        frappe.db.set_value("Email Account", receive_only, "enable_outgoing", 1)
        self.assertEqual(default_ticket_outgoing_email_account().name, receive_only)


class TestEmailRecipientsStayWithAgents(IntegrationTestCase):
    def setUp(self) -> None:
        self.customer = create_contact(
            "Recipients Customer", "recipients-customer@example.com"
        )["user"]
        self.ticket = make_ticket(raised_by=self.customer)
        frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "sent_or_received": "Sent",
                "subject": "Re: ticket",
                "content": "Our reply",
                "sender": "agent@test.com",
                "recipients": self.customer,
                "cc": "colleague@example.com",
                "bcc": "boss@example.com",
                "reference_doctype": "HD Ticket",
                "reference_name": self.ticket.name,
            }
        ).insert(ignore_permissions=True)

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def timeline_emails(self) -> list[dict]:
        result = frappe.call(
            "helpdesk.overrides.activity.get_activity_timeline",
            doctype="HD Ticket",
            name=self.ticket.name,
            visible_types=["email"],
        )
        return [row["data"] for row in result["activities"]]

    def test_a_customer_gets_no_recipients(self) -> None:
        frappe.set_user(self.customer)
        for email in self.timeline_emails():
            self.assertFalse({"to", "cc", "bcc"} & email.keys())
        for communication in get_communications(self.ticket.name):
            self.assertFalse({"recipients", "cc", "bcc"} & communication.keys())

    def test_an_agent_still_gets_them(self) -> None:
        frappe.set_user(make_agent("recipients-agent@example.com"))
        bccs = [email.get("bcc") for email in self.timeline_emails()]
        self.assertIn("boss@example.com", bccs)

    def test_a_customer_gets_only_the_ticket_emails(self) -> None:
        from helpdesk.overrides import activity

        frappe.set_user(self.customer)
        result = activity.get_activity_timeline("HD Ticket", self.ticket.name)
        self.assertEqual({row["type"] for row in result["activities"]}, {"email"})

    def test_a_customer_gets_no_timeline_outside_tickets(self) -> None:
        from helpdesk.overrides import activity

        frappe.set_user(self.customer)
        loaders = (
            lambda: activity.get_activity_timeline("User", self.customer),
            lambda: activity.get_more_email_activities("User", self.customer, 0),
        )
        for load in loaders:
            with self.assertRaises(frappe.PermissionError):
                load()

    def test_a_customer_cannot_load_the_desk_form(self) -> None:
        from helpdesk.overrides import activity

        frappe.set_user(self.customer)
        loaders = (
            lambda: activity.getdoc("HD Ticket", self.ticket.name),
            lambda: activity.get_docinfo(doctype="HD Ticket", name=self.ticket.name),
            lambda: activity.get_communications("HD Ticket", self.ticket.name),
        )
        for load in loaders:
            with self.assertRaises(frappe.PermissionError):
                load()

    def test_a_customer_can_load_the_ticket_meta(self) -> None:
        from helpdesk.overrides import activity

        frappe.set_user(self.customer)
        frappe.response.docs = []
        with patch.object(
            activity.load, "getdoctype", side_effect=frappe.PermissionError
        ):
            activity.getdoctype("HD Ticket", with_parent=1)
            self.assertRaises(frappe.PermissionError, activity.getdoctype, "User")
        self.assertEqual(frappe.response.docs[0]["name"], "HD Ticket")
        self.assertNotIn("__custom_js", frappe.response.docs[0])


class TestCustomerPing(IntegrationTestCase):
    def save_and_count_pings(self, **values) -> int:
        ticket = make_ticket()
        ticket.reload()
        ticket.update(values)
        with patch.object(type(ticket), "notify_customers") as notify:
            ticket.save(ignore_permissions=True)
        return notify.call_count

    def test_an_internal_field_change_sends_no_ping(self) -> None:
        self.assertEqual(self.save_and_count_pings(resolution_details="notes"), 0)

    def test_a_visible_field_change_pings(self) -> None:
        self.assertEqual(self.save_and_count_pings(subject="New subject"), 1)

    def test_a_second_agent_reply_pings(self) -> None:
        # The first reply also sets first_responded_on; the second sets only internal fields
        ticket = make_ticket()
        reply = {
            "doctype": "Communication",
            "communication_type": "Communication",
            "sent_or_received": "Sent",
            "content": "A reply",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket.name,
        }
        frappe.get_doc(reply).insert(ignore_permissions=True)
        with patch.object(type(ticket), "notify_customers") as notify:
            frappe.get_doc(reply).insert(ignore_permissions=True)
        self.assertTrue(notify.called)


class TestTicketTimelineChanges(IntegrationTestCase):
    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def close(self, raised_by: str = "Administrator", **values):
        ticket = make_ticket(raised_by=raised_by)
        # Assignment rules write to it on insert.
        ticket.reload()
        ticket.update({"status": "Closed", **values})
        # tests skip Version by default
        ticket.save(ignore_permissions=True, ignore_version=False)
        return ticket

    def test_lists_a_status_change_with_its_author(self) -> None:
        ticket = self.close()

        [change] = get_timeline_changes(ticket.name)

        self.assertEqual(change["field"], "status")
        self.assertEqual((change["from"], change["to"]), ("Open", "Closed"))
        self.assertEqual(change["by"]["name"], "Administrator")
        self.assertTrue(change["on"])

    def test_the_ticket_s_own_customer_can_read_them(self) -> None:
        customer = create_contact("Timeline Customer", "timeline.customer@example.com")
        ticket = self.close(raised_by=customer["user"])
        frappe.set_user(customer["user"])

        [change] = get_timeline_changes(ticket.name)

        self.assertEqual(change["to"], "Closed")
        self.assertEqual(change["by"]["name"], "Administrator")

    def test_leaves_the_rating_out(self) -> None:
        ticket = self.close(feedback_rating=0.8)

        fields = [change["field"] for change in get_timeline_changes(ticket.name)]

        self.assertEqual(fields, ["status"])

    def test_a_stranger_cannot_read_them(self) -> None:
        ticket = make_ticket(raised_by="Administrator")
        frappe.set_user(get_user_by_email(non_agent))

        self.assertRaises(frappe.PermissionError, get_timeline_changes, ticket.name)


PERMS_CUSTOMER = "perms.customer@example.com"
PERMS_OTHER_CUSTOMER = "perms.other@example.com"
PERMS_AGENT = "perms.agent@example.com"


class TestHDTicketFieldPermissions(IntegrationTestCase):
    """Customers may only fill customer-facing fields, and only while creating.
    A later edit to any field raises PermissionError, whatever its permlevel."""

    def setUp(self):
        frappe.set_user("Administrator")
        create_contact("Perms Customer", PERMS_CUSTOMER)
        create_contact("Perms Other", PERMS_OTHER_CUSTOMER)
        make_agent(PERMS_AGENT, "Perms Agent")
        self.original_default_fields = default_template_rows()
        if self.original_default_fields:
            # tests assume a clean default template
            set_default_template_rows([])

    def tearDown(self):
        frappe.set_user("Administrator")
        set_default_template_rows(self.original_default_fields)

    def test_customer_cannot_edit_ticket_after_creation(self):
        """Level-0 fields stay writable to raise a ticket; freezing them is the guard's job."""
        ticket = get_customer_ticket(get_user_by_email(PERMS_CUSTOMER))
        original_subject = ticket.subject
        ticket.subject = "Updated by customer"
        ticket.description = "Updated description"
        with self.assertRaises(frappe.PermissionError):
            ticket.save()
        ticket.reload()
        self.assertEqual(ticket.subject, original_subject)

    def test_customer_edit_to_a_protected_field_raises(self):
        """Frappe resets fields a user cannot write before any hook runs, so
        without the guard a faulty portal script would fail silently."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        for fieldname, value in (
            ("priority", other_priority(ticket.priority)),
            ("resolution_details", "set by a portal script"),
        ):
            with self.assertRaisesRegex(
                frappe.PermissionError, "You do not have permission to change"
            ):
                client_set_value("HD Ticket", ticket.name, fieldname, value)
            self.assertEqual(
                frappe.db.get_value("HD Ticket", ticket.name, fieldname),
                ticket.get(fieldname),
            )

    def test_customer_can_edit_a_field_the_template_opens(self):
        """Editable after creation is ticked unless the admin unticks it."""
        set_default_template_rows([{"fieldname": "priority", "visible_to": "Everyone"}])
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        new_priority = other_priority(ticket.priority)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        client_set_value("HD Ticket", ticket.name, "priority", new_priority)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "priority"), new_priority
        )

    def test_editable_after_creation_is_ignored_on_an_agent_only_row(self):
        set_default_template_rows(
            [
                {
                    "fieldname": "priority",
                    "visible_to": "Agents",
                    "editable_after_creation": 1,
                }
            ]
        )
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value(
                "HD Ticket", ticket.name, "priority", other_priority(ticket.priority)
            )

    def test_customer_resaving_an_unchanged_ticket_passes(self):
        """A customer is never sent the fields it cannot read, so a whole-document
        save carries them blank; that is not an edit."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.db.set_value(
            "HD Ticket", ticket.name, "resolution_details", "agent notes"
        )
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        seen = client_get("HD Ticket", ticket.name)
        self.assertFalse(seen.get("resolution_details"))
        client_save(seen)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "resolution_details"),
            "agent notes",
        )

    def test_customer_can_close_own_ticket_but_not_resolve_it(self):
        """Closing also flips status_category via fetch_from; the guard must allow both."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value("HD Ticket", ticket.name, "status", "Resolved")
        client_set_value("HD Ticket", ticket.name, "status", "Closed")
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "status"), "Closed"
        )

    def test_rules_and_templates_read_the_whole_ticket(self):
        """Assignment rules and mail templates evaluate as_dict as the customer."""
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc(get_ticket_obj()).insert()
        self.assertEqual(ticket.as_dict().get("source"), "Portal")

    def test_first_communication_fills_a_blank_description(self):
        """Tickets raised by email or by a split start without one."""
        ticket = make_ticket(description=None)
        frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Received",
                "reference_doctype": "HD Ticket",
                "reference_name": ticket.name,
                "subject": ticket.subject,
                "content": "my printer is broken, see https://example.com<script>x</script>",
            }
        ).insert(ignore_permissions=True)
        description = frappe.db.get_value("HD Ticket", ticket.name, "description")
        self.assertIn("my printer is broken", description)
        self.assertNotIn("<script>", description)

    def test_description_is_set_only_once(self):
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        ticket.reload()
        ticket.description = "Rewritten by an agent"
        with self.assertRaises(frappe.CannotChangeConstantError):
            ticket.save()

    def test_customer_cannot_tamper_via_run_doc_method(self):
        """run_doc_method builds the doc from the caller's payload and the save skips
        permissions, so only a check inside validate stops the tampered value."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        # agreement_status is a poor probe: the SLA engine recomputes it on every save
        before = frappe.db.get_value("HD Ticket", ticket.name, "resolution_details")

        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        payload = frappe.get_doc("HD Ticket", ticket.name).as_dict()
        payload["resolution_details"] = "injected by customer"
        tampered = frappe.get_doc(payload)

        with self.assertRaises(frappe.PermissionError):
            tampered.create_communication_via_contact("Tampering")

        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "resolution_details"), before
        )

    def test_agent_can_write_agent_fields(self):
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_AGENT))
        ticket = frappe.get_doc("HD Ticket", ticket.name)
        new_priority = other_priority(ticket.priority)
        ticket.priority = new_priority
        ticket.save()
        ticket.reload()
        self.assertEqual(ticket.priority, new_priority)

    def test_customer_cannot_spoof_fields_on_insert(self):
        other_contact = frappe.db.get_value(
            "Contact", {"email_id": PERMS_OTHER_CUSTOMER}
        )
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        baseline = frappe.get_doc(get_ticket_obj()).insert()
        self.assertEqual(baseline.raised_by, PERMS_CUSTOMER)
        # the server-set portal source survives the permission reset
        self.assertEqual(baseline.source, "Portal")
        self.assertTrue(baseline.key)

        spoofed = frappe.get_doc(
            {
                **get_ticket_obj(),
                "raised_by": PERMS_OTHER_CUSTOMER,
                "contact": other_contact,
                "priority": other_priority(baseline.priority),
            }
        ).insert()
        self.assertEqual(spoofed.raised_by, PERMS_CUSTOMER)
        self.assertEqual(spoofed.priority, baseline.priority)
        self.assertNotEqual(spoofed.contact, other_contact)

    def test_custom_field_permlevel_governs_customer_access(self):
        """At 8 a customer's value is dropped; at 7 it is fillable at creation, then frozen."""
        from frappe.custom.doctype.custom_field.custom_field import create_custom_field

        fieldname = "custom_perms_admin_set"
        create_custom_field(
            "HD Ticket",
            {
                "fieldname": fieldname,
                "label": "Perms Admin Set",
                "fieldtype": "Data",
                "permlevel": 8,
            },
        )
        try:
            set_default_template_rows(
                [{"fieldname": fieldname, "visible_to": "Agents"}]
            )
            frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
            hidden = frappe.get_doc(
                {**get_ticket_obj(), fieldname: "sneaky value"}
            ).insert()
            self.assertFalse(hidden.get(fieldname))

            # an admin lowers it to the customer-visible level in Customize Form
            frappe.set_user("Administrator")
            set_custom_field_permlevel(fieldname, 7)
            set_default_template_rows(
                [
                    {
                        "fieldname": fieldname,
                        "visible_to": "Everyone",
                        "editable_after_creation": 0,
                    }
                ]
            )
            frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
            visible = frappe.get_doc(
                {**get_ticket_obj(), fieldname: "customer value"}
            ).insert()
            self.assertEqual(visible.get(fieldname), "customer value")

            # fillable only while creating: a later edit is refused
            visible.reload()
            visible.set(fieldname, "changed later")
            with self.assertRaises(frappe.PermissionError):
                visible.save()
            visible.reload()
            self.assertEqual(visible.get(fieldname), "customer value")
        finally:
            frappe.set_user("Administrator")
            frappe.delete_doc(
                "Custom Field",
                frappe.db.get_value(
                    "Custom Field", {"dt": "HD Ticket", "fieldname": fieldname}
                ),
                force=True,
            )
            frappe.clear_cache(doctype="HD Ticket")

    def test_non_default_template_cannot_show_internal_custom_field(self):
        """A sidecar template cannot show a field the site keeps internal."""
        from frappe.custom.doctype.custom_field.custom_field import create_custom_field

        fieldname = "custom_perms_sidecar_internal"
        create_custom_field(
            "HD Ticket",
            {
                "fieldname": fieldname,
                "label": "Perms Sidecar Internal",
                "fieldtype": "Data",
                "permlevel": 8,
            },
        )
        frappe.clear_cache(doctype="HD Ticket")
        try:
            with self.assertRaises(frappe.ValidationError):
                make_template(
                    "Perms Sidecar Show",
                    [{"fieldname": fieldname, "visible_to": "Everyone"}],
                )
            self.assertEqual(get_custom_field_permlevel(fieldname), 8)
        finally:
            frappe.set_user("Administrator")
            frappe.delete_doc(
                "HD Ticket Template",
                "Perms Sidecar Show",
                force=True,
                ignore_missing=True,
            )
            frappe.delete_doc(
                "Custom Field",
                frappe.db.get_value(
                    "Custom Field", {"dt": "HD Ticket", "fieldname": fieldname}
                ),
                force=True,
            )
            frappe.clear_cache(doctype="HD Ticket")

    def test_customer_cannot_set_agent_side_status(self):
        """Replied means an agent answered; a customer may only close."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value("HD Ticket", ticket.name, "status", "Replied")

    def test_customer_cannot_rewrite_feedback_once_rated(self):
        """Held only for portal-raised tickets before; agent-raised ones were revisable."""
        option, other = frappe.get_all(
            "HD Ticket Feedback Option", fields=["name"], limit=2
        )
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.db.set_value(
            "HD Ticket",
            ticket.name,
            {
                "status": "Closed",
                "feedback": option.name,
                "source": "Email",
            },
        )
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value("HD Ticket", ticket.name, "feedback", other.name)

    def test_customer_cannot_rerate_a_resolved_ticket(self):
        option, other = frappe.get_all(
            "HD Ticket Feedback Option", fields=["name"], limit=2
        )
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.db.set_value(
            "HD Ticket", ticket.name, {"status": "Resolved", "feedback": option.name}
        )
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value("HD Ticket", ticket.name, "feedback", other.name)

    def test_customer_cannot_read_form_scripts(self):
        """Agent form scripts carry internal URLs and method names."""
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            frappe.get_list("HD Form Script", fields=["name", "script"])

    def test_portal_ticket_page_never_serves_agent_scripts(self):
        """The portal page decides the audience, not the reader's role."""
        for name, portal, body in (
            ("Perms Portal Script", 1, "PORTAL"),
            ("Perms Agent Script", 0, "AGENT"),
        ):
            frappe.delete_doc("HD Form Script", name, force=True, ignore_missing=True)
            frappe.get_doc(
                {
                    "doctype": "HD Form Script",
                    "name": name,
                    "dt": "HD Ticket",
                    "apply_to": "Form",
                    "enabled": 1,
                    "apply_to_customer_portal": portal,
                    "script": f"function setupForm() {{ return {{}} }} // {body}",
                }
            ).insert()
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        try:
            frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
            customer_view = get_one(ticket.name)
            forced = customer_view.get("_form_script")
            self.assertTrue(any("PORTAL" in s for s in forced))
            self.assertFalse(any("AGENT" in s for s in forced))
            # nowhere else either: the nested template payload used to carry the
            # agent scripts, and checking only the top level is what hid that
            self.assertNotIn("AGENT", frappe.as_json(customer_view))

            # an agent opening the portal gets the portal's scripts too
            frappe.set_user(get_user_by_email(PERMS_AGENT))
            agent_view = get_one(ticket.name).get("_form_script")
            self.assertTrue(any("PORTAL" in s for s in agent_view))
            self.assertFalse(any("AGENT" in s for s in agent_view))
        finally:
            frappe.set_user("Administrator")
            for name in ("Perms Portal Script", "Perms Agent Script"):
                frappe.delete_doc(
                    "HD Form Script", name, force=True, ignore_missing=True
                )

    def test_new_ticket_form_runs_new_page_scripts_for_customers(self):
        """The form cannot set new page and customer portal together, and Field
        Dependency sets new page only, so the portal must load these too."""
        make_form_script(
            self, "Perms New Page Script", "NEW_PAGE", apply_on_new_page=True
        )
        for user in (get_user_by_email(PERMS_CUSTOMER), get_user_by_email(PERMS_AGENT)):
            frappe.set_user(user)
            scripts = get_ticket_form(DEFAULT_TICKET_TEMPLATE)["_form_script"]
            self.assertTrue(any("NEW_PAGE" in s for s in scripts))

    def test_customer_can_submit_feedback(self):
        """The portal sends status, feedback and feedback_extra in a single
        set_value, and the rating is derived here rather than trusted."""
        option = frappe.get_all(
            "HD Ticket Feedback Option", fields=["name", "rating"], limit=1
        )[0]
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        client_set_value(
            "HD Ticket",
            ticket.name,
            {
                "status": "Closed",
                "feedback": option.name,
                "feedback_extra": "Thanks for the help",
            },
        )
        frappe.set_user("Administrator")
        saved = frappe.db.get_value(
            "HD Ticket",
            ticket.name,
            ["status", "feedback", "feedback_extra", "feedback_rating"],
            as_dict=True,
        )
        self.assertEqual(saved.status, "Closed")
        self.assertEqual(saved.feedback, option.name)
        self.assertEqual(saved.feedback_extra, "Thanks for the help")
        self.assertEqual(saved.feedback_rating, option.rating)

    def test_customer_cannot_set_own_feedback_rating(self):
        """feedback_rating is derived from feedback, never accepted raw."""
        ticket = make_ticket(raised_by=PERMS_CUSTOMER)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        with self.assertRaises(frappe.PermissionError):
            client_set_value("HD Ticket", ticket.name, "feedback_rating", 1)

    def test_internal_field_not_exposable_via_template(self):
        """Marking an internal standard field visible is rejected loudly:
        `key` authenticates the guest feedback flow."""
        with self.assertRaises(frappe.ValidationError):
            set_default_template_rows([{"fieldname": "key", "visible_to": "Everyone"}])
        self.assertEqual(ticket_field_permlevel("key"), 8)
        # listing it hidden, for the agent form, stays allowed
        set_default_template_rows([{"fieldname": "key", "visible_to": "Agents"}])
        self.assertEqual(ticket_field_permlevel("key"), 8)

    def test_secret_field_never_exposable_via_template(self):
        """`key` authenticates guest feedback links. Even an admin lowering
        its level in Customize Form must not make it showable."""
        frappe.make_property_setter(
            {
                "doctype": "HD Ticket",
                "fieldname": "key",
                "property": "permlevel",
                "value": "7",
                "property_type": "Int",
            }
        )
        frappe.clear_cache(doctype="HD Ticket")
        try:
            self.assertEqual(ticket_field_permlevel("key"), 7)
            with self.assertRaises(frappe.ValidationError):
                set_default_template_rows(
                    [{"fieldname": "key", "visible_to": "Everyone"}]
                )
        finally:
            frappe.db.delete(
                "Property Setter",
                {
                    "doc_type": "HD Ticket",
                    "field_name": "key",
                    "property": "permlevel",
                },
            )
            frappe.clear_cache(doctype="HD Ticket")

    def test_system_set_field_not_exposable_via_template(self):
        """Showing sla would offer a picker the server throws away; hidden is fine."""
        with self.assertRaises(frappe.ValidationError):
            set_default_template_rows([{"fieldname": "sla", "visible_to": "Everyone"}])
        set_default_template_rows([{"fieldname": "sla", "visible_to": "Agents"}])

    def test_portal_activity_stamps_last_customer_response(self):
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc(get_ticket_obj()).insert()
        ticket.reload()
        self.assertTrue(ticket.last_customer_response)

        frappe.set_user("Administrator")
        frappe.db.set_value("HD Ticket", ticket.name, "last_customer_response", None)
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc("HD Ticket", ticket.name)
        ticket.create_communication_via_contact("customer follow-up")
        self.assertTrue(
            frappe.db.get_value("HD Ticket", ticket.name, "last_customer_response")
        )

    def test_visible_field_fillable_only_while_creating(self):
        """A standard field the default template shows can be filled on the
        creation form; unticked, an edit afterwards is refused."""
        set_default_template_rows(
            [
                {
                    "fieldname": "priority",
                    "visible_to": "Everyone",
                    "editable_after_creation": 0,
                }
            ]
        )
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        default_priority = frappe.get_doc(get_ticket_obj()).insert().priority
        chosen = other_priority(default_priority)
        ticket = frappe.get_doc({**get_ticket_obj(), "priority": chosen}).insert()
        self.assertEqual(ticket.priority, chosen)

        ticket.reload()
        ticket.priority = other_priority(chosen)
        with self.assertRaises(frappe.PermissionError):
            ticket.save()
        ticket.reload()
        self.assertEqual(ticket.priority, chosen)

    def test_response_stamp_not_fillable_at_creation(self):
        """`first_responded_on` is server-stamped, so a customer-supplied
        value at creation is dropped."""
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc(
            {**get_ticket_obj(), "first_responded_on": now_datetime()}
        ).insert()
        self.assertFalse(ticket.first_responded_on)

    def test_site_permlevel_not_fillable_at_creation(self):
        """Only levels 0 and 7 are creation-fillable; a field moved
        to a site-owned level (1-6) after the template save is not."""
        from frappe.custom.doctype.property_setter.property_setter import (
            make_property_setter,
        )

        set_default_template_rows([{"fieldname": "priority", "visible_to": "Everyone"}])
        make_property_setter("HD Ticket", "priority", "permlevel", 3, "Int")
        frappe.clear_cache(doctype="HD Ticket")
        try:
            frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
            baseline_priority = frappe.get_doc(get_ticket_obj()).insert().priority
            ticket = frappe.get_doc(
                {**get_ticket_obj(), "priority": other_priority(baseline_priority)}
            ).insert()
            self.assertEqual(ticket.priority, baseline_priority)
        finally:
            frappe.set_user("Administrator")
            frappe.db.delete(
                "Property Setter",
                {
                    "doc_type": "HD Ticket",
                    "field_name": "priority",
                    "property": "permlevel",
                },
            )
            frappe.clear_cache(doctype="HD Ticket")

    def test_customer_cannot_read_internal_fields(self):
        internal = ("agreement_status", "last_agent_response", "key")
        # the portal SLA card needs sla to render at all: it gates on it
        display = ("priority", "raised_by", "response_by", "resolution_by", "sla")

        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc(get_ticket_obj()).insert()
        # stripped fields are gone entirely, name included
        data = get_one(ticket.name)
        for field in internal:
            self.assertNotIn(field, data)
        for field in display:
            self.assertTrue(data.get(field))

        # framework read paths strip permlevel-8 values for customers
        stripped = client_get("HD Ticket", name=ticket.name)
        self.assertFalse(stripped.get("agreement_status"))
        self.assertTrue(stripped.get("sla"))
        self.assertTrue(stripped.get("response_by"))

        # the creation response carries what the customer may read, nothing internal
        created = new(get_ticket_obj())
        self.assertEqual(created["raised_by"], PERMS_CUSTOMER)
        for field in internal:
            self.assertNotIn(field, created)

        frappe.set_user(get_user_by_email(PERMS_AGENT))
        self.assertTrue(get_one(ticket.name).get("agreement_status"))

    def test_sla_output_not_fillable_at_creation(self):
        """SLA outputs are readable, but the engine owns their values and recomputes them."""
        supplied = "2000-01-01 00:00:00"
        frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
        ticket = frappe.get_doc({**get_ticket_obj(), "response_by": supplied}).insert()
        self.assertTrue(ticket.response_by)
        self.assertNotEqual(str(ticket.response_by), supplied)

    def test_customer_spoof_rejected_without_auto_set_customer(self):
        """The contact-customer link check must not depend on the auto-set toggle."""
        create_customer("Perms Unlinked Corp")
        setting = "auto_set_customer_from_contact"
        original = frappe.db.get_single_value("HD Settings", setting)
        frappe.db.set_single_value("HD Settings", setting, 0)
        try:
            frappe.set_user(get_user_by_email(PERMS_CUSTOMER))
            with self.assertRaises(frappe.ValidationError):
                frappe.get_doc(
                    {**get_ticket_obj(), "customer": "Perms Unlinked Corp"}
                ).insert()
        finally:
            frappe.set_user("Administrator")
            frappe.db.set_single_value("HD Settings", setting, original)
            frappe.delete_doc("HD Customer", "Perms Unlinked Corp", force=True)


class TestTicketSource(IntegrationTestCase):
    def test_only_email_tickets_are_acknowledged(self):
        acknowledge = "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.HDTicket.send_acknowledgement_email"
        with (
            change_settings("HD Settings", {"send_acknowledgement_email": 1}),
            patch(acknowledge) as sent,
        ):
            make_ticket(source="Portal")
            sent.assert_not_called()
            make_ticket()
            sent.assert_called_once()

    def test_agent_raised_ticket_counts_as_portal(self):
        email = f"source.agent.{frappe.generate_hash(length=6)}@example.com"
        with self.set_user(create_agent(email).name):
            ticket = new({"subject": "Raised by an agent", "description": "x"})
        self.assertEqual(ticket["source"], "Portal")

    def test_patch_backfills_source_from_the_old_column(self):
        if not frappe.db.has_column("HD Ticket", "via_customer_portal"):
            self.skipTest("site was installed after the column was dropped")
        old_portal, blank, portal = (
            make_ticket(),
            make_ticket(),
            make_ticket(source="Portal"),
        )
        Ticket = frappe.qb.DocType("HD Ticket")
        frappe.qb.update(Ticket).set(Ticket.via_customer_portal, 1).where(
            Ticket.name == old_portal.name
        ).run()
        frappe.db.set_value("HD Ticket", blank.name, "source", "")

        for _run in range(2):
            set_ticket_source.execute()
            self.assertEqual(
                self.source_of(old_portal, blank, portal), ["Portal", "Email", "Portal"]
            )

    def test_patch_runs_without_the_old_column(self):
        blank = make_ticket()
        frappe.db.set_value("HD Ticket", blank.name, "source", None)
        with patch.object(frappe.db, "has_column", return_value=False):
            set_ticket_source.execute()
        self.assertEqual(self.source_of(blank), ["Email"])

    def test_patch_moves_saved_view_filters_to_source(self):
        as_dict = self.make_view({"via_customer_portal": 1, "status": "Open"})
        as_list = self.make_view(
            [["HD Ticket", "via_customer_portal", "!=", "No"]],
            "via_customer_portal desc",
        )
        set_ticket_source.execute()

        as_dict.reload()
        as_list.reload()
        self.assertEqual(
            frappe.parse_json(as_dict.filters), {"source": "Portal", "status": "Open"}
        )
        self.assertEqual(
            frappe.parse_json(as_list.filters), [["HD Ticket", "source", "!=", "Email"]]
        )
        self.assertEqual(as_list.order_by, "source desc")
        frappe.get_list(
            "HD Ticket", filters=frappe.parse_json(as_dict.filters), limit=1
        )

    def test_patch_moves_sla_and_assignment_conditions_to_source(self):
        portal, email = make_ticket(source="Portal"), make_ticket()
        old_json = frappe.as_json([[OLD_FIELD, "==", "Yes"]])
        sla = make_sla(f"Old portal SLA {frappe.generate_hash(length=6)}", "doc.status")
        frappe.db.set_value(
            sla.doctype,
            sla.name,
            {"condition": f"doc.{OLD_FIELD}", "condition_json": old_json},
        )
        rule = make_assignment_rule(f"Old portal rule {portal.name}", "HD Ticket")
        frappe.db.set_value(
            "Assignment Rule",
            rule,
            {
                "assign_condition": f"{OLD_FIELD} and status == 'Open'",
                "assign_condition_json": old_json,
                "unassign_condition": f"not {OLD_FIELD}",
                "close_condition": f"doc.get('{OLD_FIELD}') or doc.{OLD_FIELD} in (1,)",
            },
        )
        set_ticket_source.execute()

        sla.reload()
        rule = frappe.get_doc("Assignment Rule", rule)
        self.assertTrue(frappe.safe_eval(sla.condition, None, get_context(portal)))
        self.assertFalse(frappe.safe_eval(sla.condition, None, get_context(email)))
        self.assertEqual(
            frappe.parse_json(sla.condition_json), [["source", "==", "Portal"]]
        )
        self.assertTrue(rule.safe_eval("assign_condition", portal.as_dict()))
        self.assertFalse(rule.safe_eval("unassign_condition", portal.as_dict()))
        self.assertTrue(rule.safe_eval("unassign_condition", email.as_dict()))
        self.assertEqual(rule.assign_condition_json, sla.condition_json)
        self.assertEqual(
            rule.close_condition, f"doc.get('{OLD_FIELD}') or doc.{OLD_FIELD} in (1,)"
        )

    def test_customer_quick_filters_hide_agent_only_fields(self):
        fields = get_quick_filters("HD Ticket", show_customer_portal_fields=True)
        names = [field["name"] for field in fields]
        self.assertNotIn("customer", names)
        self.assertNotIn("source", names)

    @staticmethod
    def make_view(filters: dict | list, order_by: str = "modified desc"):
        return frappe.get_doc(
            {
                "doctype": "HD View",
                "label": f"Old portal view {frappe.generate_hash(length=6)}",
                "dt": "HD Ticket",
                "type": "list",
                "filters": frappe.as_json(filters),
                "order_by": order_by,
            }
        ).insert()

    @staticmethod
    def source_of(*tickets) -> list[str]:
        return [frappe.db.get_value("HD Ticket", t.name, "source") for t in tickets]


class TestTicketAccess(IntegrationTestCase):
    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def allow_anyone_to_create_tickets(self, value: int) -> None:
        settings = frappe.get_doc("HD Settings")
        settings.allow_anyone_to_create_tickets = value
        settings.save()

    def guest_permission_rows(self) -> list[dict]:
        return frappe.get_all(
            "Custom DocPerm",
            filters={"parent": "HD Ticket", "role": "Guest"},
            fields=["read", "write", "create", "if_owner"],
        )

    def test_guests_create_tickets_and_open_none(self):
        self.allow_anyone_to_create_tickets(1)
        self.assertEqual(
            self.guest_permission_rows(),
            [{"read": 0, "write": 0, "create": 1, "if_owner": 0}],
        )

        frappe.set_user("Guest")
        # every ticket raised without login is owned by Guest
        ticket = frappe.get_doc(
            doctype="HD Ticket",
            subject="Raised without login",
            description="Please help",
            raised_by="visitor@example.com",
        ).insert()
        self.assertEqual(ticket.owner, "Guest")
        self.assertEqual(frappe.session.user, "Guest")
        # what the create call answers with
        self.assertEqual(
            ticket.copy_with_fieldlevel_read_permissions().subject,
            "Raised without login",
        )
        for ptype in ("read", "write", "delete"):
            self.assertFalse(frappe.has_permission("HD Ticket", ptype, doc=ticket.name))
        with self.assertRaises(frappe.PermissionError):
            client_get("HD Ticket", ticket.name)
        with self.assertRaises(frappe.PermissionError):
            frappe.get_list("HD Ticket")
        self.assertEqual(permission_query("Guest"), "1=0")

    def test_an_agent_manager_toggles_guest_ticket_creation(self):
        manager = create_agent(unique_email("guest-toggle-manager")).name
        frappe.get_doc("User", manager).add_roles("Agent Manager")
        self.assertNotIn("System Manager", frappe.get_roles(manager))

        frappe.set_user(manager)
        for value in (1, 0, 1):
            self.allow_anyone_to_create_tickets(value)
        self.assertEqual(len(self.guest_permission_rows()), 1)
        self.allow_anyone_to_create_tickets(0)
        self.assertFalse(self.guest_permission_rows())

    def test_guest_permission_patch_leaves_one_create_only_row(self):
        from helpdesk.patches.restrict_guest_ticket_permission import execute

        self.allow_anyone_to_create_tickets(1)
        # as older versions left it: read and write if owner, one row per save
        row = frappe.get_all(
            "Custom DocPerm", {"parent": "HD Ticket", "role": "Guest"}, pluck="name"
        )[0]
        frappe.db.set_value(
            "Custom DocPerm", row, {"read": 1, "write": 1, "if_owner": 1}
        )
        frappe.copy_doc(frappe.get_doc("Custom DocPerm", row)).db_insert()

        execute()
        self.assertEqual(
            self.guest_permission_rows(),
            [{"read": 0, "write": 0, "create": 1, "if_owner": 0}],
        )

        frappe.db.set_single_value("HD Settings", "allow_anyone_to_create_tickets", 0)
        execute()
        self.assertFalse(self.guest_permission_rows())

    def test_customer_opens_a_ticket_whose_email_differs_only_by_case(self):
        email = unique_email("cased-customer")
        user = frappe.get_doc(
            doctype="User", email=email, first_name="Cased", send_welcome_email=0
        )
        user.flags.email_as_id = True
        user.insert()
        user.add_roles("HD Customer")
        raised = make_ticket(raised_by=unique_email("someone-else"))
        raised.db_set({"raised_by": email.upper(), "contact": None})
        owned = make_ticket(raised_by=unique_email("someone-else"))
        owned.db_set({"owner": email.upper(), "contact": None})

        frappe.set_user(user.name)
        self.assertEqual(
            set(frappe.get_list("HD Ticket", pluck="name")), {raised.name, owned.name}
        )
        for ticket in (raised, owned):
            self.assertTrue(frappe.has_permission("HD Ticket", "read", doc=ticket.name))

    def test_agent_lists_the_tickets_of_a_customer_they_manage(self):
        def customer_agent(prefix: str) -> tuple[str, str]:
            email = unique_email(prefix)
            agent_user = create_agent(email).name
            contact = create_contact(prefix, email, user=False)["contact"]
            frappe.db.set_value("Contact", contact, "user", agent_user)
            return agent_user, contact

        manager, manager_contact = customer_agent("managing-agent")
        member, member_contact = customer_agent("member-agent")
        customer = create_customer(
            "Managed By An Agent",
            contacts=[
                {"contact_name": manager_contact, "is_manager": 1},
                {"contact_name": member_contact, "is_manager": 0},
            ],
        )
        make_team("Team Of Neither Agent")
        ticket = make_ticket(agent_group="Team Of Neither Agent", raised_by=non_agent)
        ticket.db_set("customer", customer.name)
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)

        # the list and the document check agree for both
        for agent_user, allowed in ((manager, True), (member, False)):
            frappe.set_user(agent_user)
            self.assertEqual(has_permission(ticket.reload()), allowed)
            listed = ticket.name in frappe.get_list("HD Ticket", pluck="name")
            self.assertEqual(listed, allowed)

# Copyright (c) 2022, Frappe Technologies and Contributors
# See license.txt

from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe
from frappe.client import set_value as client_set_value
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime, get_system_timezone, now_datetime

from helpdesk.api.auth import get_user
from helpdesk.api.working_hours import get_agents, update_agents
from helpdesk.helpdesk.doctype.hd_agent.hd_agent import (
    HDAgent,
    reset_expired_availability,
    update_agent_role,
)
from helpdesk.patches.name_agents_after_users import execute as name_agents_after_users
from helpdesk.test_utils import (
    create_user,
    linked_hours,
    make_agent,
    make_team,
    make_ticket,
    make_working_hours_from_rows,
    set_agent_availability,
    set_agent_status_enabled,
    weekday_rows,
)
from helpdesk.utils import is_agent_manager


class TestHDAgent(IntegrationTestCase):
    def setUp(self):
        # Frappe only resets the session user per class, so tests that switch user
        # leak into every later one. Reset both ends, as the rest of the suite does.
        frappe.set_user("Administrator")
        self.test_user = make_agent("test_user@test.com", first_name="Test User")
        # Rollback is per-class, so availability leaks between tests. Reset to a
        # known status or "did this change?" assertions depend on test order.
        set_agent_availability(self.test_user, "Active")

    def tearDown(self):
        frappe.set_user("Administrator")

    def _disable_status(self, status: str):
        set_agent_status_enabled(status, 0)
        self.addCleanup(set_agent_status_enabled, status, 1)

    def _set_availability_as(self, user: str, agent: str, availability: str):
        """Submit the payload agentStatus.ts sends, as `user`."""
        frappe.set_user(user)
        return client_set_value(
            doctype="HD Agent",
            name=agent,
            fieldname="availability",
            value=availability,
        )

    # a new agent starts on the default from HD Settings
    def test_a_deactivated_agent_record_keeps_administrator_a_manager(self):
        make_agent("Administrator")
        frappe.db.set_value("HD Agent", "Administrator", "is_active", 0)

        self.assertTrue(is_agent_manager("Administrator"))

    def test_new_agent_defaults_to_configured_status(self):
        agent = make_agent("defaults_active@test.com", first_name="Defaults Active")

        self.assertEqual(
            frappe.db.get_value("HD Agent", agent, "availability"), "Active"
        )

    def test_unauthorized_role_update(self):
        frappe.set_user(self.test_user)

        with self.assertRaises(frappe.PermissionError):
            update_agent_role(self.test_user, "System Manager")

    # saving an HD Agent grants its user the Agent role, so only managers may create one
    def test_agent_cannot_make_another_user_an_agent(self):
        user = create_user("not_an_agent@test.com").name
        frappe.set_user(self.test_user)

        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(
                {"doctype": "HD Agent", "user": user, "agent_name": "x"}
            ).insert()

        self.assertNotIn("Agent", frappe.get_roles(user))

    # the frontend now writes this straight through frappe.client.set_value, so a
    # plain agent must be able to save their own record without elevated rights
    def test_availability_reaches_desk_users_only(self):
        # the event names agents; the website room reaches portal sockets
        agent = frappe.get_doc("HD Agent", self.test_user)
        agent.availability = "Away"
        with patch("frappe.publish_realtime") as publish:
            agent.save()
        rooms = [
            call.kwargs["room"]
            for call in publish.call_args_list
            if call.args[0] == "agent_availability_updated"
        ]
        self.assertEqual(rooms, ["all"])

    def test_agent_can_set_own_availability(self):
        frappe.set_user(self.test_user)

        agent = frappe.get_doc("HD Agent", self.test_user)
        agent.availability = "Away"
        agent.save()

        stored = frappe.db.get_value(
            "HD Agent",
            {"user": self.test_user},
            ["availability", "availability_changed_on"],
            as_dict=True,
        )
        self.assertEqual(stored.availability, "Away")
        self.assertIsNotNone(stored.availability_changed_on)

    # the exact payload desk/src/stores/agentStatus.ts now submits
    def test_client_set_value_updates_availability(self):
        self._set_availability_as(self.test_user, self.test_user, "Away")

        self.assertEqual(
            frappe.db.get_value("HD Agent", self.test_user, "availability"), "Away"
        )

    # HD Agent grants the Agent role blanket write, so without the has_permission
    # hook any agent could flip a colleague's status through client.set_value
    def test_agent_cannot_set_another_agents_availability(self):
        other = make_agent("other_agent@test.com", first_name="Other Agent")

        with self.assertRaises(frappe.PermissionError):
            self._set_availability_as(self.test_user, other, "Away")

        self.assertEqual(
            frappe.db.get_value("HD Agent", other, "availability"), "Active"
        )

    # managers still administer everyone — the Agents settings page depends on it
    def test_manager_can_set_another_agents_availability(self):
        other = make_agent("managed_agent@test.com", first_name="Managed Agent")
        # known starting point, so the write below is a real change
        set_agent_availability(other, "Active")
        manager = make_agent("agent_manager@test.com", first_name="Agent Manager")
        frappe.get_doc("User", manager).add_roles("Agent Manager")

        self._set_availability_as(manager, other, "Away")

        self.assertEqual(frappe.db.get_value("HD Agent", other, "availability"), "Away")
        # the stamp is what lets a login tell someone else changed it
        self.assertEqual(
            frappe.db.get_value("HD Agent", other, "availability_changed_by"), manager
        )

    # reads stay open — presence dots and assignment pickers list every agent
    def test_agent_can_still_read_another_agent(self):
        other = make_agent("readable_agent@test.com", first_name="Readable Agent")
        frappe.set_user(self.test_user)

        self.assertTrue(frappe.has_permission("HD Agent", "read", doc=other))
        self.assertFalse(frappe.has_permission("HD Agent", "write", doc=other))

    # an availability that is not a configured HD Agent Status is rejected
    def test_availability_rejects_unknown_status(self):
        with self.assertRaises(frappe.ValidationError):
            set_agent_availability(self.test_user, "Not A Status")

    # a status that exists but is disabled is rejected too — the Link field alone
    # does not filter on `enable`, so the controller has to
    def test_availability_rejects_disabled_status(self):
        self._disable_status("Unavailable")

        with self.assertRaises(frappe.ValidationError):
            set_agent_availability(self.test_user, "Unavailable")

    # an agent already on a since-disabled status can still save other fields
    def test_disabled_status_does_not_block_unrelated_save(self):
        agent = set_agent_availability(self.test_user, "Unavailable")
        self._disable_status("Unavailable")

        agent.reload()
        agent.is_active = 0
        agent.save(ignore_permissions=True)

        self.assertEqual(
            frappe.db.get_value("HD Agent", agent.name, "availability"), "Unavailable"
        )

    # every write path broadcasts, so the desk form and the portal stay in sync
    def test_availability_change_is_published(self):
        with patch(
            "helpdesk.helpdesk.doctype.hd_agent.hd_agent.publish_event"
        ) as publish:
            agent = set_agent_availability(self.test_user, "Away")

        publish.assert_called_once()
        event, kwargs = publish.call_args[0][0], publish.call_args[1]
        self.assertEqual(event, "agent_availability_updated")
        self.assertEqual(kwargs["data"]["agent"], agent.name)
        self.assertEqual(kwargs["data"]["availability"], "Away")
        # the client uses this to tell its own change from one made for it
        self.assertEqual(kwargs["data"]["changed_by"], frappe.session.user)

    def test_save_without_availability_change_is_not_published(self):
        set_agent_availability(self.test_user, "Away")
        agent = frappe.get_doc("HD Agent", {"user": self.test_user})

        with patch(
            "helpdesk.helpdesk.doctype.hd_agent.hd_agent.publish_event"
        ) as publish:
            agent.is_active = 0
            agent.save(ignore_permissions=True)

        publish.assert_not_called()

    def test_inserting_an_agent_is_not_published(self):
        # a fresh email: make_agent skips an agent that already exists
        email = f"{frappe.generate_hash(length=8)}@test.com"
        with patch(
            "helpdesk.helpdesk.doctype.hd_agent.hd_agent.publish_event"
        ) as publish:
            make_agent(email)

        publish.assert_not_called()

    # the session payload (auth.get_user) carries the agent's current status, so
    # the frontend seeds availability without a dedicated round-trip
    def test_get_user_includes_availability(self):
        set_agent_availability(self.test_user, "Away")
        frappe.set_user(self.test_user)

        result = get_user()

        self.assertEqual(result["availability"], "Away")
        self.assertIsNotNone(result["availability_changed_on"])
        self.assertEqual(result["availability_changed_by"], "Administrator")

    def _in_an_hour(self) -> str:
        return str(add_to_date(now_datetime(), hours=1))

    def _expires_on(self, agent: str):
        return frappe.db.get_value("HD Agent", agent, "availability_expires_on")

    def test_status_timer_must_be_in_the_future(self):
        past = str(add_to_date(now_datetime(), minutes=-1))

        with self.assertRaises(frappe.ValidationError):
            set_agent_availability(self.test_user, "Away", past)

    def _assert_expires_at(self, agent: str, expected):
        stored = get_datetime(self._expires_on(agent)).replace(microsecond=0)
        self.assertEqual(stored, get_datetime(expected).replace(microsecond=0))

    def _end_of_today(self, agent: str):
        return frappe.get_doc("HD Agent", agent).get_end_of_today()

    # a new status starts on an end-of-day timer instead of inheriting the old one
    def test_status_change_resets_the_timer_to_end_of_today(self):
        set_agent_availability(self.test_user, "Away", self._in_an_hour())
        agent = frappe.get_doc("HD Agent", self.test_user)
        agent.availability = "Unavailable"
        agent.save(ignore_permissions=True)

        self._assert_expires_at(self.test_user, self._end_of_today(self.test_user))

    # the exact payload agentStatus.ts submits for a status change
    def test_client_set_value_status_change_defaults_to_end_of_today(self):
        self._set_availability_as(self.test_user, self.test_user, "Away")

        self._assert_expires_at(self.test_user, self._end_of_today(self.test_user))

    # a timer sent with the status wins over the default
    def test_status_change_keeps_a_timer_sent_with_it(self):
        in_an_hour = self._in_an_hour()
        set_agent_availability(self.test_user, "Away", in_an_hour)

        self._assert_expires_at(self.test_user, in_an_hour)

    # end of today is on the agent's clock, then stored in system time
    def test_end_of_today_follows_the_agent_time_zone(self):
        frappe.db.set_value("User", self.test_user, "time_zone", "Pacific/Kiritimati")
        self.addCleanup(frappe.db.set_value, "User", self.test_user, "time_zone", None)

        end = frappe.get_doc("HD Agent", self.test_user).get_end_of_today()

        local_end = end.replace(tzinfo=ZoneInfo(get_system_timezone())).astimezone(
            ZoneInfo("Pacific/Kiritimati")
        )
        self.assertEqual(
            (local_end.hour, local_end.minute, local_end.second), (23, 59, 59)
        )

    # the timer resets to the default, so the default itself never has one
    def test_default_status_never_keeps_a_timer(self):
        set_agent_availability(self.test_user, "Active", self._in_an_hour())

        self.assertIsNone(self._expires_on(self.test_user))

    # the exact payload agentStatus.ts submits for a timer-only change
    def test_client_set_value_sets_only_the_timer(self):
        set_agent_availability(self.test_user, "Away")
        frappe.set_user(self.test_user)

        client_set_value(
            doctype="HD Agent",
            name=self.test_user,
            fieldname={"availability_expires_on": self._in_an_hour()},
        )

        self.assertEqual(
            frappe.db.get_value("HD Agent", self.test_user, "availability"), "Away"
        )
        # the session payload seeds the clock button without another request
        self.assertIsNotNone(get_user()["availability_expires_on"])

    # other tabs and devices have to see a timer-only change too
    def test_timer_change_is_published(self):
        agent = set_agent_availability(self.test_user, "Away")

        with patch(
            "helpdesk.helpdesk.doctype.hd_agent.hd_agent.publish_event"
        ) as publish:
            agent.availability_expires_on = self._in_an_hour()
            agent.save(ignore_permissions=True)

        publish.assert_called_once()
        self.assertEqual(
            publish.call_args[1]["data"]["availability_expires_on"],
            agent.availability_expires_on,
        )

    def test_expired_status_resets_to_default(self):
        expired = make_agent("expired_status@test.com", first_name="Expired")
        running = make_agent("running_status@test.com", first_name="Running")
        set_agent_availability(expired, "Away", self._in_an_hour())
        set_agent_availability(running, "Away", self._in_an_hour())
        self._expire_timer(expired)

        reset_expired_availability()

        self.assertEqual(
            frappe.db.get_value("HD Agent", expired, "availability"), "Active"
        )
        self.assertIsNone(self._expires_on(expired))
        # a timer that has not run out is left alone
        self.assertEqual(
            frappe.db.get_value("HD Agent", running, "availability"), "Away"
        )
        self.assertIsNotNone(self._expires_on(running))

    def _expire_timer(self, agent: str):
        # skip validation, a past timer can only come from time passing
        frappe.db.set_value(
            "HD Agent",
            agent,
            "availability_expires_on",
            add_to_date(now_datetime(), minutes=-1),
        )

    # the scheduler queries first and loads later; a status picked in between
    # has no timer and must survive
    def test_expiry_skips_a_status_changed_since_the_query(self):
        set_agent_availability(self.test_user, "Unavailable")

        frappe.get_doc("HD Agent", self.test_user).expire_availability()

        self.assertEqual(
            frappe.db.get_value("HD Agent", self.test_user, "availability"),
            "Unavailable",
        )

    # the agent set the timer, so the reset must not read as someone else's
    def test_expiry_is_credited_to_the_agent(self):
        set_agent_availability(self.test_user, "Away", self._in_an_hour())
        self._expire_timer(self.test_user)

        with patch(
            "helpdesk.helpdesk.doctype.hd_agent.hd_agent.publish_event"
        ) as publish:
            reset_expired_availability()

        self.assertEqual(
            frappe.db.get_value("HD Agent", self.test_user, "availability_changed_by"),
            self.test_user,
        )
        self.assertEqual(publish.call_args[1]["data"]["changed_by"], self.test_user)

    def test_one_failing_expiry_does_not_block_the_rest(self):
        failing = make_agent("failing_status@test.com", first_name="Failing")
        set_agent_availability(failing, "Away", self._in_an_hour())
        set_agent_availability(self.test_user, "Away", self._in_an_hour())
        self._expire_timer(failing)
        self._expire_timer(self.test_user)
        original = HDAgent.reset_availability

        def reset_or_fail(agent):
            if agent.name == failing:
                raise frappe.ValidationError
            original(agent)

        with (
            patch.object(HDAgent, "reset_availability", reset_or_fail),
            patch("helpdesk.helpdesk.doctype.hd_agent.hd_agent.frappe.log_error"),
        ):
            reset_expired_availability()

        self.assertEqual(
            frappe.db.get_value("HD Agent", self.test_user, "availability"), "Active"
        )
        self.assertEqual(
            frappe.db.get_value("HD Agent", failing, "availability"), "Away"
        )

    # "Clear now" moves the agent to this, without another request
    def test_get_user_includes_default_agent_status(self):
        frappe.set_user(self.test_user)

        self.assertEqual(
            get_user()["default_agent_status"],
            frappe.db.get_single_value("HD Settings", "default_agent_status"),
        )

    def _make_assignment_rule(self, team_name: str, members: list[str], rule: str):
        team = make_team(team_name, members)
        assignment_rule = frappe.get_doc("Assignment Rule", team.assignment_rule)
        if assignment_rule.rule != rule:
            assignment_rule.rule = rule
            assignment_rule.save(ignore_permissions=True)
            team.reload()
            team.save(ignore_permissions=True)
            assignment_rule.reload()
        assignment_rule.last_user = None
        return assignment_rule

    def test_round_robin_without_users_assigns_nobody(self):
        agent = make_agent("rr_only@test.com", first_name="RR Only")
        assignment_rule = self._make_assignment_rule(
            "Test AR Empty", [agent], "Round Robin"
        )
        assignment_rule.users = []

        self.assertIsNone(assignment_rule.get_user(make_ticket(subject="RR empty")))

    # Round Robin: away user is skipped, next user in list is picked
    def test_round_robin_skips_away_agent(self):
        active_user = make_agent("rr_active@test.com", first_name="RR Active")
        away_user = make_agent("rr_away@test.com", first_name="RR Away")
        set_agent_availability(active_user, "Active")
        set_agent_availability(away_user, "Away")

        assignment_rule = self._make_assignment_rule(
            "Test AR Round Robin", [away_user, active_user], "Round Robin"
        )

        picked = assignment_rule.get_user(make_ticket(subject="RR skip away"))

        self.assertEqual(picked, active_user)

    # Away agent is preferred over an Unavailable one if no Active is available
    def test_round_robin_prefers_away_over_unavailable(self):
        away_user = make_agent("rr_away_over_unavail@test.com", first_name="RR Away")
        unavailable_user = make_agent(
            "rr_unavailable@test.com", first_name="RR Unavailable"
        )
        set_agent_availability(away_user, "Away")
        set_agent_availability(unavailable_user, "Unavailable")

        assignment_rule = self._make_assignment_rule(
            "Test AR Away Over Unavailable",
            [unavailable_user, away_user],
            "Round Robin",
        )

        picked = assignment_rule.get_user(
            make_ticket(subject="RR away over unavailable")
        )

        self.assertEqual(picked, away_user)

    # A custom status under the Away category is tiered as away, not active
    def test_round_robin_uses_category_not_status_name(self):
        if not frappe.db.exists("HD Agent Status", "Lunch"):
            frappe.get_doc(
                {
                    "doctype": "HD Agent Status",
                    "agent_status": "Lunch",
                    "category": "Away",
                    "enabled": 1,
                    "status_order": 5,
                }
            ).insert()

        active_user = make_agent("cat_active@test.com", first_name="Cat Active")
        lunch_user = make_agent("cat_lunch@test.com", first_name="Cat Lunch")
        set_agent_availability(active_user, "Active")
        set_agent_availability(lunch_user, "Lunch")

        assignment_rule = self._make_assignment_rule(
            "Test AR Category Away", [lunch_user, active_user], "Round Robin"
        )

        picked = assignment_rule.get_user(make_ticket(subject="RR category away"))

        self.assertEqual(picked, active_user)

    # Load Balancing: away user is excluded from the candidate pool
    def test_load_balancing_skips_away_agent(self):
        active_user = make_agent("lb_active@test.com", first_name="LB Active")
        away_user = make_agent("lb_away@test.com", first_name="LB Away")
        set_agent_availability(active_user, "Active")
        set_agent_availability(away_user, "Away")

        assignment_rule = self._make_assignment_rule(
            "Test AR Load Balancing", [away_user, active_user], "Load Balancing"
        )

        picked = assignment_rule.get_user(make_ticket(subject="LB skip away"))

        self.assertEqual(picked, active_user)

    # Weighted Distribution: away user is removed from the weighted pool
    def test_weighted_distribution_skips_away_agent(self):
        active_user = make_agent("wd_active@test.com", first_name="WD Active")
        away_user = make_agent("wd_away@test.com", first_name="WD Away")
        set_agent_availability(active_user, "Active")
        set_agent_availability(away_user, "Away")

        assignment_rule = self._make_assignment_rule(
            "Test AR Weighted", [away_user, active_user], "Weighted Distribution"
        )

        picked_users = {
            assignment_rule.get_user(make_ticket(subject=f"WD skip away {i}"))
            for i in range(5)
        }

        self.assertEqual(picked_users, {active_user})

    def test_assignment_rule_falls_back_when_all_agents_are_away(self):
        """If every member is Away, still assign rather than leave the ticket orphaned."""
        first_user = make_agent("ar_all_away_1@test.com", first_name="All Away 1")
        second_user = make_agent("ar_all_away_2@test.com", first_name="All Away 2")
        set_agent_availability(first_user, "Away")
        set_agent_availability(second_user, "Away")

        team = make_team("Test AR All Away", [first_user, second_user])
        assignment_rule = frappe.get_doc("Assignment Rule", team.assignment_rule)
        assignment_rule.last_user = None

        picked = assignment_rule.get_user(make_ticket(subject="AR all away"))

        self.assertIn(picked, {first_user, second_user})

    # Based on field: test to check if assignment rule ignores away status and assigns as per document field value
    def test_based_on_field_ignores_away_filter(self):
        away_user = make_agent("bf_away@test.com", first_name="BF Away")
        set_agent_availability(away_user, "Away")

        assignment_rule = self._make_assignment_rule(
            "Test AR Based on Field", [away_user], "Round Robin"
        )
        assignment_rule.rule = "Based on Field"
        assignment_rule.field = "raised_by"
        assignment_rule.save(ignore_permissions=True)

        ticket = make_ticket(subject="BF ignore away", raised_by=away_user)

        self.assertEqual(assignment_rule.get_user(ticket), away_user)

    # Manual assignment: backend must allow assigning an Away agent
    def test_manual_assignment_allows_away_agent(self):
        away_user = make_agent("manual_away@test.com", first_name="Manual Away")
        set_agent_availability(away_user, "Away")

        ticket = make_ticket(subject="Manual to away agent")
        ticket.assign_agent(away_user)

        assignees = frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "HD Ticket",
                "reference_name": ticket.name,
                "status": "Open",
            },
            pluck="allocated_to",
        )
        self.assertIn(away_user, assignees)

    def test_working_hours_stay_with_an_agent_whose_user_is_renamed(self):
        user = make_agent("rename_old@test.com", first_name="Rename Old")
        self.assertEqual(frappe.db.get_value("HD Agent", {"user": user}), user)
        frappe.rename_doc("User", user, "rename_new@test.com", force=True)
        self.assertEqual(
            frappe.db.get_value("HD Agent", {"user": "rename_new@test.com"}),
            "rename_new@test.com",
        )

        hours = make_working_hours_from_rows(weekday_rows("09:00:00", "17:00:00")).name
        update_agents(hours, add=["rename_new@test.com"])
        self.assertEqual(
            [agent.name for agent in get_agents(hours)], ["rename_new@test.com"]
        )

    def test_patch_names_agents_after_users_and_keeps_their_hours(self):
        user = make_agent("misnamed@test.com", first_name="Misnamed")
        frappe.rename_doc("HD Agent", user, "misnamed-agent", force=True)
        morning, evening = (
            make_working_hours_from_rows(weekday_rows(start, end)).name
            for start, end in (("08:00:00", "16:00:00"), ("16:00:00", "23:00:00"))
        )
        # a save stores rows under the agent's own name, not the user's
        update_agents(morning, add=["misnamed-agent"])
        self.assertEqual(linked_hours("misnamed-agent"), [morning])
        # rows an older save left under the user's name
        for name in (morning, evening):
            frappe.get_doc(
                {
                    "doctype": "HD Agent Working Hours",
                    "parent": user,
                    "parenttype": "HD Agent",
                    "parentfield": "working_hours",
                    "working_hours": name,
                }
            ).db_insert()

        name_agents_after_users()

        self.assertFalse(frappe.db.exists("HD Agent", "misnamed-agent"))
        self.assertEqual(sorted(linked_hours(user)), sorted([morning, evening]))

    def tearDown(self):
        frappe.set_user("Administrator")
        # Delete the teams created here so their auto-created assignment rules (and
        # the cached Assignment Rule doctype-map) don't leak into other tests and
        # break ticket creation with a phantom "... - Support Rotation not found".
        for team in frappe.get_all(
            "HD Team", filters={"name": ["like", "Test AR%"]}, pluck="name"
        ):
            frappe.delete_doc("HD Team", team, force=True, ignore_permissions=True)

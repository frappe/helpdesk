# Setting up the helpdesk

Most of this needs the Agent Manager role. Agents can manage teams and saved replies.

## What a new site already has

Install creates statuses Open, Replied (a Paused one), Resolved and Closed; priorities Urgent, High, Medium and Low; ticket types Unspecified, Question, Bug and Incident; teams Billing and Product Experts; a default SLA "Standard" (Monday to Friday, 10:00 to 18:00) on a holiday list "Default" with no holidays in it; a "General" knowledge base category with an "Introduction" article; and a welcome ticket. "Standard" times every ticket from the start. Rename, disable or keep each one with the human rather than adding theirs beside it.

## Agents

Invite agents by email. They get a link to set a password.

```sh
frappectl -s <p> method call frappe.core.api.user_invitation.invite_by_email \
  -f emails="jane@example.com,raj@example.com" -F 'roles:=["Agent"]' \
  -f redirect_to_path=/helpdesk -f app_name=helpdesk
```

The `HD Agent` is created when the person accepts. Until then there is no agent to add to a team or assign to.

`roles` is `["Agent"]`, `["Agent", "Agent Manager"]`, or both plus `"System Manager"` for an admin. To change an existing agent's role:

```sh
frappectl -s <p> method call helpdesk.helpdesk.doctype.hd_agent.hd_agent.update_agent_role -f user=<user> -f new_role=Manager
```

`new_role` is `Agent` or `Manager`. To deactivate an agent, set `is_active` to 0 on their `HD Agent`. A deactivated agent gets no new ticket from an assignment rule.

## Teams and assignment

```sh
frappectl -s <p> doc create "HD Team" --input team.json
```

```json
{"team_name": "Billing", "users": [{"user": "jane@example.com"}, {"user": "raj@example.com"}]}
```

A new team gets an `Assignment Rule` named `<team> - Support Rotation`, which assigns the team's tickets to its members in turn. Changing the team's `users` updates the rule. Edit the rule itself (Agent Manager) to change how tickets are shared out.

The base rule, named in HD Settings `base_support_rotation`, assigns open tickets to its `users` in turn. It starts disabled at install, so it assigns nobody until it is enabled. Check it before you tell the human assignment works.

`doc update "HD Team" <team> --input team.json` replaces the whole `users` list with the one you send. To add or remove one agent, `doc get` the team first and send its full list with that change. To move an agent, do that on both teams. The reply marks each row `__unsaved`; the team is saved all the same, as `doc get` shows. Their open tickets stay assigned to them; reassign those only if the human asks.

### Agent working hours (shifts)

An agent's shifts are links to `HD Working Hours` records, the same records an SLA uses (see "SLAs" below for the record). Only an Agent Manager can change them:

```sh
frappectl -s <p> doc update "HD Agent" <user> --input agent.json   # {"working_hours": [{"working_hours": "Morning"}]}
```

- The list replaces the agent's links. Send every record the agent keeps. An empty list means "Any time": the agent has no shift.
- The agent works when any linked record works. A break counts as work for assignment: it stops only the SLA clock.
- A record's `holiday_list` applies to shifts too. On a holiday of the list, the record's agents are off shift and get no new tickets.

When the team's rule picks an agent (Round Robin, Load Balancing or Weighted Distribution), it ranks the team's agents in these steps. The first step that has an agent wins. Inside that step, the rule shares tickets out as usual.

| Step | Agents |
|---|---|
| 1 | On shift now or no working hours ("Any time"), Active |
| 2 | On shift now or "Any time", Away |
| 3 | On shift now or "Any time", Unavailable. The ticket gets an Info line that says why |
| None | Off shift: no new ticket |

When no agent can take it, the ticket stays in its team with no agent. Every 5 minutes the job `helpdesk.overrides.assignment_rule.assign_waiting_tickets` runs the rules again on open team tickets with no agent, first due first (`response_by`). The job also counts agents whose shift starts in the next 30 minutes. Example, with Morning (08-16) on weekdays: a ticket raised at 02:00 waits, and the 07:30 run gives it to a Morning agent. An assigned ticket stays with its agent when their shift ends. "Based on Field" rules, and rules on other document types (for example CRM leads), do not use shifts. To cover a weekend, make a Working Hours record for it and link it to the agents who work then.

HD Settings `enable_agent_shifts` (the "Enable agent shifts" switch in Settings › General › Agent shift settings, for admins) is off by default. Turn it on to use agent shifts. Off, assignment ignores working hours (Active, then Away, then Unavailable), so no ticket waits, and the job does nothing. The SLA clock does not read it. Ask the human before you change it.

## SLAs

A Working Hours record can link a holiday list. Create the list first:

```json
{
  "holiday_list_name": "India 2026",
  "from_date": "2026-01-01",
  "to_date": "2026-12-31",
  "holidays": [{"holiday_date": "2026-01-26", "description": "Republic Day"}]
}
```

```sh
frappectl -s <p> doc create "HD Service Holiday List" --input holidays.json
frappectl -s <p> doc create "HD Working Hours" --input hours.json
frappectl -s <p> doc create "HD Service Level Agreement" --input sla.json
```

```json
{
  "working_hours_name": "Office hours",
  "color": "Blue",
  "holiday_list": "India 2026",
  "hours": [
    {"workday": "Monday", "start_time": "09:00:00", "end_time": "18:00:00", "break_start": "13:00:00", "break_end": "14:00:00"},
    {"workday": "Tuesday", "start_time": "09:00:00", "end_time": "18:00:00"}
  ]
}
```

```json
{
  "service_level": "Acme Premium",
  "description": "Faster targets for Acme",
  "condition": "doc.customer == 'Acme'",
  "condition_json": "[[\"customer\", \"==\", \"Acme\"]]",
  "apply_sla_for_resolution": 1,
  "default_ticket_status": "Open",
  "ticket_reopen_status": "Open",
  "priorities": [
    {"priority": "High", "response_time": 3600, "resolution_time": 28800, "default_priority": 1},
    {"priority": "Low", "response_time": 14400, "resolution_time": 86400}
  ],
  "working_hours": [{"working_hours": "Office hours"}]
}
```

- Times are in seconds of working time.
- An SLA needs at least one `working_hours` link; it runs when any linked record works. A record is reused by every SLA and agent that links it. An end time of 00:00 means midnight.
- A workday's `break_start` and `break_end` are optional: the SLA clock stops between them. Set both or neither, inside that day's hours, or the save is refused. Each day has its own break; copy it to every row that needs it.
- `condition` is what the ticket is matched on. `condition_json` is the same condition as the app's filter editor shows it; set both so the app can display and edit it.
- Set `default_sla` 1 instead of a condition for the SLA that catches every other ticket. Set `rank` to choose between SLAs whose conditions overlap. `sla.md` explains the order.
- A ticket whose priority has no row in the SLA does not get it.

## Ticket priorities, types and statuses

```sh
frappectl -s <p> doc create "HD Ticket Priority" --input priority.json   # {"name": "Critical", "level": "Urgent"}
frappectl -s <p> doc create "HD Ticket Type" --input type.json           # {"name": "Refund", "priority": "High"}
```

- A priority's `level` is Urgent, High, Medium or Low. Add the new priority to every SLA that should cover it, or its tickets get no SLA.
- A ticket type's `priority` is the priority its new tickets get when none is given.
- Statuses (`HD Ticket Status`, Agent Manager) have `label_agent`, `label_customer` (what the customer sees), and a `category`: Open, Paused or Resolved. The category decides how the SLA treats the status.

## Saved replies

```json
{
  "title": "Refund issued",
  "message": "<p>We have refunded you for \"{{ subject }}\".</p>",
  "scope": "Team",
  "teams": [{"team": "Billing"}],
  "actions": "[{\"action_type\": \"Set Status\", \"value\": \"Resolved\"}, {\"action_type\": \"Add Tag\", \"value\": \"refund\"}]"
}
```

```sh
frappectl -s <p> doc create "HD Saved Reply" --input reply.json
```

- `scope` is Global (every agent), Team (the agents in `teams`) or Personal (only you).
- `message` is a Jinja template over the ticket's fields. See the saved reply trap in `SKILL.md`.
- `actions` is a JSON string. `action_type` is Set Status, Set Priority, Set Team, Set Ticket Type, Assign Agent, Assign to Me (no value), Add Tag, Remove Tag or Add Comment. Each runs when the reply is sent.

## Email accounts

Ask the human to add the support inbox in the app, under Settings, Email Accounts. Connecting needs the mailbox's password or an OAuth sign-in, which should not pass through your shell.

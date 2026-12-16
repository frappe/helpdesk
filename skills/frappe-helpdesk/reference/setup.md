# Setting up the helpdesk

Most of this needs the Agent Manager role. Agents can manage teams and saved replies.

## Agents

Invite agents by email. They get a link to set a password.

```sh
frappectl -s <p> method call frappe.core.api.user_invitation.invite_by_email \
  -f emails="jane@example.com,raj@example.com" -F 'roles:=["Agent"]' \
  -f redirect_to_path=/helpdesk -f app_name=helpdesk
```

`roles` is `["Agent"]`, `["Agent", "Agent Manager"]`, or both plus `"System Manager"` for an admin. To change an existing agent's role:

```sh
frappectl -s <p> method call helpdesk.helpdesk.doctype.hd_agent.hd_agent.update_agent_role -f user=<user> -f new_role=Manager
```

`new_role` is `Agent` or `Manager`. To deactivate an agent, set `is_active` to 0 on their `HD Agent`.

## Teams and assignment

```sh
frappectl -s <p> doc create "HD Team" --input team.json
```

```json
{"team_name": "Billing", "users": [{"user": "jane@example.com"}, {"user": "raj@example.com"}]}
```

A new team gets an `Assignment Rule` named `<team> - Support Rotation`, which assigns the team's tickets to its members in turn. Changing the team's `users` updates the rule. Edit the rule itself (Agent Manager) to change how tickets are shared out.

`doc update "HD Team" <team> --input team.json` replaces the whole `users` list with the one you send. To add or remove one agent, `doc get` the team first and send its full list with that change. To move an agent, do that on both teams. The reply marks each row `__unsaved`; the team is saved all the same, as `doc get` shows. Their open tickets stay assigned to them; reassign those only if the human asks.

### Agent working hours (shifts)

An agent's shifts are links to `HD Working Hours` records, the same records an SLA uses (see "SLAs" below for the record). Only an Agent Manager can change them:

```sh
frappectl -s <p> doc update "HD Agent" <user> --input agent.json   # {"working_hours": [{"working_hours": "Morning"}]}
```

- The list replaces the agent's links. Send every record the agent keeps. An empty list means "Any time": the agent has no shift.
- The agent works when any linked record works. During a break the agent ranks as off shift for new tickets, but a break is not a shift end.
- Agent shifts ignore the SLA's holiday list. On a holiday the SLA clock stops, but assignment still follows the shifts.

When the team's rule picks an agent (Round Robin, Load Balancing or Weighted Distribution), it ranks the team's agents in these steps. The first step that has an agent wins. Inside that step, the rule shares tickets out as usual.

| Step | Agents |
|---|---|
| 1 | Shift works now, Active |
| 2 | Shift works now, Away |
| 3 | No working hours ("Any time"), Active |
| 4 | No working hours, Away |
| 5 | Off shift, Active |
| 6 | Off shift, Away |
| 7 | All agents, Unavailable too |

Inside steps 1, 2, 5 and 6, the rule first takes only the agents the shift-end job (below) would keep the ticket with. That is an agent who works at the ticket's next SLA date (`response_by`, or `resolution_by` once answered). Shifts join all the agent's records, and a break counts as work. When no agent of the step passes, the step stays as it is. Examples, with Morning (08-17) and Evening (16-24) on weekdays: at 16:30 a ticket due at 18:00 goes to Evening, and a ticket due at 16:45 goes to either, by the rule. At 16:30 a ticket due at 08:30 tomorrow goes to Morning, and a ticket due at 20:00 tomorrow goes to Evening. At 03:00 nobody works, and a ticket due at 09:00 goes to Morning.

So when nobody of the team works now, the ticket is still assigned, as it was before shifts. An agent with `is_active` 0 never gets a ticket. "Based on Field" rules do not use shifts.

Every 5 minutes a job looks at agents whose shift has ended. An open ticket of theirs moves to another agent in steps 1 to 4 when its next SLA date (`response_by`, or `resolution_by` once answered) falls before the agent's next shift starts. With several records, the next shift is the earliest next start. The rule that assigned the ticket (`ToDo.assignment_rule`) picks the agent, when it is enabled and its assign condition still holds for the ticket. Otherwise the team's current rule picks the agent. Example: the team changed, so the old team's rule no longer holds. A manual assignment has no rule on its ToDo, so a ticket with no team and a manual assignment stays. The ticket stays when the rule picks nobody in steps 1 to 4, when the rule is disabled, not applicable today or "Based on Field", when the ticket is paused, or when another assignee is not off shift. The ticket gets an activity line: "moved from Nina to Priya: Nina's shift ended and the ticket is due before their next shift."

HD Settings `enable_agent_shifts` (the "Enable agent shifts" switch in Settings › General › Agent shift settings, for admins) is off by default. Turn it on to use agent shifts. Off, assignment ignores working hours (Active, then Away, then all) and the shift-end job moves nothing. The SLA clock does not read it. Ask the human before you change it.

## SLAs

An SLA needs a holiday list. Create the list first:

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
  "holiday_list": "India 2026",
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

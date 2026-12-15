# One Working Hours record for agents and SLAs, and the day table stays

SLA policies and agents both need weekly hours: the SLA clock runs in them, and assignment prefers agents whose hours work now. Both link to one DocType, HD Working Hours, the way a policy links a holiday list. One record means one place to change "Morning" for every policy and agent on it, one calendar helper (`hd_working_hours.get_working_hours`) shared by the clock and assignment, and one Settings screen. A copy per policy and per agent would drift apart, and the clock and assignment would disagree about when Morning ends.

A policy or agent links several records and works in their union, each record minus its own break. Two teams on Morning and Evening then share one policy whose clock runs from Morning's start to Evening's end.

The policy's day table (`support_and_resolution`, HD Service Day rows) stays. Scripts, reports and API clients read and write it today, and removing it is a breaking change for a later major version. Two rules keep it honest:

- With exactly one record linked, a change to the record is copied into the table, so a reader of the table sees the hours the clock uses. With one link the clock reads the table, which equals the record, so a script that edits the table in memory still works.
- A script or API call that writes the table of a policy with one link unlinks the record, so the clock follows the table as before.

With two or more records linked, the clock reads the records and the table is left as it was. With none, the clock reads the table exactly as before this change.

The patch `link_sla_working_hours` groups existing policies by identical day rows and links one new record per group, named "<first policy name> hours", so every migrated policy keeps the same due dates.

## Consequences

- A record that a policy or agent links cannot be deleted (Frappe's link check).
- A policy with several records ignores its day table, so a script that reads that table sees stale hours.
- Holidays stay on the policy, not on the record; agents' hours ignore them.

# One Working Hours record for agents and SLAs, and the day table is removed

SLA policies and agents both need weekly hours: the SLA clock runs in them, and assignment prefers agents whose hours work now. Both link to one DocType, HD Working Hours, the way a policy links a holiday list. One record means one place to change "Morning" for every policy and agent on it, one calendar helper (`hd_working_hours.get_working_hours`) shared by the clock and assignment, and one Settings screen. A copy per policy and per agent would drift apart, and the clock and assignment would disagree about when Morning ends.

A policy or agent links several records and works in their union, each record minus its own break. Two teams on Morning and Evening then share one policy whose clock runs from Morning's start to Evening's end.

A policy must link at least one record ("Select at least one working hours."). The policy's day table (`support_and_resolution`, HD Service Day rows) is removed. This is a breaking change. We first kept the table and synced it with a single linked record, but two sources of the same hours made bugs: a stale copy from an open form or a script unlinked the record. One source is simpler and the clock has one code path.

The patch `link_sla_working_hours` reads the old rows straight from `tabHD Service Day`, because the field is gone after the model sync. It groups policies by identical rows, links one new record per group, named "<first policy name> hours", and then deletes the old rows. Every migrated policy keeps the same due dates. A policy that already has a link keeps it.

### Migrating a script

A script or API call that wrote `support_and_resolution` now makes or picks an HD Working Hours record and sets `working_hours`:

```python
sla.working_hours = []
sla.append("working_hours", {"working_hours": "Morning"})
sla.save()
```

A script that read the day table reads the linked records' `hours` rows, or calls `sla.get_intervals(day)` for the union the clock uses on that day.

## Consequences

- A record that a policy or agent links cannot be deleted (Frappe's link check).
- A script or API call that sends `support_and_resolution` has no effect, and a policy saved without `working_hours` fails.
- Holidays moved from the policy to the record (`holiday_list` on HD Working Hours). A holiday stops only the records that list it, for the SLA clock and for shifts alike: with India and UK hours on one policy, an Indian holiday leaves the UK hours running. The patch gives each record its policy's old list; policies with the same hours but different lists get one record each.

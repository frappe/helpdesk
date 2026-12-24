# Adding an AI feature

Helpdesk's AI features run on Frappe Flow (`frappe.flow` in the frappe app). Each feature is one folder in `helpdesk/ai/`. Ticket summary (`summary/`) is the reference: copy its shape.

```
helpdesk/ai/
  agents.py          every Flow agent Helpdesk ships (the flow_agents hook)
  features.py        the AI Features page: the list and each feature's on/off switch
  ticket_input.py    a ticket as clean model input, people's details as placeholders
  <feature>/
    prompt.py        the agent's name, prompt, roles and retention
    api.py           every whitelisted method of the feature
    run.py           start the run, save the result, failed and stuck runs
    triggers.py      only if it runs by itself (doc events)
    test_*.py
    eval/            only if the model writes free text (see Evals)
```

## 1. The Flow agent

1. Put the prompt and its settings in `<feature>/prompt.py`: a name (`"helpdesk/<Name>"`), the prompt, the roles and the retention days. It has no imports, so the pre-commit hook can read it without Frappe.
2. Add an `Agent(...)` to `get_agents()` in `agents.py`. Flow creates or updates the Flow Agent on migrate.
3. The model and the extra instructions live on the Flow Agent record, so Flow's own UI and your settings page show the same values. Do not copy them into HD AI Settings.

## 2. The feature flag

Every feature is off on a new site, and a System Manager turns it on.

1. Add a section to **HD AI Settings** with a `<feature>_enabled` Check, default `0`, plus the feature's own settings.
2. Add a row to `FEATURES` in `features.py`: `name`, `label`, `description` and `enabled_field`. The AI Features page lists it with its switch.
3. Check the flag at every entry point: each API method, each trigger and the background job itself (`run.start` checks `is_enabled()` before it queues). A trigger fires from any user's request, so check the feature, not the caller.
4. Off hides the feature's UI and keeps its data. Turning it on again shows the old results.
5. The AI Features page shows only when Flow has a usable model (`flowOn` in `settingsModal.ts`). So a feature never needs its own "is Flow set up" check in the UI, but its API must not fail when no model is set.

## 3. Who can use it

Two separate checks. Keep them in step.

| Check | Where | Decides |
|---|---|---|
| The API check | a helper in `api.py` (see `summary.api.check_access`) | who can call the feature's methods |
| The Flow Agent's roles | `roles` on the Flow Agent, set once by a hook | who can open the agent in Flow's own chat UI |

Pick the API check from what the feature shows:

| Who | Check |
|---|---|
| Agents and agent managers | `helpdesk.utils.is_agent()` |
| Agent managers only | `helpdesk.utils.is_agent_manager()` |
| System Managers (site-wide settings) | `frappe.only_for("System Manager")` |

Then add the document check: `frappe.has_permission("HD Ticket", "read", ticket, throw=True)`. Never let customers in: the model input holds internal comments.

Set the Flow Agent roles once, in `after_app_install` and `after_migrate` (copy `agents.set_summarizer_roles`). It sets them only when the agent has none, so a site that changes the roles later keeps its change.

If each site should choose (agents, managers or both), add a Select field such as `<feature>_for` to HD AI Settings and read it in the API check. Ticket summary does not do this yet: it is open to every agent.

## 4. The model input and the run

1. Build the input with `ticket_input.ticket_as_text(ticket)`. It removes quotes, signatures and secrets, and swaps names, emails and phone numbers for placeholders. Put the real values back with `restore(text, mapping)` before you save or show the output. Never send raw ticket HTML to a model.
2. Decide which tickets the feature reads. Ticket summary leaves out WhatsApp tickets, since it reads emails and comments only.
3. Run it in a background job as Administrator (`frappe.enqueue`, then `frappe.set_user("Administrator")` in the job). So no agent owns a Flow Session that holds a ticket's internal comments.
4. Start it with `Agent.run(text, on_complete="helpdesk.ai.<feature>.run.on_complete")`. Flow calls the dotted path when the run ends. The path is stored with the run, so a moved function breaks runs already queued.
5. Save the result in the feature's own DocType, then tell the open page to reload it (`run.publish`). The event holds the state, never the text: customers can join the ticket's realtime room.

## 5. The UI

1. The settings page is `desk/src/components/Settings/AIFeatures/<Feature>.vue`. `AIFeatures.vue` opens it by the feature's `name`.
2. The Enabled switch sits in the page header, at the left of Save. Turning it off asks for confirmation when it stops something working.
3. Call the API by its dotted path: `helpdesk.ai.<feature>.api.<method>`.

## 6. Evals

Add an eval when the model writes free text that people read: a summary, a reply draft. Skip it when code can check every output, for example a label from a fixed list: unit tests with recorded model answers cover that.

Copy `summary/eval/`:

| File | Holds |
|---|---|
| `fixtures.py` | made-up tickets as plain data; never real customer data |
| `cases.py` | each case: a ticket, extra instructions, what must and must not be said |
| `checks.py` | code checks (format, placeholders, secrets) and the judge model's prompt |
| `check_result.py`, `result.json` | the last full run and the prompt's fingerprint |

1. Add a hook to `.pre-commit-config.yaml` for your `prompt.py` (copy `summarizer-eval-result`). Then a prompt change cannot be committed without a new full run.
2. Run it on a dev site with real models, never in CI. The module docstring of `summary/eval/__init__.py` has the run and compare commands.
3. Cost: a full Ticket summary run is 75 model calls plus 75 judge calls, about $1.20 on GPT-5.6 terra with GPT-6 sol judging (about half each), plus hidden reasoning tokens.

## 7. Tests

1. Backend tests never call a real model. Use Flow's FakeDaemon through `helpdesk/test_utils.py`: `make_flow_model`, `flow_answer`, `make_flow_run`.
2. Test the flag: with the feature off, the API returns nothing and triggers queue nothing.
3. Test the access check with an agent, a manager, a customer and a guest.
4. An e2e spec that changes Flow Settings (the default model) puts it back in `afterAll`. Other Flow specs read it.

## Checklist

- [ ] `helpdesk/ai/<feature>/` with `prompt.py`, `api.py`, `run.py` and tests
- [ ] The agent in `agents.py`, its roles set once by a hook
- [ ] `<feature>_enabled` (default 0) in HD AI Settings and a row in `FEATURES`
- [ ] The flag checked in every API method, trigger and job
- [ ] The access check in every API method, plus the ticket's read permission
- [ ] The input from `ticket_as_text`, the output through `restore`
- [ ] A settings page with Enabled at the left of Save
- [ ] An eval and its pre-commit hook, if the model writes free text

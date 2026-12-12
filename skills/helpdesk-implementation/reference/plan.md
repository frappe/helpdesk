# The setup plan on the site

Keep the plan as one `Note`, so any later session, in any assistant, can read where the setup stands. A Note exists on every Frappe site and needs nothing installed.

- `title`: `Helpdesk setup plan`. One plan per site. Find it with `{"title": ["like", "Helpdesk setup plan%"]}`.
- `public`: 1. A Note that is not public is visible only to its owner, so nobody else, and no other session signed in as someone else, could read the plan.
- `content`: HTML, in the shape below. Write it in the person's language and words.

## Who can change it

A Desk User may edit only the Notes they created. A second Agent Manager who is not a System Manager can read a public plan but not edit it. So the Note holds what was agreed, and does not change as the work goes on:

- **Progress is not stored.** Each session works out which steps are done by running their **Done when** checks on the data.
- **Everything that happens later is a comment** on the Note: a log line, a step dropped, a value changed. Anyone who can read the Note can add one with `frappe.desk.form.utils.add_comment` (`reference_doctype` "Note", `reference_name`, `content`, `comment_email`, `comment_by`). Read them with the Note's activity timeline, or `Comment` with `reference_doctype` "Note".
- **The plan is the Note plus its comments.** A later comment wins over the Note and over earlier comments.
- When the owner continues, they may also edit the Note. Still add a comment saying what changed and why.

Show every edit and comment and wait for a yes, as with every write.

## Shape

```html
<h3>About</h3>
<p><b>Business:</b> what they do, for whom, in one line.<br>
<b>Started:</b> 2026-11-16<br>
<b>Live means:</b> "Every customer email gets a reply within four working hours" (their words).<br>
<b>Live check:</b> no HD Ticket created in the last 7 days has first_response_failed_by above 0, with the SLA's response time at 4 working hours.<br>
<b>Set up by:</b> partner@example.com (setup users; leave empty when the business set itself up)</p>

<h3>Agreed</h3>
<ul>
<li>Ticket types: Order issue, Returns, Product question</li>
<li>Agents: 3 (names in the Agents step)</li>
<li>Working hours: Mon to Sat, 10:00 to 19:00; holidays: their 2026 list</li>
</ul>

<h3>Steps</h3>
<table>
<tr><th>#</th><th>Step</th><th>Key</th><th>Why</th><th>Who</th></tr>
<tr><td>1</td><td>Emails to support@ become tickets</td><td>inbox</td><td>All complaints arrive by email today</td><td>They connect, setup checks</td></tr>
<tr><td>2</td><td>Your three agents can sign in</td><td>agents</td><td>Meera, Ali and Joe answer today</td><td>You invite, they sign in</td></tr>
<tr><td>9</td><td>Your team answers a real ticket</td><td>first-answer</td><td>The first sign the shared inbox is retired</td><td>Your team</td></tr>
</table>

<h3>Asked for, not in this setup</h3>
<ul><li>2026-11-16: "Can tickets come from our WhatsApp number?"</li></ul>
```

A log comment, one per session:

```html
<p>2026-11-18: inbox connected and checked. Agents next. The SLA waits for their holiday list.</p>
```

A change to the plan:

```html
<p>2026-11-20: step "Customers rate closed tickets" (feedback) not needed: they ask on the phone today.</p>
```

## Rules

- Each step names its key from `steps.md`, so its check can be found again.
- **Who** is one of: Setup (you, or whoever sets up), They connect and setup checks, You invite and they sign in, You and they (they send, you import), Your team.
- Put the agreed values under "Agreed". The checks in `steps.md` compare the site against them.
- Never put a password, key or personal data beyond names and work emails in the Note or its comments. Every desk user can read them.
